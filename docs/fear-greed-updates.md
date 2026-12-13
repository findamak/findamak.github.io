# CMC Crypto Fear & Greed Index

`fetch-fear-greed.py` reads CoinMarketCap’s chart endpoint and uses the
`historicalValues` summary from https://coinmarketcap.com/charts/fear-and-greed-index/.
Use the provider’s classifications, periods and annual extrema, not local calendar
calculations. Scores and timestamps come from the same snapshot. Extreme dates
are UTC, and the current reading uses the viewer’s local time.

A failed or incomplete fetch leaves the previous JSON untouched. Reject source
times over five minutes ahead or current readings older than 24 hours. The browser
also marks retained readings stale after 24 hours. No credentials are needed.

## Local automation

The installed local crontab runs hourly at minute **7**, away from five-minute
stock updates (machine timezone Australia/Sydney):

```cron
7 * * * * /bin/bash /home/amak/findamak.github.io/scripts/update_fear_greed_and_push.sh >> /home/amak/scripts/fear-greed-cron.log 2>&1
```

The wrapper sets PATH/HOME, locks overlapping Fear & Greed runs, verifies `main`,
synchronizes the remote, generates the JSON, commits **only `fear-greed.json`**,
and pushes with bounded retries. It uses the same checkout as stock automation
because that publisher does not pull remote-only commits. No force-push, reset
or stash is used; divergent history with uncommitted work fails safely. Git's
own index locking protects concurrent commits; an interrupted run can be retried.
There is no second scheduled GitHub Actions updater for this data.

Manual refresh (also publishes):

```sh
bash scripts/update_fear_greed_and_push.sh
```

Tests (no live publication; the Git integration test uses a temporary local remote):

```sh
/usr/bin/python3 -m unittest discover -s tests -p 'test_fear_greed*.py' -v
node tests/test_fear_greed_dashboard.cjs
bash -n scripts/update_fear_greed_and_push.sh
```

To verify production, check the timestamped cron log, the latest Pages deployment,
`https://findamak.github.io/fear-greed.json` and the CMC card on
`https://findamak.github.io/dashboard.html`. Confirm **source** dates, not just
pipeline timestamps. If a provider stops publishing, fix the provider/parser;
never stamp a cached observation with the current date.