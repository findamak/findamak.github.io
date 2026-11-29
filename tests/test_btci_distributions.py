"""Distribution yields use the market close before the ex-dividend date."""
import importlib.util
from pathlib import Path
from datetime import date, datetime, timezone
import unittest
import pandas as pd

spec = importlib.util.spec_from_file_location('btci', Path(__file__).resolve().parents[1] / 'scripts/update_btci.py')
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)

class DistributionTests(unittest.TestCase):
    def test_prior_trading_close_not_ex_date_or_adjusted_close(self):
        for prefix in ('btci', 'bito'):
            with self.subTest(prefix=prefix):
                df = pd.DataFrame([
                    {'date': date(2026, 11, 23), prefix+'_raw_close': 48, prefix+'_close': 30},
                    {'date': date(2026, 11, 20), prefix+'_raw_close': 50, prefix+'_close': 29},
                ])
                ts = int(datetime(2026, 11, 23, tzinfo=timezone.utc).timestamp())
                meta = {'events': {'dividends': {'a': {'date': ts, 'amount': 1}}}}
                rows = m.compute_distribution_rows(df, meta, prefix, prefix.upper())
                self.assertEqual(len(rows), 1)
                self.assertEqual(rows[0]['close'], 50)
                self.assertEqual(rows[0]['price_date'], '2026-11-20')
                self.assertEqual(rows[0]['date'], '2026-11-23')
                self.assertEqual(rows[0]['monthly_distribution_pct'], 2)
                self.assertEqual(rows[0]['annualized_distribution_pct'], 24)

    def test_missing_or_invalid_prior_market_price_is_omitted(self):
        ts = int(datetime(2026, 11, 23, tzinfo=timezone.utc).timestamp())
        meta = {'events': {'dividends': {'a': {'date': ts, 'amount': 1}}}}
        for price in (None, float('nan'), 0, -1):
            df = pd.DataFrame([
                {'date': date(2026, 11, 19), 'btci_raw_close': 51, 'btci_close': 29},
                {'date': date(2026, 11, 20), 'btci_raw_close': price, 'btci_close': 30},
                {'date': date(2026, 11, 23), 'btci_raw_close': 48, 'btci_close': 30},
            ])
            self.assertEqual(m.compute_distribution_rows(df, meta, 'btci', 'BTCI'), [])
        self.assertEqual(m.compute_distribution_rows(df.iloc[-1:], meta, 'btci', 'BTCI'), [])
        self.assertEqual(m.compute_distribution_rows(df.drop(columns='btci_raw_close'), meta, 'btci', 'BTCI'), [])

if __name__ == '__main__':
    unittest.main()
