"""Offline NSW1 review. No writes unless --out is given."""

import argparse
import json
from pathlib import Path

try:
    from notice import review, timestamp
except ImportError:
    raise SystemExit(
        "Missing notice tool. Reimport the whole Skill or provide the extracted Project path."
    )

REF = Path(__file__).resolve().parents[1] / 'references'
SNAP = REF / 'snapshot-2026-03-23.json'
JOB = REF / 'remaining-work.json'
TIME = '2026-03-23T11:50:00+10:00'


def read(path):
    if not path.is_file():
        raise ValueError(f"Missing {path.name}. Provide its path or restore the full Skill folder.")
    return json.loads(path.read_text(encoding='utf-8'))


def run(snapshot=SNAP, request=JOB, as_of=TIME):
    raw = read(snapshot)
    job = read(request)
    if not job.get('jobs'):
        raise ValueError("Supply at least one remaining job in the request.")
    if raw.get('mode', 'snapshot') != 'snapshot':
        raise ValueError("Provide an archived snapshot.")
    coverage = {'snapshot': {'status': 'supplied_snapshot', 'file': snapshot.name}}
    return review(read(REF / 'nsw1-project.json'), raw, job, timestamp(as_of), coverage)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--snapshot', type=Path)
    parser.add_argument('--request', type=Path)
    parser.add_argument('--as-of')
    parser.add_argument('--handoff', action='store_true', help='Print the full review as JSON for the scheduler')
    parser.add_argument('--out', type=Path, help='New JSON file in an existing directory')
    args = parser.parse_args()
    if (args.request or args.snapshot) and not (args.request and args.snapshot and args.as_of):
        parser.error("For your own data, supply --snapshot, --request and --as-of with UTC offset.")
    try:
        result = run(args.snapshot or SNAP, args.request or JOB, args.as_of or TIME)
        if args.out:
            with args.out.open('x', encoding='utf-8') as dest:
                json.dump(result, dest, indent=2, allow_nan=False)
        if args.handoff:
            print(json.dumps(result, allow_nan=False))
            return
        items = result['source_items']
        print(
            json.dumps(
                dict(
                    data=(
                        'supplied snapshot'
                        if args.snapshot
                        else 'March simulation with archived NSW1 data'
                    ),
                    decision=result['decision'],
                    as_of=result['as_of'],
                    observation_count=result['observation_count'],
                    latest_observation=result['latest_observation'],
                    observation_note="These historical observations do not provide a forward price path.",
                    eligible_notices=len(items),
                    matching_notices=sum(bool(i['matching_jobs']) for i in items),
                    notices=items,
                    status=result['observation_status'],
                    severity=result['news_triage']['highest_severity'],
                    price_signal=result['news_triage']['price_signal'],
                    affects=result['news_triage']['affects'],
                    forecast_adjustment=result['forecast_adjustment'],
                    saved=str(args.out) if args.out else None,
                ),
                indent=2,
            )
        )
    except KeyError as err:
        parser.error(f"Missing required field {err}. Check the example request and snapshot.")
    except (ValueError, TypeError, OSError, AttributeError) as err:
        parser.error(str(err))


if __name__ == '__main__':
    main()
