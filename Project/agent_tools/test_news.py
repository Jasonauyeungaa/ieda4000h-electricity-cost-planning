from copy import deepcopy
import json
from pathlib import Path
import unittest

from . import aemo_news, lp, market, news, replan


SKILLS = Path(__file__).resolve().parents[1] / 'skills'
FORECASTS = SKILLS / 'formulate-gpu-scheduling' / 'references' / 'market-replan'


def load(path):
    return json.loads(path.read_text())


class NewsHandoffTests(unittest.TestCase):
    def setUp(self):
        self.profile = load(news.DEFAULT_PROFILE)
        self.snapshot = load(SKILLS / 'monitor-nsw-electricity' / 'references'
                             / 'snapshot-2026-03-23.json')
        self.request = load(FORECASTS / 'remaining-work.json')
        self.current = load(FORECASTS / 'forecast-current.json')
        self.candidate = load(FORECASTS / 'forecast-candidate.json')

    def review(self, clock='11:50'):
        return news.review(self.profile, self.snapshot, self.request,
                           market.timestamp(f'2026-03-23T{clock}:00+10:00'),
                           {'fixture': {'status': 'supplied_snapshot'}})

    def test_eligible_notice_and_affected_input(self):
        before = self.review('11:40')
        self.assertEqual(before['decision'], 'keep_current_forecast')
        self.assertEqual(before['news_triage']['excluded_items'][0]['reason'], 'outside_review_cutoff')
        result = self.review()
        self.assertEqual(result['decision'], 'review_new_forecast')
        self.assertEqual(result['news_triage']['highest_severity'], 'high')
        self.assertEqual(result['news_triage']['affects'], ['forecast_prices'])
        self.assertEqual(result['source_items'][0]['matching_jobs'], ['indexing'])

    def test_flat_tariff_and_nonoverlapping_event(self):
        tariff = self.request['tariff']
        self.request['tariff'] = {'kind': 'flat', 'rate_aud_per_kwh': 0.2}
        flat = self.review()
        self.assertEqual(flat['source_items'][0]['reason'], 'confirmed_flat_tariff')
        self.assertEqual(flat['decision'], 'keep_current_forecast')
        self.request['tariff'] = tariff
        self.snapshot['events'][0]['effective_to'] = '2026-03-23T11:58:00+10:00'
        result = self.review()
        self.assertEqual(result['news_triage']['highest_severity'], 'low')
        self.assertEqual(result['source_items'][0]['matching_jobs'], [])

    def test_source_region_and_late_availability(self):
        notice = self.snapshot['events'][0]
        self.snapshot['events'] = [
            dict(notice, id='late', available_at='2026-03-23T11:51:00+10:00'),
            dict(notice, id='other-region', region='QLD1'),
            dict(notice, id='unverified', url='https://www.aemo.com.au.example.invalid/notice'),
            notice, notice.copy(),
        ]
        result = self.review()
        self.assertEqual([item['id'] for item in result['source_items']], ['135948'])
        self.assertEqual({item['reason'] for item in result['news_triage']['excluded_items']},
                         {'outside_review_cutoff', 'outside_project_region',
                          'unverified_source_or_event_type'})

    def test_cancellation_ends_an_open_pricing_event(self):
        self.snapshot['events'].append({
            'id': 'later', 'title': 'Market resumption', 'kind': 'status_update',
            'region': 'NSW1', 'url': 'https://www.aemo.com.au/market-notices',
            'published_at': '2026-03-23T11:48:00+10:00',
            'effective_from': '2026-03-23T11:59:00+10:00',
            'updates': ['135948'],
        })
        result = self.review()
        original = next(item for item in result['source_items'] if item['id'] == '135948')
        self.assertEqual(original['reason'], 'ended_before_remaining_work')
        self.assertEqual(original['severity'], 'low')
        self.assertEqual(result['decision'], 'verify_affected_inputs')

    def test_configured_site_report_is_critical_and_requires_confirmation(self):
        self.profile['sources']['site_operator'] = {
            'name': 'Synthetic site operator', 'hosts': ['site.example.invalid'],
        }
        self.profile['rules']['site_capacity'] = {
            'source': 'site_operator', 'severity': 'critical', 'affects': ['grid_power_cap_kw'],
        }
        self.snapshot['events'].append({
            'id': 'site', 'title': 'Confirmed supply limitation', 'kind': 'site_capacity',
            'region': 'NSW1', 'url': 'https://site.example.invalid/notices/site',
            'published_at': '2026-03-23T11:48:00+10:00',
            'effective_from': '2026-03-23T12:00:00+10:00',
            'effective_to': '2026-03-23T14:00:00+10:00',
        })
        result = self.review()
        self.assertEqual(result['news_triage']['highest_severity'], 'critical')
        self.assertEqual(result['decision'], 'confirm_site_inputs')
        self.assertIn('grid_power_cap_kw', result['news_triage']['affects'])

    def test_formulation_matches_the_checked_replan(self):
        review = self.review()
        proposal = lp.formulate(self.candidate, self.request)
        decision = market.timestamp('2026-03-23T11:55:00+10:00')
        result = replan.compare(review, self.current, self.candidate, self.request, decision, proposal)
        self.assertEqual(result['lp_formulation'], proposal)
        self.assertAlmostEqual(result['comparison']['forecast_cost_reduction_aud'], 0.961875)
        candidate = result['candidate']['plans']['minimum_cost']
        model_cost = sum(term['constant_aud'] + term['coefficient_aud_per_active_gpu']
                         * slot['total_allocation_gpu']
                         for term, slot in zip(proposal['model']['objective_terms'],
                                               candidate['schedule'], strict=True))
        self.assertAlmostEqual(model_cost, candidate['forecast_bill_aud'])
        altered = deepcopy(proposal)
        altered['model']['objective_terms'][0]['constant_aud'] += 1
        with self.assertRaisesRegex(ValueError, 'saved objective and constraints'):
            replan.compare(review, self.current, self.candidate, self.request, decision, altered)
        changed = deepcopy(self.request)
        changed['site']['grid_power_cap_kw'] += 1
        with self.assertRaisesRegex(ValueError, 'LP request differs'):
            replan.compare(review, self.current, self.candidate, changed, decision, proposal)

    def test_aemo_notice_parses_a_region_and_confirmation_time(self):
        raw = (
            b'From : AEMO\r\nCreation Date : 03/12/2026 16:44:05\r\n'
            b'Notice ID : 100123\r\nNotice Type ID : RECLASSIFY CONTINGENCY\r\n'
            b'External Reference : Cancellation of a line contingency in QLD1\r\n'
            b'Region: QLD1\r\nCancellation time: 03/12/2026 16:44\r\n'
            b'Refer AEMO Electricity Market Notice 100121\r\n'
        )
        item = aemo_news.parse_notice(raw, 'https://nemweb.com.au/example', '100123')
        self.assertEqual(item['published_at'], '2026-12-03T16:44:05+10:00')
        self.assertEqual(item['effective_from'], '2026-12-03T16:44:00+10:00')
        self.assertEqual(item['regions'], ['QLD1'])
        self.assertEqual(item['kind'], 'status_update')
        self.assertEqual(item['updates'], ['100121'])
