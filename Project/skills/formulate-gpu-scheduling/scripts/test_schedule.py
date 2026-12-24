"""Offline regressions for the scheduling Skill. Row numbers count the header."""

import csv
import unittest
from schedule import REF, read, solve


def inputs():
    return [
        read(REF / name)
        for name in (
            'news.json',
            'forecast-current.json',
            'forecast-candidate.json',
            'remaining-work.json',
        )
    ]


class ScheduleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.form, cls.result = solve(*inputs())

    def test_common_prices(self):
        compare = self.result['comparison']
        self.assertEqual(compare['original_repricing_check'], 'PASS')
        self.assertAlmostEqual(compare['original_schedule_aud'], 34.0575)
        self.assertAlmostEqual(compare['replanned_schedule_aud'], 33.095625)
        self.assertAlmostEqual(compare['forecast_cost_reduction_aud'], 0.961875)
        self.assertEqual(self.form, self.result['lp_formulation'])

    def test_hours_deadline_power(self):
        for key, first in [('current', 0), ('candidate', 4)]:
            plan = self.result[key]['plans']['minimum_cost']
            self.assertEqual(plan['verification']['verdict'], 'PASS')
            self.assertAlmostEqual(plan['verification']['summary']['total_gpu_hours'], 6)
            active = [r for r in plan['schedule'] if r['total_allocation_gpu'] > 0]
            self.assertEqual([r['interval_index'] for r in active], list(range(first, first + 4)))
            self.assertLessEqual(max(r['grid_power_kw'] for r in active), 11)
            self.assertLessEqual(active[-1]['end_iso'], '2026-03-23T16:00:00+10:00')

    def test_missing(self):
        with self.assertRaisesRegex(ValueError, 'Provide its path'):
            read(REF / 'absent.json')

    def test_mismatch(self):
        data = inputs()
        data[3]['jobs'][0]['required_gpu_hours'] = 7.5
        with self.assertRaisesRegex(ValueError, 'differs'):
            solve(*data)

    def test_quiet(self):
        data = inputs()
        data[0].update(decision='keep_current_forecast', source_items=[])
        with self.assertRaisesRegex(ValueError, 'Skip comparison'):
            solve(*data)

    def test_future_issue(self):
        data = inputs()
        data[2]['generated_at'] = '2026-03-23T11:56:00+10:00'
        with self.assertRaisesRegex(ValueError, 'decision time'):
            solve(*data)

    def test_repeated_lookup_rows(self):
        schedule = self.result['candidate']['plans']['minimum_cost']['schedule']
        rows = []
        with (REF / 'sample.csv').open() as file:
            for number, row in enumerate(csv.DictReader(file), start=2):
                count = sum(r['allocations_gpu'].get(row['id'], 0) > 0 for r in schedule)
                self.assertEqual(count, int(row['expected_active_slots']))
                if count:
                    rows.append(number)
        self.assertEqual(rows, [2, 5])
        print('Job indexing found in lookup rows', rows)


if __name__ == '__main__':
    unittest.main(verbosity=2)
