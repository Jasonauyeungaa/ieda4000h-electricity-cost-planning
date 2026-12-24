"""Forecast contract and packet construction from v0.2.1."""

import datetime as dt
import math

SCHEMA = 'electricity.forecast.v2'


def numeric(x):
    if isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x):
        raise ValueError('Prices must be finite JSON numbers')
    return float(x)


def validate(d):
    if not isinstance(d, dict) or d.get('schema') != SCHEMA:
        raise ValueError('Expected an electricity.forecast.v2 export from the prediction study')
    if (
        d.get('region') != 'NSW1'
        or d.get('price_unit') != 'AUD/MWh'
        or d.get('currency') != 'AUD'
        or d.get('interval_minutes') != 30
    ):
        raise ValueError('Region, currency or interval units do not match the contract')
    for key in [
        'export_id',
        'model',
        'model_version',
        'generated_at',
        'forecast_origin',
        'input_cutoff',
        'kind',
    ]:
        if not isinstance(d.get(key), str) or not d[key]:
            raise ValueError('Missing provenance: ' + key)
    times = []
    for key in ['generated_at', 'forecast_origin', 'input_cutoff']:
        t = dt.datetime.fromisoformat(d[key].replace('Z', '+00:00'))
        if t.tzinfo is None:
            raise ValueError('Provenance timestamps need explicit time zones')
    if dt.datetime.fromisoformat(d['input_cutoff']) > dt.datetime.fromisoformat(
        d['forecast_origin']
    ):
        raise ValueError('Input cutoff cannot be after origin')
    if d['kind'].startswith('forward_'):
        cutoff, issued, origin = (
            dt.datetime.fromisoformat(d[k])
            for k in ('input_cutoff', 'generated_at', 'forecast_origin')
        )
        if not cutoff <= issued < origin:
            raise ValueError('Forward predictions must be saved before the first target')
    slots = d.get('slots')
    is_live = d['kind'] == 'live_aemo_predispatch'
    if not isinstance(slots, list) or not (16 <= len(slots) <= 48 if is_live else len(slots) == 48):
        raise ValueError(
            'AEMO live plans require 16 to 48 half-hours'
            if is_live
            else 'Exactly 48 forecast intervals are required'
        )
    for row in slots:
        a = dt.datetime.fromisoformat(row['target_start'])
        b = dt.datetime.fromisoformat(row['target_end'])
        if (
            a.tzinfo is None
            or a.utcoffset() != dt.timedelta(hours=10)
            or b.utcoffset() != dt.timedelta(hours=10)
            or a.minute not in [0, 30]
            or a.second
            or a.microsecond
            or b - a != dt.timedelta(minutes=30)
        ):
            raise ValueError('Targets must be 30-minute NEM UTC+10 intervals')
        if times and a != times[-1] + dt.timedelta(minutes=30):
            raise ValueError('Forecast targets contain a gap, overlap or duplicate')
        numeric(row['price'])
        times.append(a)
    if times[0] != dt.datetime.fromisoformat(d['forecast_origin']):
        raise ValueError('Origin does not match first target')
    actual = d.get('evaluation_actuals', [None] * len(d['slots']))
    if not isinstance(actual, list) or len(actual) != len(slots):
        raise ValueError('Evaluation actuals must match the forecast intervals')
    for x in actual:
        if x is not None:
            numeric(x)
    return d


def packet(d, rates, scenario='standard'):
    origin = dt.datetime.fromisoformat(d['forecast_origin'])
    end = dt.datetime.fromisoformat(d['slots'][-1]['target_end'])
    jobs = [('batch-a', 9, 17, 6, 4), ('batch-b', 13, 23, 9, 6), ('nightly', 20, 24, 10, 8)]
    if d['kind'] == 'live_aemo_predispatch':
        jobs = [('batch-a', 0, 4, 6, 5), ('batch-b', 1, 6, 9, 6), ('nightly', 2, 8, 10, 8)]
    if scenario == 'more-work':
        jobs = [(i, a, b, w * 1.5, g) for i, a, b, w, g in jobs]
    if scenario == 'earlier':
        jobs = [(i, a, b - 2, w, g) for i, a, b, w, g in jobs]
    if scenario not in ['standard', 'more-work', 'earlier']:
        raise ValueError('Unknown scenario')
    js = [
        {
            'id': i,
            'release_iso': (origin + dt.timedelta(hours=a)).isoformat(),
            'deadline_iso': (origin + dt.timedelta(hours=b)).isoformat(),
            'required_gpu_hours': w,
            'max_parallel_gpu': g,
        }
        for i, a, b, w, g in jobs
    ]
    table = []
    for r, rate in zip(d['slots'], rates):
        a = dt.datetime.fromisoformat(r['target_start'])
        b = dt.datetime.fromisoformat(r['target_end'])
        e = '24:00' if b.date() > a.date() else b.strftime('%H:%M')
        table.append({'start': a.strftime('%H:%M'), 'end': e, 'rate_aud_per_kwh': rate})
    return {
        'schema_version': '1.0',
        'synthetic': True,
        'label': 'Declared computing-workload study',
        'meta': {'check_stale': False},
        'site': {
            'id': 'declared-site',
            'currency': 'AUD',
            'time_zone': '+10:00',
            'interval_minutes': 30,
            'it_base_load_kw': 8,
            'incremental_kw_per_gpu': 0.45,
            'pue': 1.25,
            'flex_compute_capacity_gpu': 24,
            'grid_power_cap_kw': 40,
            'budget': None,
        },
        'window': {'start_iso': origin.isoformat(), 'end_iso': end.isoformat()},
        'tariff': {
            'kind': 'dynamic',
            'effective_date': origin.date().isoformat(),
            'expiry_date': end.date().isoformat(),
            'table': table,
        },
        'jobs': js,
    }
