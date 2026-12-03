import copy
import json
from pathlib import Path
import unittest

from .lp import evaluate
from .market import assess, timestamp

PROJECT = Path(__file__).resolve().parents[1]
REFERENCES = PROJECT / 'skills'
FIXTURES = PROJECT.parent / 'Data/outputs/fixtures_20261114'


def read(path):
    return json.loads(path.read_text())


class ToolTests(unittest.TestCase):
    def setUp(self):
        self.market = REFERENCES / 'monitor-nsw-electricity/references'
        self.request = read(REFERENCES / 'formulate-gpu-scheduling/references/changed-request.json')
        self.forecast = read(FIXTURES / '2026-09-17_more-work/forecast_dac208de43ef51b134c1d421.json')

    def test_changed_lp_and_no_look_ahead(self):
        result = evaluate(self.forecast, self.request)
        plan = result['plans']['minimum_cost']
        self.assertEqual(plan['verification']['verdict'], 'PASS')
        self.assertAlmostEqual(plan['verification']['summary']['total_gpu_hours'], 23.5)
        self.assertLessEqual(max(row['grid_power_kw'] for row in plan['schedule']), 11.0)
        self.assertAlmostEqual(result['replay_saving_aud'], 0.0)
        changed = copy.deepcopy(self.forecast)
        changed['evaluation_actuals'] = [None] * 48
        missing = evaluate(changed, self.request)
        self.assertEqual(plan['schedule'], missing['plans']['minimum_cost']['schedule'])
        self.assertIsNone(missing['replay_saving_aud'])

    def test_missing_site_input_stops(self):
        del self.request['site']['pue']
        with self.assertRaisesRegex(KeyError, 'pue'):
            evaluate(self.forecast, self.request)

    def test_notice_cutoff_and_future_price(self):
        snapshot = read(self.market/'snapshot-2026-03-23.json')
        before = assess(snapshot, timestamp('2026-03-23T11:40:00+10:00'), 150, 300)
        after = assess(snapshot, timestamp('2026-03-23T11:50:00+10:00'), 150, 300)
        self.assertEqual(before['source_items'], [])
        self.assertEqual(after['source_items'][0]['id'], '135948')
        self.assertEqual(after['observation_count'], 6)
        self.assertEqual(after['decision'], 'review_new_forecast')
        self.assertEqual(after['forecast_adjustment'], 'none')

    def test_market_movement_and_nonconsecutive_control(self):
        snapshot = read(self.market/'snapshot-2025-06-26.json')
        cutoff = timestamp('2025-06-26T21:05:00+10:00')
        result = assess(snapshot, cutoff, 150, 300)
        self.assertAlmostEqual(min(x['change_aud_mwh'] for x in result['moves']), -13808.26)
        snapshot['observations'] = snapshot['observations'][::2]
        result = assess(snapshot, cutoff, 150, 20000)
        self.assertEqual(result['moves'], [])
        self.assertEqual(result['decision'], 'need_more_observations')

    def test_stale_input_requires_refresh(self):
        snapshot = read(self.market/'snapshot-2026-10-22.json')
        out = assess(snapshot, timestamp('2026-10-22T01:00:00+10:00'), 150, 300)
        self.assertEqual(out['decision'], 'refresh_observations')


if __name__ == '__main__':
    unittest.main()
