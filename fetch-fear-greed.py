#!/usr/bin/env python3
"""Publish only complete CoinMarketCap readings, with original UNIX timestamps."""
import json
import time
from pathlib import Path
from urllib.request import Request, urlopen

SOURCE = 'https://coinmarketcap.com/charts/fear-and-greed-index/'
API = 'https://api.coinmarketcap.com/data-api/v3/fear-greed/chart'
OUTPUT = Path(__file__).with_name('fear-greed.json')
KEYS = ('now', 'yesterday', 'lastWeek', 'lastMonth', 'yearlyHigh', 'yearlyLow')


def summary(payload, now):
    if str(payload['status']['error_code']) != '0':
        raise ValueError('CMC returned an error')
    values = payload['data']['historicalValues']
    result = {}
    for key in KEYS:
        item = values.get(key)
        if not item:
            raise ValueError(f'Missing {key}')
        score = item['score']
        name = item['name'].title()
        stamp = int(item['timestamp'])
        if (type(score) is not int or not 0 <= score <= 100
                or name not in ('Extreme Fear', 'Fear', 'Neutral', 'Greed', 'Extreme Greed')
                or not 0 < stamp <= now + 300):
            raise ValueError(f'Invalid {key}')
        result[key] = dict(score=score, name=name, timestamp=stamp)
    if now - result['now']['timestamp'] > 86400:
        raise ValueError('Stale CMC reading')
    return result


def main():
    now = int(time.time())
    req = Request(f'{API}?start={now - 365 * 86400}&end={now}',
                  headers={'Accept': 'application/json', 'Referer': SOURCE})
    with urlopen(req, timeout=20) as response:
        data = summary(json.load(response), now)
    tmp = OUTPUT.with_suffix('.json.tmp')
    tmp.write_text(json.dumps(dict(source=SOURCE, **data), indent=2) + '\n')
    tmp.replace(OUTPUT)


if __name__ == '__main__':
    main()
