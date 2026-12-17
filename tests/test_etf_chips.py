import unittest
from pathlib import Path
from scripts import update_etf as etf


class Chips(unittest.TestCase):
    def test_sections(self):
        page = (Path(__file__).resolve().parents[1] / 'etf.html').read_text()
        for section, funds in [('asx-etf', ['SEMI', 'SMHG']), ('us-etf', ['SMH', 'SOXX'])]:
            block = page.split('id="' + section + '"')[1].split('</section>')[0]
            for ticker in funds:
                self.assertIn(ticker, etf.TICKERS)
                self.assertEqual(block.count('class="ticker">' + ticker + '<'), 1)

    def test_short_history(self):
        sample = ('November 2026 VanEck Global Semiconductor ETF SMHG Inception date Performance 04 August 2026 '
                  'Since Inception Total return -6.64 -11.68 -- -- -- -- -14.78 Fundamentals '
                  'SMHG index -6.54 -11.58 -19.15 48.55 41.07 24.89 -14.69 Dividend yield 0.80%')
        p, y = etf.parse_chip('SMHG', sample, 'issuer')
        self.assertTrue(p['cumulative'])
        self.assertEqual((p['value'], y['value'], p['as_of']), (-14.78, 0.8, '2026-11-30'))
        self.assertIn('portfolio', y['basis'].lower())
        with self.assertRaises(ValueError):
            etf.parse_chip('SMHG', sample.replace('Total return', 'Index return'), 'issuer')
