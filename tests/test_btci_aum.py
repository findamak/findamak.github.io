import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location('update_btci', Path(__file__).resolve().parents[1] / 'scripts/update_btci.py')
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)

class AumTests(unittest.TestCase):
    def test_net_assets(self):
        self.assertEqual(m.parse_net_assets('<td>Net Assets</td><td>$1,085,389,587</td>'), 1085389587)
        self.assertEqual(m.parse_net_assets('<span>Net Assets</span> <b>$1,161,052,307</b>'), 1161052307)
    def test_shares(self):
        page = '<td>Shares Outstanding</td><td>42,730,000</td>'
        self.assertEqual(m.parse_shares(page), 42730000)
        for text in ['Shares outstanding.', 'Shares Outstanding 0', 'Shares Outstanding 4.5M', 'Shares Outstanding 12,34']:
            with self.assertRaises(ValueError):
                m.parse_shares(text)

    def test_history(self):
        old = [{'date': '2026-12-11', 'shares': 42730000, 'source': 'CompaniesMarketCap'}]
        self.assertEqual(m.merge_shares(old, {}), old)
        record = dict(as_of='2026-12-14', shares_outstanding=42730000)
        saved = m.merge_shares(old, record)
        self.assertEqual(len(saved), 2)
        self.assertEqual(m.merge_shares(saved, record), saved)
        self.assertEqual(m.merge_shares(saved, dict(record, shares_outstanding=0)), saved)
        self.assertEqual(m.merge_shares(saved, dict(record, as_of='2099-12-31')), saved)
        corrected = m.merge_shares(saved, dict(record, shares_outstanding=43000000))
        self.assertEqual(corrected[-1]['shares'], 43000000)
        self.assertEqual(m.fund_date('Fund Details As of: 12/14/2026'), '2026-12-14')
        self.assertIsNone(m.fund_date('As of: 12/14/2026'))

    def test_missing_is_not_zero(self):
        with self.assertRaises(ValueError):
            m.parse_net_assets('<p>No fund data</p>')

if __name__ == '__main__':
    unittest.main()
