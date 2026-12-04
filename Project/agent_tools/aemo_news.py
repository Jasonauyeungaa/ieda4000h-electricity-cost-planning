"""Read AEMO's public market notice files and recent NSW1 dispatch reports."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
import re

from study import live_market


NOTICE_FILE = re.compile(r'\b(NEMITWEB1_MKTNOTICE_(\d{8})\.R(\d+))\b', re.I)
REGIONS = {
    'NSW1': r'\b(?:NSW1?|New South Wales)\b',
    'QLD1': r'\b(?:QLD1?|Queensland)\b',
    'VIC1': r'\b(?:VIC1?|Victoria)\b',
    'SA1': r'\b(?:SA1|South Australia)\b',
    'TAS1': r'\b(?:TAS1?|Tasmania)\b',
    'NEM': r'\b(?:NEM-wide|all NEM regions|all regions of the NEM)\b',
}
TIMESTAMP = r'(\d{2}/\d{2}/\d{4})\s+(\d{2}:\d{2}(?::\d{2})?)'


def event_kind(text):
    """Use AEMO type and reference text, with cancellations handled first."""
    value = text.casefold()
    if re.search(r'\b(cancel(?:lation|led)?|resume[sd]?|resumption|lift(?:ed)?|cessation)\b', value):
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


def field(text, name):
    hit = re.search(rf'(?im)^[ \t]*{re.escape(name)}[ \t]*:[ \t]*([^\n]*)$', text)
    return hit[1].strip() if hit else ''


def first_timestamp(text, prefix):
    hit = re.search(rf'{prefix}{TIMESTAMP}', text, re.I | re.M)
    if hit:
        day, hour = hit.groups()
        if len(hour) == 5:
            hour += ':00'
        return datetime.strptime(f'{day} {hour}', '%d/%m/%Y %H:%M:%S').replace(
            tzinfo=live_market.NEM,
        )
    return None


def parse_notice(raw, url, expected_id):
    text = raw.decode('utf-8', errors='replace').replace('\r', '')
    notice_id = field(text, 'Notice ID')
    published = first_timestamp(text, r'^[ \t]*Creation Date[ \t]*:[ \t]*')
    if field(text, 'From') != 'AEMO' or published is None or notice_id != expected_id:
        raise ValueError('Unrecognised AEMO notice header, time or ID')
    notice_type = field(text, 'Notice Type ID')
    reference = field(text, 'External Reference')
    title = reference or field(text, 'Notice Type Description') or notice_type
    kind = event_kind(f'{notice_type} {reference}')
    explicit_region = field(text, 'Region') or field(text, 'Regions')
    if explicit_region.upper() == 'NEM':
        regions = ['NEM']
    else:
        regions = [key for key, pattern in REGIONS.items()
                   if re.search(pattern, explicit_region or reference, re.I)]
    starts = first_timestamp(
        text, r'^[ \t]*(?:Effective(?: from| time)?|Start time|From time|Constraint start time'
              r'|Cancellation time|Resumption time)'
              r'[ \t]*:[ \t]*',
    )
    ends = first_timestamp(
        text, r'^[ \t]*(?:Effective to|End time|To time|Constraint end time)[ \t]*:[ \t]*',
    )
    return {
        'id': notice_id,
        'source': 'AEMO',
        'url': url,
        'title': title,
        'published_at': published.isoformat(),
        'publication_time_basis': 'AEMO notice creation time',
        'regions': regions,
        'kind': kind,
        'effective_from': starts.isoformat() if starts else None,
        'effective_to': ends.isoformat() if ends else None,
        'effective_until_further_notice': bool(
            starts and not ends and re.search(r'\buntil further notice\b', text, re.I)
        ),
        'updates': sorted(set(re.findall(r'(?i)\b(?:market\s+notice|MN)\s+(\d{5,})\b', text))
                          - {notice_id}) if kind == 'status_update' else [],
    }


def collect_notices(source_url, cutoff, lookback, limit=60):
    listing = live_market.fetch(source_url).decode('utf-8', errors='replace')
    first_day = (cutoff - lookback).strftime('%Y%m%d')
    last_day = cutoff.strftime('%Y%m%d')
    entries = {match[1]: match[3] for match in NOTICE_FILE.finditer(listing)
               if first_day <= match[2] <= last_day}
    if not entries and not NOTICE_FILE.search(listing):
        raise ValueError('AEMO notice directory did not contain recognised files')
    names = sorted(entries, key=lambda name: int(entries[name]), reverse=True)[:limit]

    def read_one(name):
        url = source_url + name
        try:
            event = parse_notice(live_market.fetch(url), url, entries[name])
            event['available_at'] = live_market.clock().isoformat()
            return event, None
        except (OSError, ValueError) as error:
            return None, f'{name}: {error}'

    with ThreadPoolExecutor(max_workers=6) as workers:
        downloaded = list(workers.map(read_one, names))
    events = [event for event, error in downloaded if error is None]
    errors = [error for _, error in downloaded if error is not None]
    return events, {
        'url': source_url,
        'status': 'partial' if errors or len(entries) > limit else 'checked',
        'files_listed_in_date_range': len(entries),
        'files_read': len(events),
        'errors': errors,
    }


def collect_dispatch(cutoff):
    directory = live_market.DISPATCH
    reports = live_market.listed_reports(
        directory, live_market.DISPATCH_NAME, cutoff, live_market.dispatch_stamp,
    )
    prices = {}
    errors = []
    for label in sorted(reports)[-4:]:
        url = directory + reports[label]
        try:
            values, _ = live_market.dispatch_values(live_market.fetch(url))
            prices.update({stamp: price for stamp, price in values.items()
                           if cutoff - timedelta(minutes=30) < stamp <= cutoff})
        except (KeyError, OSError, ValueError) as error:
            errors.append(f'{reports[label]}: {error}')
    return [{'interval_end': stamp.isoformat(), 'price': prices[stamp]} for stamp in sorted(prices)], {
        'url': directory,
        'status': ('partial' if errors else 'checked') if prices else 'unavailable',
        'intervals_read': len(prices),
        'errors': errors,
    }
