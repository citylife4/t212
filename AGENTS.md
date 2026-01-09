# Trading212 Pie Manager - Agent Instructions

## Project Overview

This project automatically updates Trading212 investment pies based on Morningstar index compositions. It fetches index holdings from Morningstar's API, matches them to Trading212 instruments, and updates pie allocations to match the index weights.

**Primary Index**: Morningstar Global Semiconductors Select 25
- URL: https://indexes.morningstar.com/indexes/details/morningstar-global-semiconductors-select-25-FS0000IO3T
- Index ID: `F00001JSYD`
- Portfolio ID: `3270596`

## Project Structure

```
t212/
├── t212.py              # Main script with API clients and pie management
├── test_precision.py    # Test script to determine API decimal precision limits
├── config.ini           # Configuration file (tokens, pies, overrides)
├── AGENTS.md            # This file - agent instructions
├── instruments.json     # Cached Trading212 instruments (auto-refreshed every 24h)
├── holdings.csv         # Raw Morningstar holdings (auto-generated)
├── cleaned_holdings.csv # Cleaned holdings (auto-generated)
├── pie_tickers.csv      # Final pie allocations (auto-generated)
└── cron/                # Cron job logs and old config
    └── log              # Cron execution logs
```

## Configuration (config.ini)

```ini
[Settings]
use_demo = false              # true = use demo API, false = use live API
telegram_enabled = true       # true = send notifications, false = silent
decimal_precision = 4         # decimal places for instrument shares

[Trading212]
live_auth_token = <token>     # Get from live.trading212.com API settings
demo_auth_token = <token>     # Get from demo.trading212.com API settings

[Telegram]
bot_token = <bot_token>       # Telegram bot token for notifications
chat_id = <chat_id>           # Telegram chat/group ID

[TickerOverrides]
# Manual mappings for instruments not found by name matching
# Format: cleaned_name = ticker
credo technology group = CRDO_US_EQ

[Pie_Semiconductors]
pie_id = 4168091              # Trading212 pie ID
index_id = F00001JSYD         # Morningstar index ID
portfolio_id = 3270596        # Morningstar portfolio ID
name = Semiconductors         # Display name

# Add more pies:
# [Pie_Technology]
# pie_id = XXXXX
# index_id = YYYYY
# portfolio_id = ZZZZZ
# name = Technology
```

## CLI Usage

```bash
# List available pies
python t212.py --list

# Update a specific pie
python t212.py --pie Semiconductors

# Update all configured pies
python t212.py --pie all

# Test with demo API (no changes to live portfolio)
python t212.py --pie Semiconductors --demo

# Disable Telegram notifications
python t212.py --pie Semiconductors --no-telegram

# Combine options
python t212.py --pie Semiconductors --demo --no-telegram
```

## Testing Workflow

### 1. Test Decimal Precision (First Time Setup)

Run the precision test to determine Trading212's maximum decimal precision:

```bash
# Configure demo_auth_token in config.ini first
python test_precision.py
```

This will test various decimal precisions (2-6 decimal places) and output the maximum working precision. Update `decimal_precision` in config.ini accordingly.

### 2. Test with Demo API

Always test changes with the demo API before running against live:

```bash
python t212.py --pie Semiconductors --demo --no-telegram
```

### 3. Verify Output Files

After running, check these files:
- `pie_tickers.csv` - Final allocations (should sum to 1.0000)
- `cleaned_holdings.csv` - Cleaned instrument names
- `current_instruments_diff.csv` - Changes from current pie state

### 4. Production Run

```bash
python t212.py --pie Semiconductors
```

## Cron Job Setup

Run the script from the main project folder:

```cron
# Update Semiconductors pie daily at 6 AM
0 6 * * * cd /home/ubuntu/dev/t212 && python t212.py --pie Semiconductors >> cron/log 2>&1
```

## Known Issues & Solutions

### "Sum of instrument shares must be equal to 1" Error

**Cause**: Floating-point arithmetic caused the sum to be 0.9999... or 1.0001...

**Solution**: The script now uses Python's `Decimal` type for all percentage calculations with 8 decimal places internally, then rounds to API precision (default 4dp) with a final adjustment to ensure exact sum of 1.

### Instruments Not Found

**Cause**: Morningstar constituent names don't match Trading212 instrument names exactly, or the instrument is not available on Trading212.

**Solution**: Add manual mappings to `[TickerOverrides]` section in config.ini:
```ini
[TickerOverrides]
credo technology group = CRDO_US_EQ
```

**Known unavailable instruments** (as of Jan 2026):
- Advantest (Japanese stock) - not on Trading212
- MediaTek (Taiwanese stock) - not on Trading212

These weights (~3.2% combined) are automatically redistributed to available instruments.

**Note**: SK Hynix IS available as `HY9Hd_EQ` (EUR version).

To find the correct ticker:
1. Search Trading212's instruments.json for similar names
2. Check Trading212 web/app for the instrument
3. Use the format `SYMBOL_EXCHANGE_EQ`

### Rate Limiting (429 errors)

**Cause**: Too many API requests in short time.

**Solution**: The script automatically waits 15 seconds and retries on 429 errors.

## API Endpoints Used

### Trading212
- `GET /equity/pies` - List all pies
- `GET /equity/pies/{id}` - Get pie details
- `POST /equity/pies/{id}` - Update pie
- `GET /equity/metadata/instruments` - List all instruments

### Morningstar
- `GET /api/index-details/related-documents?indexId={id}&portfolioId={id}` - Get holdings CSV URL

## Adding a New Index/Pie

1. Find the Morningstar index page URL
2. Extract `indexId` and `portfolioId` from the API calls (use browser dev tools)
3. Create the pie in Trading212 and note the pie ID
4. Add a new section to config.ini:
   ```ini
   [Pie_NewIndex]
   pie_id = <trading212_pie_id>
   index_id = <morningstar_index_id>
   portfolio_id = <morningstar_portfolio_id>
   name = NewIndex
   ```
5. Test with demo mode first:
   ```bash
   python t212.py --pie NewIndex --demo
   ```

## Debugging

Enable verbose output by checking the generated CSV files:
- `pie_tickers.csv` shows final allocations with Decimal precision
- `current_instruments_diff.csv` shows what will change

Check cron logs:
```bash
tail -f /home/ubuntu/dev/t212/cron/log
```

## Instruments Cache

The `instruments.json` file is automatically refreshed every 24 hours. This ensures:
- New instruments are discovered (e.g., EUR versions of US stocks)
- Delisted instruments are removed
- The script uses the most current Trading212 catalog

To force a refresh, simply delete the file:
```bash
rm instruments.json
python t212.py --pie Semiconductors
```

The script prefers EUR-denominated instruments over USD when both are available.
