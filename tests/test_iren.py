import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


class Research(unittest.TestCase):
    def test_navigation(self):
        self.assertFalse('iren-hut' in (ROOT / 'dashboard.html').read_text())
        for name in ['index.html', 'dashboard.html']:
            self.assertIn('href="iren.html"', (ROOT / name).read_text())
        self.assertIn('iren.json', (ROOT / 'iren.html').read_text())

    def test_updates(self):
        self.assertTrue('id="developments"' in (ROOT / 'iren.html').read_text())
        from update_iren import validate_updates
        data = json.loads((ROOT / 'iren.json').read_text())['updates']
        self.assertEqual(validate_updates(data), data)
        for change in [dict(url='https://www.sec.gov.evil.org/foo'), dict(date='2099-01-01'), dict(fact='')]:
            with self.assertRaises(ValueError):
                validate_updates([dict(data[0], **change)])
        with self.assertRaises(ValueError):
            validate_updates(data + data)

    def test_prices(self):
        self.assertTrue((ROOT / 'iren.json').exists())
        data = json.loads((ROOT / 'iren.json').read_text())
        self.assertEqual(data['symbol'], 'IREN')
        self.assertGreater(data['close'], 0)
        for n in [30, 90, 252]:
            past = data['prior'][str(n)]
            self.assertLess(past['date'], data['date'])
            self.assertAlmostEqual(past['change'], (data['close']/past['close'] - 1)*100, delta=.06)
