"""Offline regressions for the notice Skill. Row numbers count the header."""

import csv
import unittest
from review import REF, SNAP, run, read
from notice import review, timestamp


class NoticeTests(unittest.TestCase):
    def test_march(self):
        rec = run()
        self.assertEqual(rec['decision'], 'review_new_forecast')
        self.assertEqual(rec['forecast_adjustment'], 'none')
        self.assertEqual(rec['news_triage']['affects'], ['forecast_prices'])
        self.assertEqual(rec['news_triage']['highest_severity'], 'high')
        self.assertFalse(rec['news_triage']['price_signal'])
        self.assertEqual(rec['source_items'][0]['matching_jobs'], ['indexing'])
        self.assertEqual(rec['source_items'][0]['id'], '135948')

    def test_zero(self):
        early = run(as_of='2026-03-23T11:40:00+10:00')
        self.assertEqual(early['source_items'], [])
        self.assertEqual(early['decision'], 'keep_current_forecast')
        self.assertEqual(
            early['news_triage']['excluded_items'][0]['reason'], 'outside_review_cutoff'
        )

    def test_missing(self):
        with self.assertRaisesRegex(ValueError, 'Provide its path'):
            run(request=REF / 'absent.json')

    def test_flat_rate(self):
        job = read(REF / 'remaining-work.json')
        job['tariff'] = dict(kind='flat', rate_aud_per_kwh=0.2)
        result = review(
            read(REF / 'nsw1-project.json'),
            read(SNAP),
            job,
            timestamp('2026-03-23T11:50:00+10:00'),
            {},
        )
        self.assertEqual(result['decision'], 'keep_current_forecast')

    def test_repeated_lookup_rows(self):
        rows = []
        with (REF / 'sample.csv').open() as file:
            for number, row in enumerate(csv.DictReader(file), start=2):
                rec = run(as_of='2026-03-23T' + row['review_time'] + ':00+10:00')
                matches = [i for i in rec['source_items'] if i['id'] == row['id']]
                self.assertEqual(len(matches), int(row['expected_matches']))
                if matches:
                    rows.append(number)
        self.assertEqual(rows, [2, 5])
        print('Notice 135948 found in lookup rows', rows)


if __name__ == '__main__':
    unittest.main(verbosity=2)
