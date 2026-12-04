"""Find and triage project-relevant NSW electricity news for a checked LP handoff."""

import argparse
from datetime import datetime, timedelta
import json
from pathlib import Path
from urllib.parse import urlsplit

from . import aemo_news, lp, market
from study import core


DEFAULT_PROFILE = (Path(__file__).resolve().parents[1] / 'skills' / 'monitor-nsw-electricity'
                   / 'references' / 'nsw1-project.json')
LEVELS = ('none', 'low', 'medium', 'high', 'critical')


def relevant_windows(jobs, cutoff):
    windows = []
    for job in jobs:
        release = market.timestamp(job['release_iso'])
        deadline = market.timestamp(job['deadline_iso'])
        if release >= deadline:
            raise ValueError(f"Invalid release-deadline window for {job['id']}")
        if cutoff < deadline:
            windows.append((job['id'], max(release, cutoff), deadline))
    return windows


def assess_event(profile, event, cutoff, earliest, windows, tariff):
    published = market.timestamp(event['published_at'])
    available = market.timestamp(event.get('available_at', event['published_at']))
    if not earliest < published <= available <= cutoff:
        return None, 'outside_review_cutoff'
    regions = event['regions'] if 'regions' in event else [event['region']]
    if not isinstance(regions, list) or not all(isinstance(region, str) for region in regions):
        return None, 'invalid_region_metadata'
    if not set(regions).intersection(profile['relevant_regions']):
        return None, 'outside_project_region' if regions else 'region_unconfirmed'
    kind = event.get('kind') or aemo_news.event_kind(event['title'])
    rule = profile['rules'].get(kind)
    url = market.source_url(event['url'])
    if not rule or urlsplit(url).hostname not in profile['sources'][rule['source']]['hosts']:
        return None, 'unverified_source_or_event_type'

    start = market.timestamp(event['effective_from']) if event.get('effective_from') else None
    end = market.timestamp(event['effective_to']) if event.get('effective_to') else None
    if start and end and start >= end:
        return None, 'invalid_effective_window'
    matching = [job_id for job_id, first, last in windows
                if (start is None or last > start) and (end is None or first < end)]
    known_window = start is not None and (
        end is not None or event.get('effective_until_further_notice') is True
    )
    severity = rule['severity']
    affects = list(rule['affects'])
    if not matching:
        severity, reason, affects = 'low', 'outside_remaining_job_windows', []
    elif affects == ['forecast_prices'] and tariff == 'flat':
        severity, reason, affects = 'low', 'confirmed_flat_tariff', []
    elif not known_window and severity in ('high', 'critical'):
        severity, reason = 'medium', 'effective_window_unconfirmed'
    elif known_window:
        reason = 'overlaps_remaining_job_window'
    else:
        reason = 'relevant_context_confirm_impact'
    return {
        'id': event.get('id') or url,
        'title': event['title'],
        'source': profile['sources'][rule['source']]['name'],
        'url': url,
        'published_at': published.isoformat(),
        'publication_time_basis': event.get('publication_time_basis', 'source publication time'),
        'available_at': available.isoformat(),
        'availability_basis': 'recorded' if 'available_at' in event else 'source_publication_time',
        'regions': regions,
        'kind': kind,
        'source_confidence': 'context' if rule['source'] == 'weather' else 'primary_source',
        'effective_from': start.isoformat() if start else None,
        'effective_to': end.isoformat() if end else None,
        'effective_until_further_notice': event.get('effective_until_further_notice') is True,
        'severity': severity,
        'affects': affects,
        'matching_jobs': matching,
        'reason': reason,
        'updates': event.get('updates', []) if kind == 'status_update' else [],
    }, None


