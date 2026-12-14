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


def validate_updates(items):
    from datetime import date
    from urllib.parse import urlsplit
    if not isinstance(items, list) or not 1 <= len(items) <= 20:
        raise ValueError('Expected 1–20 public notes')
    seen = set()
    previous = datetime.now(ZoneInfo('Australia/Sydney')).date()
    for item in items:
        fields = {'date': 10, 'title': 120, 'fact': 550, 'impact': 450, 'url': 400}
        if not isinstance(item, dict) or item.keys() != fields.keys():
            raise ValueError('Invalid fields')
        for key, limit in fields.items():
            text = item[key]
            if not isinstance(text, str) or not text.strip() or len(text) > limit or not text.isprintable():
                raise ValueError('Invalid ' + key)
        when = date.fromisoformat(item['date'])
        url = urlsplit(item['url'])
        identity = (when, item['title'].casefold())
        if (when > previous or when.isoformat() != item['date'] or identity in seen
                or url.scheme != 'https' or url.netloc not in {'iren.com', 'iren.gcs-web.com', 'www.sec.gov'}
                or not url.path.startswith(('/Archives/edgar/data/1878848/', '/investors/', '/static-files/', '/node/'))
                or url.query or url.fragment):
            raise ValueError('Check dates, duplicates or source')
        seen.add(identity)
        previous = when
    return items


if __name__ == '__main__':
    output = Path(__file__).with_name('iren.json')
    data = snapshot()
    if output.exists() and json.loads(output.read_text())['date'] > data['date']:
        raise ValueError('Refusing older snapshot')
    inbox = Path.home() / '.hermes' / 'iren-research' / 'updates.json'
    if not inbox.exists():
        data['updates'] = validate_updates(json.loads(output.read_text())['updates'])
    else:
        data['updates'] = validate_updates(json.loads(inbox.read_text()))
    tmp = output.with_suffix('.json.tmp')
    tmp.write_text(json.dumps(data, indent=2, allow_nan=False) + '\n')
    tmp.replace(output)
