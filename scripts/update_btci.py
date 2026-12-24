#!/usr/bin/env python3
"""Generate BTCI/BITO ETF vs BTC/USD performance data for btci.html.

Uses issuer distributions, Yahoo Finance prices and fallback events, and
BTC/USD daily closes from Bitstamp, aligns on common dates, normalizes all
instruments to their first shared trading date, and writes a static JSON payload
for GitHub Pages.
"""

from __future__ import annotations

import json
import re
import html
import sys
import subprocess
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import pandas as pd
from bs4 import BeautifulSoup

ETF_CONFIGS = {
    "btci": {
        "symbol": "BTCI",
        "name": "NEOS Bitcoin High Income ETF",
        "source": "Yahoo Finance",
    },
    "bito": {
        "symbol": "BITO",
        "name": "ProShares Bitcoin Strategy ETF",
        "source": "Yahoo Finance",
    },
}
BTCUSD_SYMBOL = "BTC/USD"
BTCUSD_SOURCE = "Bitstamp"
OUTPUT_PATH = Path(__file__).resolve().parents[1] / "data" / "btci.json"
YAHOO_CHART_URL = "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
BITSTAMP_OHLC_URL = "https://www.bitstamp.net/api/v2/ohlc/btcusd/"
DAY_SECONDS = 86_400
API_LIMIT = 1000
START_DATE = date(2024, 1, 1)
START_TS = int(datetime(START_DATE.year, START_DATE.month, START_DATE.day, tzinfo=timezone.utc).timestamp())


def _round(value: Any, digits: int = 2) -> float | None:
    """Round numeric values for compact JSON; return None for NaN/None."""
    if value is None or pd.isna(value):
        return None
    return round(float(value), digits)


def _get_json(url: str) -> dict[str, Any]:
    request = Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urlopen(request, timeout=30) as response:
        return json.load(response)


def repair_bito_split(result: dict[str, Any]) -> None:
    """Bridge Yahoo's delayed 2026-11-19 1:2 reverse-split adjustment.

    Confirmed by https://www.proshares.com/press-releases/proshares-announces-share-splits
    Inspect each price series independently; never double-adjust repaired history.
    Ambiguous boundary moves fail closed rather than publishing a fabricated gain.
    """
    boundary = date(2026, 11, 19)
    dates = [datetime.fromtimestamp(int(t), timezone.utc).date() for t in result['timestamp']]
    if boundary not in dates or date(2026, 11, 18) not in dates:
        return
    before = dates.index(date(2026, 11, 18))
    after = dates.index(boundary)
    indicators = result['indicators']
    series = [('close', indicators['quote'][0].get('close', []))]
    if indicators.get('adjclose'):
        series.append(('adjclose', indicators['adjclose'][0].get('adjclose', [])))
    for name, values in series:
        if len(values) <= after or not values[before] or not values[after]:
            raise RuntimeError('Missing BITO split-boundary prices')
        ratio = values[after] / values[before]
        if 0.8 <= ratio <= 1.2:
            continue  # Vendor already adjusted this series.
        if not 1.6 <= ratio <= 2.4:
            raise RuntimeError(f'Ambiguous BITO split adjustment: {name} ratio {ratio}')
        for i, day in enumerate(dates):
            if day < boundary and values[i] is not None:
                values[i] *= 2
        if name == 'close':
            # Match dividend and raw-close share bases for distribution yields.
            for event in result.get('events', {}).get('dividends', {}).values():
                if datetime.fromtimestamp(int(event['date']), timezone.utc).date() < boundary:
                    event['amount'] *= 2


