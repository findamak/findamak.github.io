"""Daily IREN price returns. The investment note is separately dated."""
import json
import math
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import yfinance as yf


def snapshot():
    prices = yf.Ticker('IREN').history(period='2y', auto_adjust=False, timeout=20)['Close'].dropna()
    now = datetime.now(ZoneInfo('America/New_York'))
    if not prices.empty and prices.index[-1].date() == now.date() and now.hour < 16:
        prices = prices.iloc[:-1]
    if len(prices) < 253 or not prices.index.is_monotonic_increasing or not prices.index.is_unique:
        raise ValueError('Invalid trading history')
    if not now.date() - timedelta(days=7) <= prices.index[-1].date() <= now.date():
        raise ValueError('Check the latest IREN price date')

    def quote(days):
        value = round(float(prices.iloc[-1-days]), 2)
        if not math.isfinite(value) or value <= 0:
            raise ValueError('Invalid close')
        return dict(date=prices.index[-1-days].date().isoformat(), close=value)

    current = quote(0)
    prior = {}
    for days in (30, 90, 252):
        past = quote(days)
        past['change'] = round((current['close'] / past['close'] - 1) * 100, 1)
        prior[str(days)] = past
    return dict(symbol='IREN', **current, prior=prior)


if __name__ == '__main__':
    output = Path(__file__).with_name('iren.json')
    data = snapshot()
    if output.exists() and json.loads(output.read_text())['date'] > data['date']:
        raise ValueError('Refusing older snapshot')
    tmp = output.with_suffix('.json.tmp')
    tmp.write_text(json.dumps(data, indent=2, allow_nan=False) + '\n')
    tmp.replace(output)
