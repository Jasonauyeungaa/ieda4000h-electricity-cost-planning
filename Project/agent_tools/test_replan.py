import copy
from datetime import timedelta
import json
from pathlib import Path
import unittest

from . import market, replan


SKILLS = Path(__file__).resolve().parents[1] / 'skills'
EXAMPLE = SKILLS / 'formulate-gpu-scheduling' / 'references' / 'market-replan'


def read(path):
    return json.loads(path.read_text())


class MarketReplanTests(unittest.TestCase):
    def setUp(self):
        self.snapshot = read(SKILLS / 'monitor-nsw-electricity' / 'references'
                             / 'snapshot-2026-03-23.json')
        self.current = read(EXAMPLE / 'forecast-current.json')
        self.candidate = read(EXAMPLE / 'forecast-candidate.json')
        self.request = read(EXAMPLE / 'remaining-work.json')
        self.decision_at = market.timestamp('2026-03-23T11:55:00+10:00')
        self.review = market.assess(
            self.snapshot, market.timestamp('2026-03-23T11:50:00+10:00'), 150, 300,
        )

    def test_notice_triggers_a_checked_same_window_replan(self):
        result = replan.compare(self.review, self.current, self.candidate, self.request,
                                self.decision_at)
        self.assertEqual(result['market_review']['source_items'][0]['id'], '135948')
        self.assertEqual(result['status'], 'checked_candidate')
        for name, first_gpu_slot in (('current', 0), ('candidate', 4)):
            plan = result[name]['plans']['minimum_cost']
            self.assertEqual(plan['verification']['verdict'], 'PASS')
            self.assertEqual(plan['verification']['summary']['total_gpu_hours'], 6)
            self.assertIsNone(plan['observed_replay_bill_aud'])
            active = [row['interval_index'] for row in plan['schedule']
                      if row['total_allocation_gpu'] > 0]
            self.assertEqual(active, list(range(first_gpu_slot, first_gpu_slot + 4)))
        # 6 GPU-hours x 0.45 kW/GPU x 1.25 PUE x A$0.285/kWh difference.
        difference = result['comparison']
        self.assertEqual(difference['original_repricing_check'], 'PASS')
        self.assertAlmostEqual(difference['forecast_cost_reduction_aud'], .961875)
        self.assertAlmostEqual(difference['original_schedule_aud'], 34.0575)
        self.assertAlmostEqual(difference['replanned_schedule_aud'], 33.095625)

    def test_quiet_and_expired_market_reviews_do_not_replan(self):
        before_notice = market.assess(
            self.snapshot, market.timestamp('2026-03-23T11:40:00+10:00'), 150, 300,
        )
        with self.assertRaisesRegex(ValueError, 'recommending forecast review'):
            replan.compare(before_notice, self.current, self.candidate, self.request,
                           self.decision_at)
        old_decision = market.timestamp('2026-03-23T12:10:00+10:00')
        with self.assertRaisesRegex(ValueError, 'still be fresh'):
            replan.compare(self.review, self.current, self.candidate, self.request,
                           old_decision)

    def test_wrong_horizon_and_future_issue_are_rejected(self):
        shifted = copy.deepcopy(self.candidate)
        shifted['forecast_origin'] = '2026-03-24T12:00:00+10:00'
        for slot in shifted['slots']:
            for key in ('target_start', 'target_end'):
                slot[key] = (market.timestamp(slot[key]) + timedelta(days=1)).isoformat()
        with self.assertRaisesRegex(ValueError, 'same window'):
            replan.compare(self.review, self.current, shifted, self.request, self.decision_at)
        late = dict(self.candidate, generated_at='2026-03-23T11:56:00+10:00')
        with self.assertRaisesRegex(ValueError, 'candidate at decision time'):
            replan.compare(self.review, self.current, late, self.request, self.decision_at)

    def test_observed_targets_do_not_enter_the_comparison(self):
        actuals = dict(self.candidate, evaluation_actuals=[1_000] * 48)
        original = replan.compare(self.review, self.current, self.candidate, self.request,
                                  self.decision_at)
        with_actuals = replan.compare(self.review, self.current, actuals, self.request,
                                      self.decision_at)
        self.assertEqual(original, with_actuals)

    def test_tight_grid_cap_yields_no_comparable_schedule(self):
        # The full-day capacity bound passes, but the job has only four hours.
        self.request['site']['grid_power_cap_kw'] = 8.1
        result = replan.compare(self.review, self.current, self.candidate, self.request,
                                self.decision_at)
        self.assertEqual(result['status'], 'infeasible')
        self.assertIsNone(result['comparison'])
        self.assertEqual(result['candidate']['plans']['minimum_cost']['status'], 'infeasible')

    def test_full_day_capacity_precheck_rejects_impossible_request(self):
        self.request['site']['grid_power_cap_kw'] = 7.6
        with self.assertRaisesRegex(ValueError, 'aggregate infeasible'):
            replan.compare(self.review, self.current, self.candidate, self.request,
                           self.decision_at)
