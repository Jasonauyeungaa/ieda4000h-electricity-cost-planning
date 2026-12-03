"""Evaluate the scheduling model with saved NSW1 price predictions."""
import argparse
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from . import core

NEM = timezone(timedelta(hours=10))
SLOT = timedelta(minutes=30)
MODELS = {
    'cnn_12_0_d3': '12-month CNN (3 layers)',
    'cnn_18_0': '18-month CNN (2 layers)',
    'fnn_18_0': '18-month FNN',
    'lstm_18_0': '18-month LSTM',
    'Previous day': 'Adjusted previous day',
    'Previous week': 'Previous week',
}
FORWARD_MODELS = ('Price-only CNN', 'CNN + bias correction', 'CNN + bias + notices')


def read(path):
    content = path.read_bytes()
    return json.loads(content), hashlib.sha256(content).hexdigest()


def write(path, payload):
    encoded = json.dumps(payload, indent=2, allow_nan=False) + '\n'
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(encoded.encode())
            stream.close()
            os.link(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)


def export(origin, label, prices, actual, source_sha, *, kind='historical_replay',
           issued_at=None, cutoff=None, slots=None, source_id=None, weights=None):
    starts = [origin + i * SLOT for i in range(48)]
    if slots is not None and [datetime.fromisoformat(s) for s in slots] != starts:
        raise ValueError('Prediction timestamps do not match the 48 target intervals')
    provenance = f'{kind}|{origin.isoformat()}|{label}|{source_sha}'
    doc = {
        'schema': core.SCHEMA,
        'export_id': hashlib.sha256(provenance.encode()).hexdigest()[:24],
        'kind': kind, 'region': 'NSW1', 'price_unit': 'AUD/MWh', 'currency': 'AUD',
        'interval_minutes': 30, 'forecast_origin': origin.isoformat(),
        'generated_at': issued_at or core.stamp(),
        'input_cutoff': cutoff or (origin - timedelta(minutes=15)).isoformat(),
        'model': label, 'model_version': f'price-study-{source_sha[:12]}',
        'source_sha256': source_sha, 'source_issue': source_id, 'weight_sha256': weights,
        'slots': [{'target_start': start.isoformat(),
                   'target_end': (start + SLOT).isoformat(), 'price': price}
                  for start, price in zip(starts, prices, strict=True)],
        'evaluation_actuals': actual,
    }
    return core.validate(doc)


def bill_result(doc):
    run = core.run_export(doc, doc['source_sha256'], doc['source_issue'] or 'Price prediction backtest',
                          save=False)
    early, lp = run['plans']
    return {
        'start_early_forecast_aud': early['forecast_cost'],
        'lp_forecast_aud': lp['forecast_cost'],
        'forecast_saving_aud': run['predicted_saving'],
        'start_early_observed_aud': early['actual_cost'],
        'lp_observed_aud': lp['actual_cost'],
        'observed_saving_aud': run['actual_saving'],
        'checks': [early['check']['verdict'], lp['check']['verdict']],
    }


def totals(rows):
    historical = [row['observed_saving_aud'] for row in rows]
    return {
        'days': len(rows),
        'start_early_observed_aud': sum(row['start_early_observed_aud'] for row in rows),
        'lp_observed_aud': sum(row['lp_observed_aud'] for row in rows),
        'observed_saving_aud': sum(historical),
        'cheaper_days': sum(saving > 1e-6 for saving in historical),
        'costlier_days': sum(saving < -1e-6 for saving in historical),
        'tied_days': sum(abs(saving) <= 1e-6 for saving in historical),
    }


def replay_rows(rows, digest):
    return [
        {'day': day, **bill_result(export(
            datetime.fromisoformat(day).replace(tzinfo=NEM), label, forecast, actual, digest,
            cutoff=cutoff))}
        for day, label, forecast, actual, cutoff in rows
    ]


def backtest(depth_path, notice_path):
    depth, depth_sha = read(depth_path)
    notices, notice_sha = read(notice_path)
    by_model = {row.get('checkpoint', row['method']): row for row in depth['results']}
    models = []
    for key, label in MODELS.items():
        row = by_model[key]
        daily = replay_rows(((day, label, forecast, actual, None)
                             for day, forecast, actual in zip(
                                 depth['test_days'], row['forecast'], depth['actual'], strict=True)), depth_sha)
        models.append({'model': label, 'checkpoint': key, 'validation_mae': row['validation_mae'],
                       'mae': row['mae'], 'rmse': row['rmse'], **totals(daily), 'daily': daily})

    variants = []
    for index, (label, metrics) in enumerate(zip(FORWARD_MODELS, notices['results'], strict=True)):
        daily = replay_rows(((row['day'], label, row['forecasts'][index], row['actual'], row['cutoff'])
                             for row in notices['daily']), notice_sha)
        variants.append({'model': label, 'mae': metrics['mae'], 'rmse': metrics['rmse'],
                         **totals(daily), 'daily': daily})
    return {'design': 'Same 25 GPU-hours, 24-GPU site, 40 kW cap and linked tariff. '
                      'Both plans are fixed from forecast prices before observed repricing.',
            'sources': {'depth-study': {'file': depth_path.name, 'sha256': depth_sha},
                        'agent-study': {'file': notice_path.name, 'sha256': notice_sha}},
            'main': models, 'notice_study': variants}


