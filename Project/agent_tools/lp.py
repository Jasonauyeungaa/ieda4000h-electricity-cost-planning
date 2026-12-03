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
    args = parser.parse_args()
    try:
        result = evaluate(json.loads(args.forecast.read_text()), json.loads(args.request.read_text()))
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open('x') as f:
            json.dump(result, f, indent=2, allow_nan=False)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.error(str(exc))
    print(args.output)
    return int(result['plans']['minimum_cost']['status'] != 'feasible')


if __name__ == '__main__':
    raise SystemExit(main())
