"""Distribution yields use the market close before the ex-dividend date."""
import importlib.util
from pathlib import Path
from datetime import date, datetime, timezone
import unittest
from unittest.mock import patch
import pandas as pd

spec = importlib.util.spec_from_file_location('btci', Path(__file__).resolve().parents[1] / 'scripts/update_btci.py')
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)

class DistributionTests(unittest.TestCase):
    def test_issuer_calendar_skips_blank_future_rows(self):
        page = '<table><tr><th>Declaration Date</th><th>Ex-Div Date</th><th>Record Date</th><th>Payable Date</th><th>Amount ($)</th></tr><tr><td>12/15/2026</td><td>12/16/2026</td><td>12/16/2026</td><td>12/18/2026</td><td>$0.3878</td></tr><tr><td>01/01/2027</td><td>01/02/2027</td><td></td><td></td><td></td></tr></table>'
        self.assertEqual(m.neos_events(page), {'2026-12-16': 0.3878})

    def test_two_bito_payments_and_missing_yahoo_close(self):
        events = m.proshares_events([{'Symbol':'BITO','ExDate':'2026-12-23T00:00:00','Dividend':'.031322'},
                                     {'Symbol':'BITO','ExDate':'2026-12-01T00:00:00','Dividend':'.031943'}])
        dates = [date(2026,11,30),date(2026,12,1),date(2026,12,21),date(2026,12,22),date(2026,12,23)]
        df = pd.DataFrame({'date':dates,'bito_raw_close':[15.45,15,11.83,None,12.45]})
        meta = {'trading_dates': dates}
        rows = m.merged_rows(df, meta, 'bito', events, [], {'2026-12-22':12.42})
        self.assertEqual([x['distribution'] for x in rows], [0.031322,0.031943])
        self.assertEqual(rows[0]['annualized_distribution_pct'], 3.03)
        self.assertEqual(rows[0]['price_source'], 'ProShares')
        self.assertEqual(m.merged_rows(df, meta, 'bito', {}, rows, {}), rows)
        self.assertEqual(len(m.merged_rows(df, meta, 'bito', events, [], {'2026-12-21':11.83})), 1)

    def test_cached_issuer_beats_rounded_yahoo_and_fresh_issuer_wins(self):
        df = pd.DataFrame({'date':[date(2026,12,15),date(2026,12,16)],'btci_raw_close':[17.96,16.96]})
        ts = datetime(2026,12,16,tzinfo=timezone.utc).timestamp()
        meta = {'events':{'dividends':{'a':{'amount':.388,'date':ts}}}}
        fallback = m.merged_rows(df,meta,'btci',{},[],{})
        self.assertEqual(fallback[0]['source'],'Yahoo Finance')
        rows = m.merged_rows(df,meta,'btci',{'2026-12-16':.3878},fallback,{})
        self.assertEqual(rows[0]['annualized_distribution_pct'],25.91)
        self.assertEqual(m.merged_rows(df,meta,'btci',{},rows,{}),rows)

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

    def test_downloaded_missing_prior_session_is_not_replaced_by_older_close(self):
        dates = [date(2026, 11, day) for day in (19, 20, 23)]
        timestamps = [int(datetime.combine(day, datetime.min.time(), timezone.utc).timestamp())
                      for day in dates]
        for prefix in ('btci', 'bito'):
            for prior_raw_close in (None, 50):
                with self.subTest(prefix=prefix, prior_raw_close=prior_raw_close):
                    payload = {'chart': {'result': [{
                        'timestamp': timestamps,
                        'indicators': {
                            'quote': [{'close': [51, prior_raw_close, 48]}],
                            'adjclose': [{'adjclose': [29, None, 30]}],
                        },
                        'events': {'dividends': {'a': {'date': timestamps[-1], 'amount': 1}}},
                    }]}}
                    with patch.object(m, '_get_json', return_value=payload):
                        df, meta = m.download_yahoo_history(prefix.upper(), prefix)
                    self.assertNotIn(dates[1], list(df['date']))
                    self.assertEqual(m.compute_distribution_rows(df, meta, prefix, prefix.upper()), [])
                    self.assertEqual(meta['trading_dates'], dates)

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
