import importlib.util
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location('fg', Path(__file__).resolve().parents[1] / 'fetch-fear-greed.py')
fg = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fg)


class TestCMC(unittest.TestCase):
    def test_summary(self):
        now = 1797200590
        values = {k: dict(score=i, timestamp=str(now - i * 86400), name='Extreme fear')
                  for i, k in enumerate(('now', 'yesterday', 'lastWeek', 'lastMonth', 'yearlyLow', 'yearlyHigh'))}
        payload = {'status': {'error_code': '0'}, 'data': {'historicalValues': values}}
        self.assertTrue(hasattr(fg, 'summary'), 'missing CMC summary')
        data = fg.summary(payload, now)
        self.assertEqual(data['now']['score'], 0)
        self.assertEqual(data['yearlyHigh']['timestamp'], now - 5 * 86400)
        self.assertEqual(set(data), set(values))
        for bad in (dict(score=101), dict(timestamp=str(now+3600)), dict(name='unknown')):
            with self.assertRaises(ValueError):
                fg.summary({'status': payload['status'], 'data': {'historicalValues':
                            dict(values, now={**values['now'], **bad})}}, now)
        del values['lastWeek']
        with self.assertRaises(ValueError):
            fg.summary(payload, now)
