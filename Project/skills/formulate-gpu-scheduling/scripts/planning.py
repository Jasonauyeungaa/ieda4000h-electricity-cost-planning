"""Local-only subset of the v0.2.1 LP and replan tools. See LICENSE."""

from datetime import datetime, timedelta, timezone
from ai_compute import asap, checker, model, schema
import forecast as core

NEM = timezone(timedelta(hours=10))
OBSERVATION_MAX_AGE = timedelta(minutes=15)


def timestamp(value):
    t = datetime.fromisoformat(value)
    if t.tzinfo is None or t.utcoffset() is None:
        raise ValueError('Provide an explicit UTC offset on every timestamp')
    return t.astimezone(NEM)


SITE_FIELDS = (
    'it_base_load_kw',
    'incremental_kw_per_gpu',
    'pue',
    'flex_compute_capacity_gpu',
    'grid_power_cap_kw',
)
JOB_FIELDS = (
    'id',
    'release_iso',
    'deadline_iso',
    'required_gpu_hours',
    'max_parallel_gpu',
)


def request_inputs(request):
    """The confirmed fields used by the news handoff and by both LP runs."""
    mode = request['tariff']['kind']
    tariff_fields = {
        'flat': ('rate_aud_per_kwh',),
        'linked': ('multiplier', 'floor_aud_per_kwh'),
    }
    if mode not in tariff_fields:
        raise ValueError('Tariff kind must be flat or linked')
    return {
        'site': {key: request['site'][key] for key in SITE_FIELDS},
        'jobs': [{key: job[key] for key in JOB_FIELDS} for job in request['jobs']],
        'tariff': {'kind': mode, **{key: request['tariff'][key] for key in tariff_fields[mode]}},
    }


def retail_rates(raw_prices, tariff):
    mode = tariff['kind']
    if mode == 'flat':
        rate = core.numeric(tariff['rate_aud_per_kwh'])
        if rate < 0:
            raise ValueError('Flat rate must be nonnegative')
        return [rate] * len(raw_prices)
    if mode != 'linked':
        raise ValueError('Tariff kind must be flat or linked')
    multiplier = core.numeric(tariff['multiplier'])
    floor = core.numeric(tariff['floor_aud_per_kwh'])
    if multiplier <= 0 or floor < 0:
        raise ValueError('Linked tariff needs a positive multiplier and a nonnegative floor')
    return [max(price / 1000 * multiplier, floor) for price in raw_prices]


def planning_packet(forecast, request, raw_prices):
    packet = core.packet(forecast, retail_rates(raw_prices, request['tariff']))
    packet['label'] = request['label']
    packet['site'].update(
        {
            name: core.numeric(request['site'][name])
            for name in SITE_FIELDS
            if name != 'grid_power_cap_kw'
        }
    )
    cap = request['site']['grid_power_cap_kw']
    packet['site']['grid_power_cap_kw'] = None if cap is None else core.numeric(cap)
    packet['jobs'] = [{key: job[key] for key in JOB_FIELDS} for job in request['jobs']]
    if any(not isinstance(job['id'], str) for job in packet['jobs']):
        raise ValueError('Job IDs must be strings')
    for job in packet['jobs']:
        for key in ('required_gpu_hours', 'max_parallel_gpu'):
            job[key] = core.numeric(job[key])
    problems = schema.validate(packet)
    if problems:
        raise ValueError('; '.join(problems))
    return packet