def download_yahoo_history(symbol: str, prefix: str) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Download all available daily closes and dividend events for a Yahoo Finance symbol."""
    end_ts = int(datetime.now(timezone.utc).timestamp())
    params = urlencode(
        {
            "period1": START_TS,
            "period2": end_ts,
            "interval": "1d",
            "events": "history,div",
            "includeAdjustedClose": "true",
        }
    )
    payload = _get_json(f"{YAHOO_CHART_URL.format(symbol=symbol)}?{params}")
    chart = payload.get("chart", {})
    if chart.get("error"):
        raise RuntimeError(f"Yahoo Finance error for {symbol}: {chart['error']}")
    results = chart.get("result") or []
    if not results:
        raise RuntimeError(f"No Yahoo Finance chart data returned for {symbol}")

    result = results[0]
    if symbol == 'BITO':
        repair_bito_split(result)
    timestamps = result.get("timestamp") or []
    quote = (result.get("indicators", {}).get("quote") or [{}])[0]
    adjclose = (result.get("indicators", {}).get("adjclose") or [{}])[0].get("adjclose") or []
    close = quote.get("close") or []
    values = adjclose if len(adjclose) == len(timestamps) else close

    rows: list[dict[str, Any]] = []
    for i, ts in enumerate(timestamps):
        value = values[i] if i < len(values) else None
        raw_close = close[i] if i < len(close) else None
        if value is None:
            continue
        row = {
            "date": datetime.fromtimestamp(int(ts), tz=timezone.utc).date(),
            f"{prefix}_close": float(value),
        }
        if raw_close is not None:
            row[f"{prefix}_raw_close"] = float(raw_close)
        rows.append(row)

    if not rows:
        raise RuntimeError(f"No usable close prices returned for {symbol}")

    df = pd.DataFrame(rows).dropna(subset=[f"{prefix}_close"]).drop_duplicates(subset=["date"]).sort_values("date")
    meta = dict(result.get("meta", {}))
    meta["events"] = result.get("events", {})
    # Retain sessions even when missing prices exclude them from the dataframe.
    meta["trading_dates"] = [datetime.fromtimestamp(int(ts), tz=timezone.utc).date() for ts in timestamps]
    return df, meta


def _fetch_bitstamp_page(start_ts: int) -> list[dict[str, str]]:
    params = urlencode({"step": DAY_SECONDS, "limit": API_LIMIT, "start": start_ts})
    payload = _get_json(f"{BITSTAMP_OHLC_URL}?{params}")
    return payload.get("data", {}).get("ohlc", [])


def download_btcusd_history() -> pd.DataFrame:
    """Download daily BTC/USD closes from Bitstamp from START_DATE onward."""
    end_ts = int(datetime.now(timezone.utc).timestamp())
    start_ts = START_TS
    rows: list[dict[str, str]] = []
    seen_timestamps: set[int] = set()

    while start_ts <= end_ts:
        page = _fetch_bitstamp_page(start_ts)
        if not page:
            start_ts += API_LIMIT * DAY_SECONDS
            continue

        for row in page:
            ts = int(row["timestamp"])
            if ts not in seen_timestamps:
                rows.append(row)
                seen_timestamps.add(ts)

        last_ts = int(page[-1]["timestamp"])
        next_start = last_ts + DAY_SECONDS
        if next_start <= start_ts:
            break
        start_ts = next_start
        if len(page) < API_LIMIT:
            break

    if not rows:
        raise RuntimeError("No Bitstamp BTC/USD OHLC data returned")

    df = pd.DataFrame(rows)
    df["timestamp"] = pd.to_numeric(df["timestamp"], errors="raise")
    df["btcusd_close"] = pd.to_numeric(df["close"], errors="raise")
    df["date"] = pd.to_datetime(df["timestamp"], unit="s", utc=True).dt.date
    return df[["date", "btcusd_close"]].dropna().drop_duplicates(subset=["date"]).sort_values("date")


def compute_distribution_rows(
    etf_df: pd.DataFrame,
    yahoo_meta: dict[str, Any],
    prefix: str,
    symbol: str,
    limit: int = 24,
) -> list[dict[str, Any]]:
    """Use supplied ex-dividend dates and prior-session market closes.

    Raw closes and distributions share the same split-adjusted basis; adjusted
    total-return closes must never be substituted for missing market prices.
    """
    dividends = (yahoo_meta.get("events") or {}).get("dividends") or {}
    if not dividends:
        return []

    close_lookup = {}
    for _, row in etf_df.iterrows():
        close = row.get(f"{prefix}_raw_close")
        if close is not None and not pd.isna(close):
            close_lookup[row["date"]] = float(close)

    # Synthetic/legacy frames lack session metadata; downloaded data must not
    # silently replace a missing prior-session price with an older close.
    trading_dates = sorted(set(yahoo_meta.get("trading_dates", etf_df["date"])))
    latest_date = max(trading_dates) if trading_dates else None
    rows = []
    for event in dividends.values():
        amount = event.get("amount")
        ts = event.get("date")
        if amount is None or ts is None:
            continue
        distribution_date = datetime.fromtimestamp(int(ts), tz=timezone.utc).date()
        if latest_date and distribution_date > latest_date:
            continue
        prior_dates = [day for day in trading_dates if day < distribution_date]
        if not prior_dates:
            continue
        price_date = prior_dates[-1]
        close = close_lookup.get(price_date)
        price_source = 'Yahoo Finance'
        if close is None and prefix == 'bito':
            close = yahoo_meta.get('issuer_prices', {}).get(price_date.isoformat())
            price_source = 'ProShares'
        if close is None or close <= 0:
            continue
        annualized_distribution_pct = (float(amount) * 12.0 / close) * 100.0
        rows.append(
            {
                "etf": symbol,
                "date": distribution_date.isoformat(),
                "price_date": price_date.isoformat(),
                "monthly_distribution_pct": _round(float(amount) / close * 100.0, 2),
                "distribution": _round(amount, 6),
                "price_source": price_source,
                "close": _round(close, 4),
                "annualized_distribution_pct": _round(annualized_distribution_pct, 2),
            }
        )

    return sorted(rows, key=lambda row: row["date"], reverse=True)[:limit]


def _display_name(prefix: str, meta: dict[str, Any]) -> str:
    config = ETF_CONFIGS[prefix]
    return meta.get("longName") or meta.get("shortName") or config["name"]


def compute_payload(
    etf_data: dict[str, tuple[pd.DataFrame, dict[str, Any]]],
    btcusd_df: pd.DataFrame,
) -> dict[str, Any]:
    """Align ETF and BTC/USD histories and compute normalized performance."""
    btci_df, btci_meta = etf_data["btci"]
    bito_df, bito_meta = etf_data["bito"]
    merged = btci_df.merge(bito_df, on="date", how="inner").merge(btcusd_df, on="date", how="inner").sort_values("date")
    if merged.empty:
        raise RuntimeError("No overlapping BTCI, BITO, and BTC/USD dates after alignment")

    first = merged.iloc[0]
    bases = {
        "btci": float(first["btci_close"]),
        "bito": float(first["bito_close"]),
        "btcusd": float(first["btcusd_close"]),
    }
    if any(base <= 0 for base in bases.values()):
        raise RuntimeError("Invalid base close price for performance calculation")

    for key in ("btci", "bito", "btcusd"):
        merged[f"{key}_return_pct"] = (merged[f"{key}_close"] / bases[key] - 1.0) * 100.0
    merged["btci_relative_return_pct"] = merged["btci_return_pct"] - merged["btcusd_return_pct"]
    merged["bito_relative_return_pct"] = merged["bito_return_pct"] - merged["btcusd_return_pct"]
    merged["btci_vs_bito_return_pct"] = merged["btci_return_pct"] - merged["bito_return_pct"]
    last = merged.iloc[-1]

    latest_returns = {
        "BTCI": float(last["btci_return_pct"]),
        "BITO": float(last["bito_return_pct"]),
        BTCUSD_SYMBOL: float(last["btcusd_return_pct"]),
    }
    leader = max(latest_returns, key=lambda key: latest_returns[key])
    runner_up = sorted(latest_returns.values(), reverse=True)[1]
    leader_margin = latest_returns[leader] - runner_up

    series = [
        {
            "date": row["date"].isoformat(),
            "btci_close": _round(row["btci_close"], 4),
            "bito_close": _round(row["bito_close"], 4),
            "btcusd_close": _round(row["btcusd_close"], 2),
            "btci_return_pct": _round(row["btci_return_pct"], 2),
            "bito_return_pct": _round(row["bito_return_pct"], 2),
            "btcusd_return_pct": _round(row["btcusd_return_pct"], 2),
            "relative_return_pct": _round(row["btci_relative_return_pct"], 2),
            "btci_relative_return_pct": _round(row["btci_relative_return_pct"], 2),
            "bito_relative_return_pct": _round(row["bito_relative_return_pct"], 2),
            "btci_vs_bito_return_pct": _round(row["btci_vs_bito_return_pct"], 2),
        }
        for _, row in merged.iterrows()
    ]

    distributions = sorted(
        compute_distribution_rows(btci_df, btci_meta, "btci", "BTCI")
        + compute_distribution_rows(bito_df, bito_meta, "bito", "BITO"),
        key=lambda row: (row["date"], row["etf"]),
        reverse=True,
    )

    return {
        "symbol": "BTCI",
        "symbols": ["BTCI", "BITO"],
        "name": _display_name("btci", btci_meta),
        "names": {
            "btci": _display_name("btci", btci_meta),
            "bito": _display_name("bito", bito_meta),
        },
        "currency": btci_meta.get("currency") or bito_meta.get("currency") or "USD",
        "exchange": btci_meta.get("exchangeName") or btci_meta.get("fullExchangeName") or "Yahoo Finance",
        "source": {"btci": "Yahoo Finance", "bito": "Yahoo Finance", "btcusd": BTCUSD_SOURCE},
        "comparison_symbol": BTCUSD_SYMBOL,
        "updated_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "base_date": first["date"].isoformat(),
        "latest": {
            "date": last["date"].isoformat(),
            "btci_close": _round(last["btci_close"], 4),
            "bito_close": _round(last["bito_close"], 4),
            "btcusd_close": _round(last["btcusd_close"], 2),
            "btci_return_pct": _round(last["btci_return_pct"], 2),
            "bito_return_pct": _round(last["bito_return_pct"], 2),
            "btcusd_return_pct": _round(last["btcusd_return_pct"], 2),
            "relative_return_pct": _round(last["btci_relative_return_pct"], 2),
            "btci_relative_return_pct": _round(last["btci_relative_return_pct"], 2),
            "bito_relative_return_pct": _round(last["bito_relative_return_pct"], 2),
            "btci_vs_bito_return_pct": _round(last["btci_vs_bito_return_pct"], 2),
            "leader": leader,
            "leader_margin_pct": _round(leader_margin, 2),
        },
        "distributions": distributions,
        "series": series,
    }


AUM_SOURCES = {
    'btci': 'https://neosfunds.com/btci/',
    'bito': 'https://www.proshares.com/our-etfs/strategic/bito',
}


def parse_net_assets(page: str) -> int:
    """Read issuer-reported net assets (USD), never market cap or flows."""
    text = html.unescape(re.sub(r'<[^>]+>', ' ', page))
    match = re.search(r'Net\s+Assets\s+\$\s*([\d,]+(?:\.\d+)?)', text, re.I)
    if not match:
        raise ValueError('Issuer Net Assets field missing')
    value = int(float(match.group(1).replace(',', '')))
    if value <= 0:
        raise ValueError('Invalid issuer net assets')
    return value


def parse_shares(page: str) -> int:
    text = html.unescape(re.sub(r'<[^>]+>', ' ', page))
    match = re.search(r'Shares\s+Outstanding\s+([1-9]\d{0,2}(?:,\d{3})+|[1-9]\d*)(?=\s|$)', text, re.I)
    if not match:
        raise ValueError('Missing or invalid Shares Outstanding')
    return int(match.group(1).replace(',', ''))


def fund_date(page):
    text = html.unescape(re.sub(r'<[^>]+>', ' ', page))
    match = re.search(r'Fund\s+Details\s+As\s+of:\s*(\d{2}/\d{2}/\d{4})', text, re.I)
    if match:
        try:
            return datetime.strptime(match[1], '%m/%d/%Y').date().isoformat()
        except ValueError:
            pass
    return None


def merge_shares(history, record):
    by_date = {item['date']: item for item in history}
    stamp, count = record.get('as_of'), record.get('shares_outstanding')
    if (stamp and '2024-10-16' <= stamp <= datetime.now(timezone.utc).date().isoformat()
            and type(count) is int and count > 0):
        by_date[stamp] = dict(date=stamp, shares=count, source='NEOS')
    return [by_date[key] for key in sorted(by_date)]


def neos_events(page):
    events = {}
    for table in BeautifulSoup(page, 'html.parser').select('table'):
        headers = [c.get_text(strip=True) for c in table.select('tr')[0].select('th,td')] if table.select('tr') else []
        if 'Ex-Div Date' not in headers or 'Amount ($)' not in headers:
            continue
        for tr in table.select('tr')[1:]:
            cells = [c.get_text(strip=True) for c in tr.select('td')]
            if len(cells) != len(headers):
                continue
            amount = cells[headers.index('Amount ($)')].lstrip('$')
            if re.fullmatch(r'\d*\.\d+|\d+', amount) and float(amount) > 0:
                day = datetime.strptime(cells[headers.index('Ex-Div Date')], '%m/%d/%Y')
                events[day.date().isoformat()] = float(amount)
    if not events:
        raise ValueError('Missing NEOS distribution calendar')
    return events


def proshares_events(records):
    # ProShares already restates historical per-share amounts for the reverse split.
    return {date.fromisoformat(r['ExDate'][:10]).isoformat(): float(r['Dividend'])
            for r in records if r['Symbol'] == 'BITO' and float(r.get('Dividend') or 0) > 0}


def merged_rows(df, meta, prefix, events, previous, prices):
    issuer = 'NEOS' if prefix == 'btci' else 'ProShares'
    symbol = prefix.upper()
    saved = {r['date']: r for r in previous if r['etf'] == symbol}
    payouts = {}
    for event in ((meta.get('events') or {}).get('dividends') or {}).values():
        if event.get('date') and float(event.get('amount') or 0) > 0:
            day = datetime.fromtimestamp(int(event['date']), timezone.utc).date().isoformat()
            payouts[day] = (event['amount'], 'Yahoo Finance')
    prices = dict(prices)
    for day, row in saved.items():
        if row.get('source') == issuer:
            payouts[day] = (row['distribution'], issuer)
        if row.get('price_source') == 'ProShares':
            prices.setdefault(row['price_date'], row['close'])
    payouts.update({day: (amount, issuer) for day, amount in events.items()})
    dividends = {day: {'date': datetime.fromisoformat(day).replace(tzinfo=timezone.utc).timestamp(),
                       'amount': pair[0]} for day, pair in payouts.items()}
    enriched = dict(meta, events={'dividends': dividends}, issuer_prices=prices)
    for row in compute_distribution_rows(df, enriched, prefix, symbol, len(dividends)):
        row['source'] = payouts[row['date']][1]
        saved[row['date']] = row
    return [saved[day] for day in sorted(saved, reverse=True) if day >= '2024-10-17']


def distribution_history(etf_data, pages, previous):
    events = {'btci': {}, 'bito': {}}
    prices = {}
    try:
        events['btci'] = neos_events(pages.get('btci', ''))
    except ValueError as exc:
        print(f'NEOS fallback: {exc}', file=sys.stderr)
    page = BeautifulSoup(pages.get('bito', ''), 'html.parser')
    stamp, price = page.select_one('#price-asOfDate'), page.select_one('#price-marketPrice')
    if stamp and price:
        try:
            day = datetime.strptime(stamp.get_text(strip=True), 'as of %m/%d/%Y').date()
            prices[day.isoformat()] = float(price.get_text(strip=True).lstrip('$'))
        except ValueError:
            print('Invalid ProShares market price', file=sys.stderr)
    for year in range(2024, datetime.now(timezone.utc).year + 1):
        url = f'https://www.proshares.com/api/distributionsummary/?fund=BITO&year={year}'
        try:
            response = subprocess.check_output(['curl', '-fsSL', '--max-time', '20', url], timeout=25)
            events['bito'].update(proshares_events(json.loads(response)))
        except (ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
            print(f'ProShares {year} fallback: {exc}', file=sys.stderr)
    rows = []
    for prefix in events:
        rows.extend(merged_rows(*etf_data[prefix], prefix, events[prefix], previous,
                                prices if prefix == 'bito' else {}))
    return sorted(rows, key=lambda row: (row['date'], row['etf']), reverse=True)


def download_aum(pages=None) -> dict[str, Any]:
    """Failures remain unavailable without preventing price-data updates."""
    result = {}
    for prefix, url in AUM_SOURCES.items():
        try:
            # Issuer WAF rejects urllib's TLS client; curl is also used by site jobs.
            page = subprocess.run(
                ['curl', '-fsSL', '--max-time', '30', url],
                check=True, capture_output=True, text=True, timeout=35,
            ).stdout
            if pages is not None:
                pages[prefix] = page
            result[prefix] = {'usd': None, 'source': url,
                              'retrieved_at': datetime.now(timezone.utc).isoformat()}
            fields = {'usd': parse_net_assets}
            if prefix == 'btci':
                fields['shares_outstanding'] = parse_shares
                result[prefix]['as_of'] = fund_date(page)
            for field, parser in fields.items():
                try:
                    result[prefix][field] = parser(page)
                except ValueError as exc:
                    print(f'Warning: {prefix} {field} unavailable: {exc}', file=sys.stderr)
        except Exception as exc:
            print(f'Warning: {prefix} AUM unavailable: {exc}', file=sys.stderr)
            result[prefix] = {'usd': None, 'source': url, 'retrieved_at': None}
    return result


def main() -> None:
    etf_data = {
        prefix: download_yahoo_history(config["symbol"], prefix)
        for prefix, config in ETF_CONFIGS.items()
    }
    btcusd_df = download_btcusd_history()
    payload = compute_payload(etf_data, btcusd_df)
    pages = {}
    payload['aum'] = download_aum(pages)
    # The committed snapshot is the archive. Never silently reset it on a read failure.
    previous = json.loads(OUTPUT_PATH.read_text()) if OUTPUT_PATH.exists() else {}
    payload['distributions'] = distribution_history(etf_data, pages, previous.get('distributions', []))
    history = merge_shares(previous.get('shares_history', []), payload['aum']['btci'])
    prices = {row['date'].isoformat(): row.get('btci_raw_close')
              for _, row in etf_data['btci'][0].iterrows()}
    for item in history:
        price = prices.get(item['date'])
        if pd.notna(price) and price > 0:
            item['price'] = round(float(price), 4)
    payload['shares_history'] = history

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = OUTPUT_PATH.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(payload, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    tmp.replace(OUTPUT_PATH)

    print(
        f"Wrote {OUTPUT_PATH} with {len(payload['series'])} aligned daily bars "
        f"from {payload['series'][0]['date']} to {payload['series'][-1]['date']}."
    )


if __name__ == "__main__":
    main()