"""Formulate and independently check a GPU electricity scheduling problem."""
import argparse
import json
from pathlib import Path

from ai_compute import asap, checker, model, schema
from study import core

SITE_FIELDS = (
    'it_base_load_kw', 'incremental_kw_per_gpu', 'pue',
    'flex_compute_capacity_gpu', 'grid_power_cap_kw',
)
JOB_FIELDS = (
    'id', 'release_iso', 'deadline_iso', 'required_gpu_hours', 'max_parallel_gpu',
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
    packet['site'].update({name: core.numeric(request['site'][name])
                           for name in SITE_FIELDS if name != 'grid_power_cap_kw'})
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
        derived['intervals'], derived['rates_currency_per_kwh'], strict=True,
    ):
        factor = rate * hours * site['pue']
        objective_terms.append({
            'slot_start': start.isoformat(),
            'slot_end': end.isoformat(),
            'slot_hours': hours,
            'rate_aud_per_kwh': rate,
            'constant_aud': factor * site['it_base_load_kw'],
            'coefficient_aud_per_active_gpu': factor * site['incremental_kw_per_gpu'],
        })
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
    replay = planning_packet(forecast, request, actual) if actual and all(v is not None for v in actual) else None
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
            'status': 'feasible', 'solver': result['meta']['solver'],
            'forecast_bill_aud': verified['summary']['total_cost_currency'],
            'observed_replay_bill_aud': actual_cost,
            'verification': {'verdict': verified['verdict'], 'per_job': verified['per_job'],
                             'summary': verified['summary']},
            'schedule': result['schedule'],
        }
    baseline = plans['start_early'].get('observed_replay_bill_aud')
    optimum = plans['minimum_cost'].get('observed_replay_bill_aud')
    saving = baseline - optimum if baseline is not None and optimum is not None else None
    constraints = ['Required GPU-hours for each job', 'Release, deadline and per-job GPU limit',
                   'Site GPU capacity in every interval']
    if packet['site']['grid_power_cap_kw'] is not None:
        constraints.append('Site grid power limit in every interval')
    return {'label': request['label'], 'forecast_export_id': forecast['export_id'],
            'forecast_origin': forecast['forecast_origin'], 'tariff': request['tariff'],
            'formulation': {'variable': 'Average active GPUs assigned to each job in each half-hour',
                            'objective': 'Minimise forecast electricity cost in AUD', 'constraints': constraints},
            'validated_packet': packet, 'plans': plans, 'replay_saving_aud': saving}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--forecast', type=Path, required=True)
    parser.add_argument('--request', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--formulate-only', action='store_true',
                        help='Save the exact objective coefficients and constraints before solving')
    args = parser.parse_args()
    try:
        forecast = json.loads(args.forecast.read_text())
        request = json.loads(args.request.read_text())
        result = (formulate if args.formulate_only else evaluate)(forecast, request)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open('x') as f:
            json.dump(result, f, indent=2, allow_nan=False)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.error(str(exc))
    print(args.output)
    return 0 if args.formulate_only else int(result['plans']['minimum_cost']['status'] != 'feasible')


if __name__ == '__main__':
    raise SystemExit(main())
