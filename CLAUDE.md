# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

Trading212 Pie Manager — a Python automation tool that synchronizes Trading212 investment "pies" with Morningstar index compositions. It fetches index holdings from the Morningstar API, matches component names to Trading212 instruments, and updates pie allocations to match index weights precisely.

## Commands

```bash
# Run the application
python t212.py --list                                      # List configured pies
python t212.py --pie Semiconductors                        # Update a specific pie
python t212.py --pie all                                   # Update all configured pies

# Safe testing flags
python t212.py --pie Semiconductors --demo                 # Use demo API (test before production)
python t212.py --pie Semiconductors --no-telegram          # Disable Telegram notifications

# Decimal precision utility
python test_precision.py                                   # Test API decimal precision limits
```

No build step, test runner, or linter is configured. The `--demo` flag is the primary safe-testing mechanism — always use it before running against the live API.

## Architecture

Four files form the entire application:

- **`t212.py`** — Main application (~852 lines), contains all core logic
- **`test_precision.py`** — Standalone utility to determine Trading212's max decimal precision
- **`config.ini`** — All configuration (API keys, pie definitions, overrides)
- **`AGENTS.md`** — Comprehensive operational guide (cron setup, known issues, API endpoints)

### Core Classes in `t212.py`

**`Trading212API`** (line 24): Handles all HTTP interactions with Trading212.
- Authenticates via Base64-encoded Basic Auth
- Automatically retries on 429 rate-limit errors with a 15-second backoff
- Caches the instruments catalog in memory (and optionally to `instruments.json` with 24h expiry)
- Prefers EUR-denominated instruments over USD when both exist for the same company
- Falls back to `[TickerOverrides]` config for instruments that can't be matched by name

**`Pie`** (line 358): Builds and manages pie composition.
- Uses Python's `Decimal` type (8 decimal places internally) for all percentage arithmetic — this is intentional and critical; never substitute `float`
- Normalizes weights so they sum to exactly `1.0000` by adjusting the largest ticker if needed
- When an instrument is unavailable on Trading212, redistributes its weight proportionally to available instruments
- Outputs debug CSVs: `pie_tickers.csv`, `current_instruments.csv`, `current_instruments_diff.csv`

**`MorningstarScraper`** (line 569): Fetches index holdings.
- Downloads a CSV from Morningstar's API using the `index_id` from config
- Cleans constituent names by stripping legal suffixes (`Inc`, `Corp`, `Ltd`, etc.) and punctuation before matching against Trading212's instrument names

### Execution Flow

Config → Trading212API init → Morningstar CSV download → name cleaning → instrument matching → Pie construction → weight redistribution for unavailable instruments → normalization → API update → Telegram notification → CSV debug output.

### Configuration (`config.ini`)

```ini
[Settings]        # use_demo, telegram_enabled, decimal_precision
[Trading212]      # api_token_live, api_token_demo
[Telegram]        # bot_token, chat_id
[TickerOverrides] # manual name→ticker mappings (e.g. "Samsung Electronics" = "SMSNG")
[Pie_*]           # per-pie config: pie_id, index_id, portfolio_id, name
```

Each `[Pie_*]` section defines one managed pie. `get_pie_sections()` discovers them by prefix.

### Runtime Artifacts (all git-ignored)

`holdings.csv`, `cleaned_holdings.csv`, `pie_tickers.csv`, `current_instruments.csv`, `current_instruments_diff.csv`, `instruments.json`, `precision_test_results.json`

Delete `instruments.json` to force a fresh instrument catalog fetch.

## Key Conventions

- **Always use `Decimal`, never `float`** for any percentage or weight calculation. Floating-point errors cause the pie weights to not sum to exactly 1.0, which the API rejects.
- **Demo before live**: test every change with `--demo` first. The demo API is identical in behavior but uses paper money.
- **Instrument matching failures** surface as weights being redistributed — check `current_instruments_diff.csv` and add entries to `[TickerOverrides]` for persistent mismatches.
- **Telegram is optional**: the app imports `python-telegram-bot` inside a try/except and degrades gracefully if unavailable.
