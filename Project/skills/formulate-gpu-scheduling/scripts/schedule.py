"""Offline GPU scheduling. Only --out creates files."""

import argparse
import sys
import hashlib
import json
from pathlib import Path

try:
    import planning
except ImportError as err:
    raise SystemExit(
        f"Missing {err.name}. Use the Python environment with requirements-lock.txt "
        "installed or provide the extracted Project path and its configured Python."
    )

REF = Path(__file__).resolve().parents[1] / 'references'
DECISION = '2026-03-23T11:55:00+10:00'


def read(path):
    if not path.is_file():
        raise ValueError(f"Missing {path.name}. Provide its path or restore the full Skill folder.")
    return json.loads(path.read_bytes())


def solve(review, current, candidate, request, decision=DECISION):
    if 'news_triage' not in review:
        raise ValueError('Provide a scoped news.json that includes the confirmed workload.')
    if review['decision'] != 'review_new_forecast':
        raise ValueError(
            f"Review decision {review['decision']}. No reschedule triggered. "
            "Skip comparison until a fresh review recommends a new forecast."
        )
    form = planning.formulate(candidate, request)
    result = planning.compare(
        review, current, candidate, request, planning.timestamp(decision), form
    )
    return form, result


def summary(result):
    details = {}
    for key in ('current', 'candidate'):
        plan = result[key]['plans']['minimum_cost']
        if plan['status'] != 'feasible':
            details[key] = dict(status=plan['status'], reasons=plan['reasons'])
            continue
        check = plan['verification']
        details[key] = dict(
            verdict=check['verdict'],
            gpu_hours=check['summary']['total_gpu_hours'],
            solver=plan['solver'],
            peak_kw=max(r['grid_power_kw'] for r in plan['schedule']),
            active=[
                (r['start_iso'], r['end_iso'], r['allocations_gpu'])
                for r in plan['schedule']
                if r['total_allocation_gpu'] > 0
            ],
        )
    return details


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ('review', 'request', 'current', 'candidate', 'out'):
        parser.add_argument('--' + arg, type=Path)
    parser.add_argument('--decision-at')
    args = parser.parse_args()
    custom = any((args.request, args.current, args.candidate, args.decision_at))
    if custom and not all(
        (args.request, args.review, args.current, args.candidate, args.decision_at)
    ):
        parser.error(
            "Provide --review, --request, --current, --candidate and --decision-at together."
        )
    files = dict(
        review=args.review or REF / 'news.json',
        current=args.current or REF / 'forecast-current.json',
        candidate=args.candidate or REF / 'forecast-candidate.json',
        request=args.request or REF / 'remaining-work.json',
    )
    try:
        raw = {}
        for key, path in files.items():
            if key == 'review' and str(path) == '-':
                raw[key] = sys.stdin.buffer.read()
                if not raw[key].strip():
                    raise ValueError('No review received. Run the monitor again. Comparison skipped.')
            elif not path.is_file():
                raise ValueError(f'Missing {path.name}. Provide its path or restore the full Skill folder.')
            else:
                raw[key] = path.read_bytes()
        data = {k: json.loads(v) for k, v in raw.items()}
        if (
            data['review'].get('decision') == 'keep_current_forecast'
            and data['review'].get('source_items') == []
            and data['review'].get('observation_status') == 'fresh'
            and data['review'].get('region') == 'NSW1'
            and data['review'].get('news_triage', {}).get('request_inputs')
            == planning.request_inputs(data['request'])
        ):
            print(
                json.dumps(
                    dict(
                        matching_notices=0,
                        decision='keep_current_forecast',
                        comparison='skipped',
                        saved=None,
                    )
                )
            )
            return 0
        if args.review and not custom and data['review'] != read(REF / 'news.json'):
            raise ValueError(
                "Review differs from the March example. Check for zero matches or a different "
                "request. For other cases provide all matching inputs, including the decision time."
            )
        form, result = solve(**data, decision=args.decision_at or DECISION)
        form_bytes = json.dumps(form, indent=2, allow_nan=False).encode()
        hashes = {k: hashlib.sha256(v).hexdigest() for k, v in raw.items()}
        hashes['formulation'] = hashlib.sha256(form_bytes).hexdigest()
        result['input_sha256'] = hashes
        if args.out:
            args.out.mkdir(exist_ok=False)
            with (args.out / 'formulation.json').open('xb') as stream:
                stream.write(form_bytes)
            with (args.out / 'replan.json').open('x', encoding='utf-8') as stream:
                json.dump(result, stream, indent=2, allow_nan=False)
                stream.write('\n')
        print(
            json.dumps(
                dict(
                    data=(
                        'supplied forecasts'
                        if custom
                        else 'March simulation with synthetic forecasts and workload'
                    ),
                    status=result['status'],
                    comparison=result['comparison'],
                    schedules=summary(result),
                    decision_at=result['decision_at'],
                    jobs=data['request']['jobs'],
                    notice_ids=[i['id'] for i in data['review']['source_items']],
                    saved=str(args.out) if args.out else None,
                ),
                indent=2,
            )
        )
        return int(result['status'] != 'checked_candidate')
    except KeyError as err:
        parser.error(
            f"Missing required field {err}. Check the request, review and forecast examples."
        )
    except (ValueError, TypeError, OSError, AttributeError, IndexError) as err:
        parser.error(str(err))


if __name__ == '__main__':
    raise SystemExit(main())