def describe_model(packet):
    """State the LP and expose the coefficients from the validated solver inputs."""
    derived = schema.compute_derived(packet)
    site = derived['site']
    objective_terms = []
    for (start, end, hours), rate in zip(
        derived['intervals'],
        derived['rates_currency_per_kwh'],
        strict=True,
    ):
        factor = rate * hours * site['pue']
        objective_terms.append(
            {
                'slot_start': start.isoformat(),
                'slot_end': end.isoformat(),
                'slot_hours': hours,
                'rate_aud_per_kwh': rate,
                'constant_aud': factor * site['it_base_load_kw'],
                'coefficient_aud_per_active_gpu': factor * site['incremental_kw_per_gpu'],
            }
        )
    subject_to = [
        'sum_t hours[t] * x[j,t] = required_gpu_hours[j] for every job',
        'x[j,t] = 0 outside the job release-deadline window',
        '0 <= x[j,t] <= max_parallel_gpu[j] within the job window',
        'sum_j x[j,t] <= site_gpu_capacity in every slot',
    ]
    if site['grid_power_cap_kw'] is not None:
        subject_to.append(
            'PUE * (base_it_kw + incremental_kw_per_gpu * sum_j x[j,t]) '
            '<= grid_power_cap_kw in every slot'
        )
    return {
        'variable': 'x[j,t], continuous nonnegative average active GPUs in each job and slot',
        'objective': 'Minimise forecast electricity cost in AUD',
        'objective_expression': (
            'min sum_t rate[t] * hours[t] * PUE * '
            '(base_it_kw + incremental_kw_per_gpu * sum_j x[j,t])'
        ),
        'objective_terms': objective_terms,
        'subject_to': subject_to,
        'site': {key: site[key] for key in SITE_FIELDS},
        'jobs': packet['jobs'],
        'tariff': packet['tariff']['kind'],
    }


def formulate(forecast, request):
    core.validate(forecast)
    prices = [slot['price'] for slot in forecast['slots']]
    packet = planning_packet(forecast, request, prices)
    return {
        'schema': 'gpu-electricity.lp-formulation.v1',
        'forecast_export_id': forecast['export_id'],
        'forecast_origin': forecast['forecast_origin'],
        'request_inputs': request_inputs(request),
        'model': describe_model(packet),
    }


def evaluate(forecast, request):
    core.validate(forecast)
    prices = [slot['price'] for slot in forecast['slots']]
    packet = planning_packet(forecast, request, prices)
    actual = forecast.get('evaluation_actuals')
    replay = (
        planning_packet(forecast, request, actual)
        if actual and all(v is not None for v in actual)
        else None
    )
    plans = {}
    for name, solve in (('minimum_cost', model.schedule), ('start_early', asap.asap_schedule)):
        result = solve(packet)
        if result['status'] != 'feasible':
            plans[name] = {'status': result['status'], 'reasons': result['infeasibility_reasons']}
            continue
        verified = checker.evaluate(packet, result)
        if verified['verdict'] != 'PASS':
            raise ValueError(f'Independent verification failed for {name}: {verified["issues"]}')
        actual_cost = None
        if replay is not None:
            repriced = checker.evaluate(replay, result)
            # Changing only the rate intentionally changes the stored cost fields.
            actual_cost = repriced['summary']['total_cost_currency']
        plans[name] = {
            'status': 'feasible',
            'solver': result['meta']['solver'],
            'forecast_bill_aud': verified['summary']['total_cost_currency'],
            'observed_replay_bill_aud': actual_cost,
            'verification': {
                'verdict': verified['verdict'],
                'per_job': verified['per_job'],
                'summary': verified['summary'],
            },
            'schedule': result['schedule'],
        }
    baseline = plans['start_early'].get('observed_replay_bill_aud')
    optimum = plans['minimum_cost'].get('observed_replay_bill_aud')
    saving = baseline - optimum if baseline is not None and optimum is not None else None
    constraints = [
        'Required GPU-hours for each job',
        'Release, deadline and per-job GPU limit',
        'Site GPU capacity in every interval',
    ]
    if packet['site']['grid_power_cap_kw'] is not None:
        constraints.append('Site grid power limit in every interval')
    return {
        'label': request['label'],
        'forecast_export_id': forecast['export_id'],
        'forecast_origin': forecast['forecast_origin'],
        'tariff': request['tariff'],
        'formulation': {
            'variable': 'Average active GPUs assigned to each job in each half-hour',
            'objective': 'Minimise forecast electricity cost in AUD',
            'constraints': constraints,
        },
        'validated_packet': packet,
        'plans': plans,
        'replay_saving_aud': saving,
    }


