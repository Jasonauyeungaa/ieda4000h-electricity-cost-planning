"""Compare checked GPU schedules after a timestamped market forecast review."""
import argparse
from datetime import timedelta
from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from ai_compute import checker
from study import core

from . import lp, market


def compare(review, current, candidate, request, decision_at, formulation=None):
    """Solve the same future workload twice and value both LP plans at candidate rates."""
    if (review['region'] != 'NSW1' or review['decision'] != 'review_new_forecast'
            or review['observation_status'] != 'fresh'):
        raise ValueError('A fresh NSW1 market result recommending forecast review is required')

    reviewed = market.timestamp(review['as_of'])
    last_observation = market.timestamp(review['latest_observation'])
    if not (last_observation <= reviewed <= decision_at
            and decision_at - last_observation <= market.OBSERVATION_MAX_AGE):
        raise ValueError('Market observations must still be fresh at the replan decision')

    core.validate(current)
    core.validate(candidate)
    start = market.timestamp(candidate['forecast_origin'])
    next_slot = decision_at.replace(
        minute=(decision_at.minute // 30) * 30, second=0, microsecond=0,
    ) + timedelta(minutes=30)
    if (start != next_slot or market.timestamp(current['forecast_origin']) != start
            or len(current['slots']) != len(candidate['slots'])):
        raise ValueError('Both forecasts must cover the same window starting at the next half-hour')

    current_issue = market.timestamp(current['generated_at'])
    candidate_issue = market.timestamp(candidate['generated_at'])
    if not (current_issue <= reviewed <= candidate_issue <= decision_at < start):
        raise ValueError('The current forecast must exist at review time and the candidate at decision time')
    if current['export_id'] == candidate['export_id']:
        raise ValueError('Use different current and candidate forecast exports')
    if any(market.timestamp(forecast['input_cutoff']) > market.timestamp(forecast['generated_at'])
           for forecast in (current, candidate)):
        raise ValueError('Forecast inputs must have been available at issue time')

    if 'news_triage' in review:
        if review['news_triage']['request_inputs'] != lp.request_inputs(request):
            raise ValueError('The LP request differs from the work and tariff confirmed at news review')
        if formulation is None:
            raise ValueError('Save the candidate LP formulation before running a scoped news replan')
    if formulation is not None and formulation != lp.formulate(candidate, request):
        raise ValueError('The saved objective and constraints do not match the candidate and confirmed request')

    # Only the forecast paths are used at the decision. Observations in the market
    # review inform the trigger, while held-out target prices cannot enter either plan.
    original = lp.evaluate(dict(current, evaluation_actuals=[None] * len(current['slots'])), request)
    revised = lp.evaluate(dict(candidate, evaluation_actuals=[None] * len(candidate['slots'])), request)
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ('market-review', 'current-forecast', 'candidate-forecast', 'request', 'output'):
        parser.add_argument('--' + field, type=Path, required=True)
    parser.add_argument('--formulation', type=Path, help='Saved candidate LP objective and constraints')
    parser.add_argument('--decision-at', required=True, help='ISO 8601 with an explicit UTC offset')
    args = parser.parse_args()
    try:
        inputs = {
            'review': args.market_review.read_bytes(),
            'current': args.current_forecast.read_bytes(),
            'candidate': args.candidate_forecast.read_bytes(),
            'request': args.request.read_bytes(),
        }
        if args.formulation is not None:
            inputs['formulation'] = args.formulation.read_bytes()
        result = compare(**{name: json.loads(raw) for name, raw in inputs.items()},
                         decision_at=market.timestamp(args.decision_at))
        result['input_sha256'] = {name: sha256(raw).hexdigest() for name, raw in inputs.items()}
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=args.output.parent, delete=False) as stream:
            temporary = Path(stream.name)
            try:
                stream.write((json.dumps(result, indent=2, allow_nan=False) + '\n').encode())
                stream.close()
                os.link(temporary, args.output)
            finally:
                temporary.unlink(missing_ok=True)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.error(str(exc))
    print(args.output)
    return int(result['status'] != 'checked_candidate')


if __name__ == '__main__':
    raise SystemExit(main())