def review(profile, snapshot, request, cutoff, coverage):
    confirmed = lp.request_inputs(request)
    windows = relevant_windows(confirmed['jobs'], cutoff)
    tariff = confirmed['tariff']['kind']
    thresholds = profile['thresholds_aud_mwh']
    lookback = timedelta(hours=profile['notice_lookback_hours'])
    base = market.assess(
        {**snapshot, 'events': []}, cutoff, core.numeric(thresholds['five_minute_swing']),
        core.numeric(thresholds['high_price']),
    )
    if base['region'] != profile['market_region']:
        raise ValueError('Market observations do not match the project region')

    accepted, excluded = {}, []
    for event in snapshot['events']:
        if not isinstance(event, dict):
            excluded.append({'id': None, 'reason': 'insufficient_source_metadata'})
            continue
        try:
            item, reason = assess_event(profile, event, cutoff, cutoff - lookback, windows, tariff)
        except (KeyError, TypeError, ValueError):
            item, reason = None, 'insufficient_source_metadata'
        if item is None:
            excluded.append({'id': event.get('id'), 'reason': reason})
            continue
        key = item['source'], item['id']
        if key not in accepted or item['available_at'] > accepted[key]['available_at']:
            accepted[key] = item
    for update in accepted.values():
        for notice_id in update['updates']:
            item = accepted.get((update['source'], notice_id))
            if item is None or update['published_at'] <= item['published_at']:
                continue
            end = update['effective_from']
            if end and all(end <= start.isoformat() for _, start, _ in windows):
                item.update(severity='low', reason='ended_before_remaining_work',
                            effective_to=end, effective_until_further_notice=False,
                            matching_jobs=[], affects=[])
            elif not end and item['severity'] == 'high':
                item.update(severity='medium', reason='subsequent_update_needs_confirmation')
    items = sorted(accepted.values(), key=lambda item: (LEVELS.index(item['severity']),
                                                        item['published_at']), reverse=True)
    highest = items[0]['severity'] if items else 'none'
    signal_start = cutoff - timedelta(minutes=30)
    price_signal = bool(
        windows and tariff == 'linked' and base['observation_status'] == 'fresh' and (
            any(market.timestamp(move['to']) > signal_start for move in base['moves'])
            or any(market.timestamp(row['interval_end']) > signal_start
                   for row in base['high_price_intervals'])
        )
    )
    if price_signal:
        highest = max(highest, 'high', key=LEVELS.index)
    if highest == 'critical':
        decision = 'confirm_site_inputs'
    elif not windows:
        decision = 'no_remaining_work'
    elif base['observation_status'] != 'fresh':
        decision = 'refresh_observations'
    elif highest == 'high' and (price_signal or any(
        item['severity'] == 'high' and 'forecast_prices' in item['affects'] for item in items
    )):
        decision = 'review_new_forecast'
    elif highest in ('medium', 'high'):
        decision = 'verify_affected_inputs'
    elif any(source['status'] in ('partial', 'unavailable') for source in coverage.values()):
        decision = 'check_source_coverage'
    elif base['decision'] == 'need_more_observations':
        decision = base['decision']
    else:
        decision = 'keep_current_forecast'
    return {
        **base,
        'mode': snapshot.get('mode', 'snapshot'),
        'source_items': items,
        'decision': decision,
        'news_triage': {
            'schema': 'project-news.review.v1',
            'project': profile['project'],
            'topic': profile['topic'],
            'highest_severity': highest,
            'price_signal': price_signal,
            'request_inputs': confirmed,
            'remaining_job_windows': [
                {'job': job_id, 'from': start.isoformat(), 'to': end.isoformat()}
                for job_id, start, end in windows
            ],
            'affects': sorted({field for item in items for field in item['affects']}
                              | ({'forecast_prices'} if price_signal else set())),
            'excluded_items': excluded,
            'source_coverage': coverage,
        },
    }


def live_snapshot(profile, cutoff):
    sources = profile['sources']
    notice_url = sources['market_notices']['feed_url']
    dispatch_url = sources['dispatch']['url']
    lookback = timedelta(hours=profile['notice_lookback_hours'])
    try:
        events, notices = aemo_news.collect_notices(notice_url, cutoff, lookback)
    except (OSError, ValueError) as error:
        events, notices = [], {'url': notice_url, 'status': 'unavailable', 'errors': [str(error)]}
    try:
        observations, dispatch = aemo_news.collect_dispatch(cutoff)
    except (OSError, ValueError) as error:
        observations, dispatch = [], {'url': dispatch_url, 'status': 'unavailable', 'errors': [str(error)]}
    coverage = {'market_notices': notices, 'dispatch': dispatch}
    for key in sources.keys() - coverage.keys():
        coverage[key] = {'url': sources[key]['url'], 'status': 'not_checked'}
    return {
        'mode': 'live',
        'region': profile['market_region'],
        'price_unit': 'AUD/MWh',
        'price_source_url': dispatch_url,
        'observations': observations,
        'events': events,
    }, coverage


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--profile', type=Path, default=DEFAULT_PROFILE)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument('--list-sources', action='store_true')
    modes.add_argument('--live', action='store_true', help='Read current AEMO notices and dispatch')
    modes.add_argument('--snapshot', type=Path, help='Read an archived snapshot instead of the network')
    parser.add_argument('--as-of', help='Replay cutoff with an explicit UTC offset')
    parser.add_argument('--request', type=Path, help='Confirmed remaining workload and tariff')
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    try:
        profile = json.loads(args.profile.read_text())
        if args.list_sources:
            print(json.dumps({field: profile[field] for field in ('topic', 'sources')}, indent=2))
            return
        if args.request is None or args.output is None:
            raise ValueError('Provide --request and --output for a news review')
        request = json.loads(args.request.read_text())
        if args.live:
            if args.as_of:
                raise ValueError('Live collection uses the current cutoff. Use a saved snapshot for replay.')
            snapshot, coverage = live_snapshot(profile, datetime.now(market.NEM))
            cutoff = datetime.now(market.NEM)
        else:
            if not args.as_of:
                raise ValueError('A saved snapshot requires an explicit --as-of time')
            cutoff = market.timestamp(args.as_of)
            snapshot = json.loads(args.snapshot.read_text())
            coverage = {'snapshot': {'status': 'supplied_snapshot', 'file': args.snapshot.name}}
        result = review(profile, snapshot, request, cutoff, coverage)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open('x') as stream:
            json.dump(result, stream, indent=2, allow_nan=False)
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.error(str(error))
    print(args.output)


if __name__ == '__main__':
    main()
