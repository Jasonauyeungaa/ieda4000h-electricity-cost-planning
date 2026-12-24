"""Local-only subset of the v0.2.1 WorkSwarm notice tool. See LICENSE."""

from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit
import math
import re


def numeric(x):
    if isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x):
        raise ValueError('Prices must be finite JSON numbers')
    return float(x)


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
            prices[t] = numeric(row['price'])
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
    high = [
        {'interval_end': t.isoformat(), 'price': prices[t]}
        for t in order
        if prices[t] >= high_price
    ]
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
    return {
        'as_of': cutoff.isoformat(),
        'mode': 'snapshot',
        'region': 'NSW1',
        'observation_source': source_url(snapshot['price_source_url']),
        'observation_count': len(order),
        'latest_observation': latest.isoformat() if latest else None,
        'latest_age_minutes': age.total_seconds() / 60 if age is not None else None,
        'observation_status': freshness,
        'thresholds_aud_mwh': {'five_minute_swing': swing, 'high_price': high_price},
        'moves': moves,
        'high_price_intervals': high,
        'source_items': events,
        'decision': decision,
        'forecast_adjustment': 'none',
    }


def event_kind(text):
    """Use AEMO type and reference text, with cancellations handled first."""
    value = text.casefold()
    if re.search(
        r'\b(cancel(?:lation|led)?|resume[sd]?|resumption|lift(?:ed)?|cessation)\b', value
    ):
        return 'status_update'
    if re.search(r'\bmarket suspens(?:ion|ions)\b|\bmarket\s+(?:has been |is )?suspended\b', value):
        return 'market_suspension'
    if 'administered pric' in value or 'price intervention' in value:
        return 'pricing_intervention'
    if 'lack of reserve' in value or re.search(r'\blor\s*[123]\b', value):
        return 'reserve_warning'
    if any(word in value for word in ('interconnector', 'constraint', 'contingency')):
        return 'network_constraint'
    return 'background'


LEVELS = ('none', 'low', 'medium', 'high', 'critical')


def relevant_windows(jobs, cutoff):
    windows = []
    for job in jobs:
        release = timestamp(job['release_iso'])
        deadline = timestamp(job['deadline_iso'])
        if release >= deadline:
            raise ValueError(f"Invalid release-deadline window for {job['id']}")
        if cutoff < deadline:
            windows.append((job['id'], max(release, cutoff), deadline))
    return windows


def assess_event(profile, event, cutoff, earliest, windows, tariff):
    published = timestamp(event['published_at'])
    available = timestamp(event.get('available_at', event['published_at']))
    if not earliest < published <= available <= cutoff:
        return None, 'outside_review_cutoff'
    regions = event['regions'] if 'regions' in event else [event['region']]
    if not isinstance(regions, list) or not all(isinstance(region, str) for region in regions):
        return None, 'invalid_region_metadata'
    if not set(regions).intersection(profile['relevant_regions']):
        return None, 'outside_project_region' if regions else 'region_unconfirmed'
    kind = event.get('kind') or event_kind(event['title'])
    rule = profile['rules'].get(kind)
    url = source_url(event['url'])
    if not rule or urlsplit(url).hostname not in profile['sources'][rule['source']]['hosts']:
        return None, 'unverified_source_or_event_type'

    start = timestamp(event['effective_from']) if event.get('effective_from') else None
    end = timestamp(event['effective_to']) if event.get('effective_to') else None
    if start and end and start >= end:
        return None, 'invalid_effective_window'
    matching = [
        job_id
        for job_id, first, last in windows
        if (start is None or last > start) and (end is None or first < end)
    ]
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
    confirmed = request_inputs(request)
    windows = relevant_windows(confirmed['jobs'], cutoff)
    tariff = confirmed['tariff']['kind']
    thresholds = profile['thresholds_aud_mwh']
    lookback = timedelta(hours=profile['notice_lookback_hours'])
    base = assess(
        {**snapshot, 'events': []},
        cutoff,
        numeric(thresholds['five_minute_swing']),
        numeric(thresholds['high_price']),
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
                item.update(
                    severity='low',
                    reason='ended_before_remaining_work',
                    effective_to=end,
                    effective_until_further_notice=False,
                    matching_jobs=[],
                    affects=[],
                )
            elif not end and item['severity'] == 'high':
                item.update(severity='medium', reason='subsequent_update_needs_confirmation')
    items = sorted(
        accepted.values(),
        key=lambda item: (LEVELS.index(item['severity']), item['published_at']),
        reverse=True,
    )
    highest = items[0]['severity'] if items else 'none'
    signal_start = cutoff - timedelta(minutes=30)
    price_signal = bool(
        windows
        and tariff == 'linked'
        and base['observation_status'] == 'fresh'
        and (
            any(timestamp(move['to']) > signal_start for move in base['moves'])
            or any(
                timestamp(row['interval_end']) > signal_start
                for row in base['high_price_intervals']
            )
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
    elif highest == 'high' and (
        price_signal
        or any(
            item['severity'] == 'high' and 'forecast_prices' in item['affects'] for item in items
        )
    ):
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
            'affects': sorted(
                {field for item in items for field in item['affects']}
                | ({'forecast_prices'} if price_signal else set())
            ),
            'excluded_items': excluded,
            'source_coverage': coverage,
        },
    }
