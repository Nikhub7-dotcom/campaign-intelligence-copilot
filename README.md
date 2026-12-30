# Campaign Intelligence Copilot

[Live AI dashboard](https://campaign-intelligence-copilot.onrender.com/) · [Interactive portfolio](https://nikhub7-dotcom.github.io/campaign-intelligence-copilot/) · [Test pipeline](https://github.com/Nikhub7-dotcom/campaign-intelligence-copilot/actions) · [Mobile preview](docs/mobile.png)

## Analyze your own campaigns

Open **Analyze your own campaign CSV** on the dashboard. Download the blank template, export a single currency's data and select the file. Required columns are Campaign (or Ad Group), Impressions, Clicks, Cost (or Spend), and Revenue. Use plain nonnegative numbers, up to 20,000 rows, 1,000 groups and 2 MB. Totals use ratios of sums. Undefined ratios show a dash. Processing happens entirely in the tab and Clear removes the table. Questions in the separate report area always refer to the Kaggle dataset.

The Render app serves FastAPI and the dashboard together. The free service can take a minute to wake up. It uses the same CSV snapshot with SQLite and a separate, private Render Key Value store for rate limits. Free Key Value is memory-only, so its own restarts can reset limits. The Docker Compose stack uses PostgreSQL for both reports and rate limiting.

The GitHub Pages demo lets you explore 51 saved reports generated from the original data. For free-text questions, start the FastAPI service below. Groq is optional.

![Monthly ROAS chart and analysis](docs/dashboard.png)

Ask one question at a time about an anonymized paid search campaign. Compare months, select a month to inspect its ad groups, sort the bars, and expand the SQL and strategy evidence.

## Run locally

Install Docker Desktop, start it, then run from this directory

```sh
docker compose up -d --build
```

Open [the dashboard](http://127.0.0.1:8765), [API docs](http://127.0.0.1:8765/docs) or [health check](http://127.0.0.1:8765/health). Stop with `docker compose down`. PostgreSQL persists in a named volume.

Try these questions

- Which month had the highest ROAS and what should I test next?
- Compare CTR by ad group in November
- Show monthly CPC
- Define CPM

## Data and reproducibility

[Shopping Mall Paid Search Campaign Dataset](https://www.kaggle.com/datasets/marceaxl82/shopping-mall-paid-search-campaign-dataset) by Marcello D, version 1, CC0. The publisher describes this as an anonymized real US shopping mall campaign. The original advertiser and source account cannot be independently verified. The bundled CSV is unmodified. Startup checks its SHA-256 and compares every imported row with the file.

The file covers July through November 2021 despite its filename. It contains 190 monthly records for 40 distinct ad groups. Coverage varies from 37 to 39 groups per month. Missing observations are left missing. A change in mix can affect monthly averages.

| Field | Sum |
|---|---:|
| Impressions | 2,674,699 |
| Clicks | 924,503 |
| Cost | 635,372 |
| Revenue | 561,960 |

CTR = 100 × clicks / impressions. CPC = cost / clicks. CPM = 1,000 × cost / impressions. ROAS = revenue / cost. Each input is summed before division. Undefined ratios are excluded. Monetary units follow the file. Revenue and Sale Amount are distinct, and the app uses Revenue. October led the five months at 1.01× ROAS. This observation establishes neither profitability nor a causal impact.

## Architecture

```mermaid
flowchart LR
    UI[Dashboard] --> API[FastAPI]
    API --> G{LangGraph intent}
    G -->|Analytics or hybrid| P[Validated plan]
    P --> Q[SQLAlchemy SELECT]
    Q --> DB[(PostgreSQL)]
    DB -->|Hybrid| R[BM25 retrieval]
    G -->|Strategy| R
    DB -->|Analytics| A[Analysis]
    R --> A
    A --> UI
    L[Optional LangChain + Groq] -.-> G
    L -.-> A
```

- LangChain ChatGroq optionally generates a typed plan. The default local parser recognizes a narrower set of phrases. The UI reports the route and mode. Check the displayed scope and SQL because unsupported requests may be misinterpreted.
- SQLAlchemy builds a bounded SELECT from allowed dimensions, metrics and months. PostgreSQL reports run in read-only transactions with a three-second statement timeout. Startup needs table creation and import privileges.
- BM25 ranks supplementary experiment and targeting notes alongside the requested metric's definition. Each of the eight [summaries](strategy.md) links to its Google Ads or Kaggle source. See [Google Ads experiments](https://support.google.com/google-ads/answer/7281575) and [target ROAS](https://support.google.com/google-ads/answer/6268637) for background. Suggested tests are hypotheses. Groq can generate a recommendation from the measured summary and retrieved text.
- No daily data, user-level tracking, cross-channel comparison or live ad account connection.

## Optional Groq

If .env is absent, copy .env.example to .env. Supply a Groq key and a long random APP_TOKEN, then rerun Docker Compose. Enter only APP_TOKEN in the dashboard and click Ask. Never expose the provider key to the browser. Questions and, for hybrid answers, a summary and strategy text go to Groq. Use only public campaign questions. The rules fallback runs if planning fails.

## Tests

Use Python 3.12 in a virtual environment. Run `python -m pip install -r requirements.txt` and `python -m pytest -q`. SQLite is the default outside Compose. To exercise PostgreSQL, set DATABASE_URL to a dedicated test database. Tests isolate the rules path and do not require a Groq key.

### Evaluation

The 12 cases in [test_accuracy.py](test_accuracy.py) check the complete set of SQL result labels and rounded values against an independent Python CSV aggregation. They cover six metrics, both grouping dimensions and five month filters. All 12 passed locally using the rules parser. These are authored regression cases, not an estimate of accuracy on unseen questions or an evaluation of Groq.

GitHub Actions tests PostgreSQL and builds a static snapshot with `python portfolio.py`. The Playwright checks in `check_ui.py` verify desktop and mobile output, month drill-down and strategy citations before Pages deployment. For local screenshot regeneration install Playwright, install Chromium with `python -m playwright install chromium` on Linux or use Chrome on Windows, then run the same scripts.

After saving your Groq key and APP_TOKEN in .env, run `docker compose up -d --build` followed by `docker compose exec web python verify_groq.py`. The check fails if planning silently falls back to rules.

Run `docker compose exec web python evaluate_groq.py` for the optional live evaluation. This uses provider quota. The script checks the same 12 cases and requires a Groq plan. It pauses between requests and retries a throttled case once. In an earlier burst test, 8 of 12 ran through Groq and four switched to local rules due to rate limits. The app exposes the selected mode and flags throttling. The test set is small and was used to refine the planner.

## Model usage

Standard reports and file analysis use no Groq calls. The live app offers an optional Ask Groq checkbox. A question uses one call to plan and may use one additional call for advice. Failed attempts count. The server reserves calls atomically in the configured quota store, enforcing 4 per IP per rolling minute (also 4 per browser session on Render) and 100 shared per rolling 24 hours. A blocked plan returns HTTP 429 with Retry-After. A blocked recommendation keeps the SQL result and retrieved notes. The browser offers standard reports when capacity is exhausted.

Keep APP_TOKEN for a private server. To permit shared AI on a public server set PUBLIC_DEMO=1 and leave APP_TOKEN unset. Configure GROQ_API_KEY only in the server secret store. Forwarded addresses are trusted only behind the configured hosting proxy. The ledger holds hashed addresses, short-lived random session identifiers and timestamps. The live app uses an HTTP-only one-hour cookie to keep a stable browser limit when addresses change. Use persistent PostgreSQL to retain the limit across redeployments. Replacing an ephemeral SQLite database resets the usage counters.

## Cloud deployment

For Render, choose a Docker web service with /health as the health check. Set PUBLIC_DEMO=1, GROQ_MODEL=openai/gpt-oss-20b, and secret GROQ_API_KEY. Set QUOTA_URL to a private Redis-compatible URL. The app binds to PORT. Deploy a reviewed commit manually after CI passes.

Alternatively, connect this repository to a Railway project with a PostgreSQL service. Set the web service DATABASE_URL to the PostgreSQL service's private connection URL. Build with the Dockerfile. Railway supplies PORT. Set the health path to /health and generate an HTTPS domain. Verify the endpoint reports postgresql and compare the opening chart with October's ROAS above.

For an open portfolio demo leave Groq disabled. For private Groq previews configure GROQ_API_KEY, GROQ_MODEL and APP_TOKEN as service secrets. Add rate limits and individual authentication before offering shared paid inference. Review hosting charges before provisioning resources.