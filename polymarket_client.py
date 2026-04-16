"""Polymarket API client for fetching market data and executing trades."""

import requests
import time
from typing import Optional
from config import GAMMA_API_URL, CLOB_API_URL, POLY_PRIVATE_KEY, POLY_API_KEY, POLY_API_SECRET, POLY_API_PASSPHRASE, POLYGON_CHAIN_ID


def fetch_active_markets(limit: int = 50, min_volume: float = 1000) -> list[dict]:
    """Fetch active markets sorted by volume from Gamma API."""
    params = {
        "active": "true",
        "closed": "false",
        "limit": limit,
        "order": "volume24hr",
        "ascending": "false",
    }
    resp = requests.get(f"{GAMMA_API_URL}/markets", params=params, timeout=15)
    resp.raise_for_status()
    markets = resp.json()

    filtered = []
    for m in markets:
        vol = float(m.get("volume24hr") or m.get("volume") or 0)
        if vol >= min_volume:
            filtered.append(m)
    return filtered


def fetch_market_orderbook(token_id: str) -> Optional[dict]:
    """Fetch order book for a market token from the CLOB API."""
    try:
        resp = requests.get(f"{CLOB_API_URL}/book", params={"token_id": token_id}, timeout=10)
        resp.raise_for_status()
        return resp.json()
    except Exception:
        return None


def fetch_market_prices(token_ids: list[str]) -> dict[str, float]:
    """Fetch current mid prices for a list of token IDs."""
    if not token_ids:
        return {}
    try:
        resp = requests.post(
            f"{CLOB_API_URL}/prices",
            json={"token_ids": token_ids},
            timeout=10,
        )
        resp.raise_for_status()
        return {item["token_id"]: float(item.get("price", 0)) for item in resp.json()}
    except Exception:
        return {}


def enrich_market(market: dict) -> dict:
    """Add CLOB price data to a Gamma market record."""
    outcomes = market.get("outcomes", [])
    clob_token_ids = market.get("clobTokenIds", [])

    if isinstance(outcomes, str):
        import json
        try:
            outcomes = json.loads(outcomes)
        except Exception:
            outcomes = []
    if isinstance(clob_token_ids, str):
        import json
        try:
            clob_token_ids = json.loads(clob_token_ids)
        except Exception:
            clob_token_ids = []

    prices = {}
    if clob_token_ids:
        prices = fetch_market_prices(clob_token_ids)

    enriched_outcomes = []
    for i, outcome in enumerate(outcomes):
        token_id = clob_token_ids[i] if i < len(clob_token_ids) else None
        price = prices.get(token_id, 0.5) if token_id else 0.5
        enriched_outcomes.append({
            "name": outcome,
            "token_id": token_id,
            "price": price,
        })

    return {**market, "enriched_outcomes": enriched_outcomes}


def build_clob_client():
    """Build and return an authenticated CLOB client, or None if credentials missing."""
    if not POLY_PRIVATE_KEY:
        return None
    try:
        from py_clob_client.client import ClobClient
        from py_clob_client.clob_types import ApiCreds

        creds = None
        if POLY_API_KEY and POLY_API_SECRET and POLY_API_PASSPHRASE:
            creds = ApiCreds(
                api_key=POLY_API_KEY,
                api_secret=POLY_API_SECRET,
                api_passphrase=POLY_API_PASSPHRASE,
            )

        client = ClobClient(
            host=CLOB_API_URL,
            chain_id=POLYGON_CHAIN_ID,
            key=POLY_PRIVATE_KEY,
            creds=creds,
            signature_type=1,
        )
        return client
    except Exception as e:
        print(f"Failed to build CLOB client: {e}")
        return None


def place_market_order(token_id: str, side: str, size_usdc: float, dry_run: bool = True) -> dict:
    """
    Place a market buy order on Polymarket.
    side: 'BUY' or 'SELL'
    Returns a result dict with status and details.
    """
    if dry_run:
        return {
            "status": "dry_run",
            "token_id": token_id,
            "side": side,
            "size_usdc": size_usdc,
            "message": "DRY RUN — no real order placed",
        }

    client = build_clob_client()
    if not client:
        return {"status": "error", "message": "No CLOB credentials configured"}

    try:
        from py_clob_client.clob_types import MarketOrderArgs, OrderType

        order_args = MarketOrderArgs(
            token_id=token_id,
            amount=size_usdc,
        )
        signed_order = client.create_market_order(order_args)
        resp = client.post_order(signed_order, OrderType.FOK)
        return {"status": "success", "order": resp}
    except Exception as e:
        return {"status": "error", "message": str(e)}


def get_wallet_balance() -> Optional[float]:
    """Return USDC balance of the configured wallet, or None on error."""
    client = build_clob_client()
    if not client:
        return None
    try:
        balance = client.get_balance()
        return float(balance)
    except Exception:
        return None