def compare(review, current, candidate, request, decision_at, formulation=None):
    """Solve the same future workload twice and value both LP plans at candidate rates."""
    if (
        review['region'] != 'NSW1'
        or review['decision'] != 'review_new_forecast'
        or review['observation_status'] != 'fresh'
    ):
        raise ValueError('A fresh NSW1 market result recommending forecast review is required')

    reviewed = timestamp(review['as_of'])
    last_observation = timestamp(review['latest_observation'])
    if not (
        last_observation <= reviewed <= decision_at
        and decision_at - last_observation <= OBSERVATION_MAX_AGE
    ):
        raise ValueError('Market observations must still be fresh at the replan decision')

    core.validate(current)
    core.validate(candidate)
    start = timestamp(candidate['forecast_origin'])
    next_slot = decision_at.replace(
        minute=(decision_at.minute // 30) * 30,
        second=0,
        microsecond=0,
    ) + timedelta(minutes=30)
    if (
        start != next_slot
        or timestamp(current['forecast_origin']) != start
        or len(current['slots']) != len(candidate['slots'])
    ):
        raise ValueError('Both forecasts must cover the same window starting at the next half-hour')

    current_issue = timestamp(current['generated_at'])
    candidate_issue = timestamp(candidate['generated_at'])
    if not (current_issue <= reviewed <= candidate_issue <= decision_at < start):
        raise ValueError(
            'The current forecast must exist at review time and the candidate at decision time'
        )
    if current['export_id'] == candidate['export_id']:
        raise ValueError('Use different current and candidate forecast exports')
    if any(
        timestamp(forecast['input_cutoff']) > timestamp(forecast['generated_at'])
        for forecast in (current, candidate)
    ):
        raise ValueError('Forecast inputs must have been available at issue time')

    if 'news_triage' in review:
        if review['news_triage']['request_inputs'] != request_inputs(request):
            raise ValueError(
                'The LP request differs from the work and tariff confirmed at news review'
            )
        if formulation is None:
            raise ValueError(
                'Save the candidate LP formulation before running a scoped news replan'
            )
    if formulation is not None and formulation != formulate(candidate, request):
        raise ValueError(
            'The saved objective and constraints do not match the candidate and confirmed request'
        )

    # Only the forecast paths are used at the decision. Observations in the market
    # review inform the trigger, while held-out target prices cannot enter either plan.
    original = evaluate(dict(current, evaluation_actuals=[None] * len(current['slots'])), request)
    revised = evaluate(
        dict(candidate, evaluation_actuals=[None] * len(candidate['slots'])), request
    )
    before = original['plans']['minimum_cost']
    after = revised['plans']['minimum_cost']
    comparison = None
    if before['status'] == after['status'] == 'feasible':
        repriced = checker.evaluate(revised['validated_packet'], before)
        if repriced['verdict'] != 'PASS':
            raise ValueError('The original allocation failed the checker on the candidate packet')
        original_cost = repriced['summary']['total_cost_currency']
        candidate_cost = after['forecast_bill_aud']
        comparison = {
            'price_basis': 'candidate forecast retail rates for both frozen LP allocations',
            'original_schedule_aud': original_cost,
            'replanned_schedule_aud': candidate_cost,
            'forecast_cost_reduction_aud': round(original_cost - candidate_cost, 12),
            'original_repricing_check': repriced['verdict'],
        }

    result = {
        'status': 'checked_candidate' if comparison is not None else 'infeasible',
        'decision_at': decision_at.isoformat(),
        'market_review': review,
        'current': original,
        'candidate': revised,
        'comparison': comparison,
    }
    if formulation is not None:
        result['lp_formulation'] = formulation
    return result
