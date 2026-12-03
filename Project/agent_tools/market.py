"""Review time-stamped NSW1 observations and notices, and gate a forecast refresh."""
import argparse
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from urllib.parse import urlsplit

from study import core

NEM = timezone(timedelta(hours=10))
OBSERVATION_MAX_AGE = timedelta(minutes=15)


def timestamp(value):
    t = datetime.fromisoformat(value)
    if t.tzinfo is None or t.utcoffset() is None:
        raise ValueError('Provide an explicit UTC offset on every timestamp')
    return t.astimezone(NEM)


def source_url(value):
    url = urlsplit(value)
    if url.scheme != 'https' or not url.hostname or url.username or url.password:
        raise ValueError('Sources must use an HTTPS URL without embedded credentials')
    return value


def assess(snapshot, cutoff, swing, high_price):
    if snapshot['region'] != 'NSW1' or snapshot['price_unit'] != 'AUD/MWh':
        raise ValueError('Expected NSW1 prices in AUD/MWh')
    if swing <= 0:
        raise ValueError('The five-minute swing threshold must be positive')
    earliest = cutoff - timedelta(hours=24)
    prices = {}
    for row in snapshot['observations']:
        t = timestamp(row['interval_end'])
        if earliest < t <= cutoff:
            if t.minute % 5 or t.second or t.microsecond or t in prices:
                raise ValueError('Expected unique five-minute interval ends')
            prices[t] = core.numeric(row['price'])
    order = sorted(prices)
    moves = []
    adjacent = 0
    for a, b in zip(order, order[1:]):
        if b - a != timedelta(minutes=5):
            continue
        adjacent += 1
        change = prices[b] - prices[a]
        if abs(change) >= swing:
            moves.append({'from': a.isoformat(), 'to': b.isoformat(), 'change_aud_mwh': change})
    high = [{'interval_end': t.isoformat(), 'price': prices[t]} for t in order if prices[t] >= high_price]
    notices = {}
    for event in snapshot['events']:
        published = timestamp(event['published_at'])
        if not (earliest < published <= cutoff) or event['region'] not in ('NSW1', 'NEM'):
            continue
        link = source_url(event['url'])
        entry = {field: event[field] for field in ('source', 'title', 'region', 'url')}
        entry.update(id=event.get('id'), published_at=published.isoformat())
        key = (entry['source'], entry['id'] or link)
        if key not in notices or published > timestamp(notices[key]['published_at']):
            notices[key] = entry
    latest = order[-1] if order else None
    age = cutoff - latest if latest else None
    freshness = 'fresh' if age is not None and age <= OBSERVATION_MAX_AGE else 'missing_or_stale'
    events = sorted(notices.values(), key=lambda event: event['published_at'])
    if freshness != 'fresh':
        decision = 'refresh_observations'
    elif moves or high or events:
        decision = 'review_new_forecast'
    elif adjacent == 0:
        decision = 'need_more_observations'
    else:
        decision = 'keep_current_forecast'
    return {'as_of': cutoff.isoformat(), 'mode': 'snapshot', 'region': 'NSW1',
            'observation_source': source_url(snapshot['price_source_url']),
            'observation_count': len(order), 'latest_observation': latest.isoformat() if latest else None,
            'latest_age_minutes': age.total_seconds() / 60 if age is not None else None,
            'observation_status': freshness,
            'thresholds_aud_mwh': {'five_minute_swing': swing, 'high_price': high_price},
            'moves': moves, 'high_price_intervals': high, 'source_items': events,
            'decision': decision, 'forecast_adjustment': 'none'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--snapshot', type=Path, required=True)
    parser.add_argument('--as-of', help='ISO 8601 time with UTC offset for a historical replay')
    parser.add_argument('--swing', type=float, required=True, help='Absolute five-minute move in AUD/MWh')
    parser.add_argument('--high-price', type=float, required=True, help='High price threshold in AUD/MWh')
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--refresh', action='store_true', help='Fetch an AEMO Pre-dispatch candidate for a current alert')
    args = parser.parse_args()
    if args.refresh and args.as_of:
        parser.error('Run a historical replay without a live forecast refresh')
    try:
        cutoff = timestamp(args.as_of) if args.as_of else datetime.now(NEM)
        snapshot = json.loads(args.snapshot.read_text())
        result = assess(snapshot, cutoff, core.numeric(args.swing), core.numeric(args.high_price))
        if args.refresh and result['decision'] == 'review_new_forecast':
            from study.live_market import predispatch_export
            try:
                result['candidate_forecast'] = predispatch_export()
                result['forecast_adjustment'] = 'stored_for_review'
            except (OSError, ValueError) as exc:
                result['refresh_error'] = str(exc)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open('x') as stream:
            json.dump(result, stream, indent=2, allow_nan=False)
    except (OSError, KeyError, TypeError, ValueError) as exc:
        parser.error(str(exc))
    print(args.output)


if __name__ == '__main__':
    main()
