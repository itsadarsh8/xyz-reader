# Polymarket AI Trading Bot

Uses Claude to analyze Polymarket prediction markets, identify mispriced bets, and optionally execute trades automatically.

## Setup

```bash
pip install -r requirements.txt
cp .env.example .env
# Edit .env and fill in your keys
```

### Required keys
- `ANTHROPIC_API_KEY` — from console.anthropic.com
- `POLY_PRIVATE_KEY` — your Polygon wallet private key (for trading)
- `POLY_API_KEY/SECRET/PASSPHRASE` — from Polymarket CLOB API dashboard

## Usage

### Streamlit Dashboard (recommended)
```bash
streamlit run dashboard.py
# or
python main.py dashboard
```

### CLI

```bash
# Fetch top markets
python main.py fetch --limit 30

# Analyze markets with Claude (dry run safe)
python main.py analyze --limit 20 --output analysis.json

# Execute trades (dry run by default)
python main.py trade --input analysis.json --max-bet 10

# Execute REAL trades (careful!)
python main.py trade --live --max-bet 5 --min-edge 0.08
```

## How It Works

1. **Market Fetch** — pulls active markets from Polymarket Gamma API, sorted by 24h volume
2. **Price Enrichment** — fetches live CLOB prices (implied probabilities) for each outcome
3. **Claude Analysis** — sends batches to Claude Sonnet which estimates true probabilities using world knowledge, flags mispriced markets, and ranks opportunities by edge
4. **Position Sizing** — applies fractional Kelly criterion (quarter-Kelly) to size bets
5. **Trade Execution** — sends market orders via py-clob-client (or dry-runs them)

## Safety

- `DRY_RUN=true` in `.env` is the default — no real trades are placed
- The dashboard has a toggle; CLI requires `--live` flag
- Live trading prompts for confirmation in the CLI
- Quarter-Kelly sizing limits exposure even on high-conviction bets

## Disclaimer

Prediction markets involve real financial risk. This is an experimental research tool. Start with dry run mode and small position sizes.