def forward(issue_path, outcome_path=None):
    issue, digest = read(issue_path)
    origin = datetime.fromisoformat(issue['target_start'])
    issued = datetime.fromisoformat(issue['issued_at'])
    cutoff = datetime.fromisoformat(issue['input_cutoff'])
    if not cutoff <= issued < origin:
        raise ValueError('Forecast must be saved after the input cutoff and before its first target')
    if tuple(issue['labels']) != FORWARD_MODELS or issue['mode'] not in ('rolling', 'day-ahead'):
        raise ValueError('Expected a matched rolling or day-ahead prediction')
    outcome, outcome_sha = read(outcome_path) if outcome_path else ({}, None)
    if outcome_path and outcome_path.name != issue_path.name:
        raise ValueError('Outcome filename must match the forecast issue filename')
    actual = outcome.get('actual', [None] * 48)
    finished = all(value is not None for value in actual)
    if outcome and finished and datetime.fromisoformat(outcome['observation_time']) < origin + 48 * SLOT:
        raise ValueError('Full forward observations must be collected after the target window')
    exports = [
        export(origin, label, prices, [None] * 48, digest,
               kind='forward_saved', issued_at=issue['issued_at'], cutoff=issue['input_cutoff'],
               slots=issue['slots'], source_id=issue['id'], weights=issue['checkpoint_sha256'])
        for label, prices in zip(FORWARD_MODELS, issue['forecasts'], strict=True)
    ]
    rows = []
    for doc in exports:
        scored = core.validate({**doc, 'evaluation_actuals': actual})
        row = {'model': doc['model'], **bill_result(scored)}
        if finished:
            errors = [abs(slot['price'] - value) for slot, value in zip(doc['slots'], actual, strict=True)]
            row['mae'] = sum(errors) / len(errors)
            row['rmse'] = (sum(error ** 2 for error in errors) / len(errors)) ** 0.5
        rows.append(row)
    report = {
        'issue': issue['id'], 'issue_sha256': digest, 'outcome_sha256': outcome_sha,
        'mode': issue['mode'], 'checkpoint': issue['checkpoint'], 'notices': len(issue['notices']),
        'issued_at': issue['issued_at'], 'target_start': origin.isoformat(),
        'target_end': (origin + 48 * SLOT).isoformat(), 'evaluated_at': core.stamp(),
        'observed_slots': sum(value is not None for value in actual), 'required_slots': 48,
        'status': 'complete' if finished else 'pending', 'models': rows,
        'limits': 'Price predictions were saved before the first target. '
                  '4000H schedules are simulated from these fixed prices, with job windows '
                  'relative to the target start. Rolling issues have an off-midnight origin.',
    }
    return report, exports


def comparison():
    """Load the stored handoff summaries without the per-date breakdown."""
    folder = core.DATA / 'outputs' / 'forecast-handoff'
    history = folder / 'backtest.json'
    backtest_report = read(history)[0] if history.is_file() else None
    if backtest_report:
        for name in ('main', 'notice_study'):
            backtest_report[name] = [
                {key: value for key, value in row.items() if key != 'daily'}
                for row in backtest_report[name]
            ]
    reports = [read(path)[0] for path in folder.glob('forward_*.json')]
    newest = max(reports, key=lambda row: (datetime.fromisoformat(row['target_start']),
                                           datetime.fromisoformat(row['evaluated_at'])), default=None)
    return {'backtest': backtest_report, 'forward': newest}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest='mode', required=True)
    history = modes.add_parser('backtest')
    history.add_argument('--depth', type=Path, required=True)
    history.add_argument('--notices', type=Path, required=True)
    live = modes.add_parser('forward')
    live.add_argument('--issue', type=Path, required=True)
    live.add_argument('--outcome', type=Path)
    live.add_argument('--imports', type=Path)
    for mode in (history, live):
        mode.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.mode == 'backtest':
            report = backtest(args.depth, args.notices)
        else:
            report, exports = forward(args.issue, args.outcome)
            if args.imports:
                for doc in exports:
                    path = args.imports / f"forecast_{doc['export_id']}.json"
                    if path.exists() and read(path)[0] == doc:
                        continue
                    write(path, doc)
        write(args.output, report)
    except (KeyError, OSError, TypeError, ValueError) as exc:
        parser.error(str(exc))
    print(args.output)


if __name__ == '__main__':
    main()
