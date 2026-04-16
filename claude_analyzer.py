"""Use Claude to analyze Polymarket markets and identify the best bets."""

import json
import anthropic
from config import ANTHROPIC_API_KEY

_client = None


def _get_client() -> anthropic.Anthropic:
    global _client
    if _client is None:
        _client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)
    return _client


SYSTEM_PROMPT = """You are an expert prediction market analyst specializing in Polymarket.
Your job is to analyze prediction markets and identify mispriced bets where the market
probability differs significantly from the true probability based on available information.

You have deep knowledge of:
- Current events, politics, finance, sports, and geopolitics
- Base rates and historical precedents
- How to identify market inefficiencies and biases
- Risk-adjusted expected value calculations

Be precise, data-driven, and honest about uncertainty. Never fabricate specific statistics."""


def analyze_markets_batch(markets: list[dict]) -> list[dict]:
    """
    Send a batch of markets to Claude for analysis.
    Returns each market enriched with Claude's probability estimates and recommendation.
    """
    if not markets:
        return []

    market_summaries = []
    for i, m in enumerate(markets):
        outcomes = m.get("enriched_outcomes", [])
        outcomes_str = ", ".join(
            f"{o['name']} @ {o['price']:.1%}" for o in outcomes
        )
        market_summaries.append(
            f"{i+1}. [{m.get('question', 'Unknown')}] | "
            f"Volume 24h: ${float(m.get('volume24hr') or 0):,.0f} | "
            f"Outcomes: {outcomes_str} | "
            f"End date: {m.get('endDate', 'unknown')}"
        )

    prompt = f"""Analyze these {len(markets)} Polymarket prediction markets and identify the best betting opportunities.

MARKETS:
{chr(10).join(market_summaries)}

For each market, respond with a JSON array. Each element must have:
- "index": (1-based integer matching the list above)
- "question": (the market question, shortened)
- "recommended_outcome": (exact outcome name to bet on, or null if no edge)
- "our_probability": (your estimated true probability, 0.0-1.0)
- "market_probability": (the current market price shown above, 0.0-1.0)
- "edge": (our_probability - market_probability, positive means we think market underprices it)
- "confidence": ("high", "medium", or "low")
- "reasoning": (1-2 sentences explaining the edge or why to skip)
- "bet": (true if edge > 0.05 and confidence is medium or high, else false)

Respond ONLY with the JSON array, no other text."""

    client = _get_client()
    message = client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=4096,
        system=SYSTEM_PROMPT,
        messages=[{"role": "user", "content": prompt}],
    )

    raw = message.content[0].text.strip()
    if raw.startswith("```"):
        raw = raw.split("```")[1]
        if raw.startswith("json"):
            raw = raw[4:]
    raw = raw.strip()

    analyses = json.loads(raw)

    result = []
    for analysis in analyses:
        idx = analysis.get("index", 0) - 1
        if 0 <= idx < len(markets):
            merged = {**markets[idx], **analysis}
            result.append(merged)

    return sorted(result, key=lambda x: abs(x.get("edge", 0)), reverse=True)


def analyze_single_market(market: dict) -> dict:
    """Analyze a single market in detail with extended reasoning."""
    outcomes = market.get("enriched_outcomes", [])
    outcomes_str = "\n".join(
        f"  - {o['name']}: market price {o['price']:.1%}" for o in outcomes
    )

    prompt = f"""Deeply analyze this Polymarket prediction market:

QUESTION: {market.get('question', 'Unknown')}
DESCRIPTION: {market.get('description', 'N/A')[:500]}
END DATE: {market.get('endDate', 'unknown')}
VOLUME (24h): ${float(market.get('volume24hr') or 0):,.0f}
LIQUIDITY: ${float(market.get('liquidity') or 0):,.0f}

CURRENT MARKET PRICES (implied probabilities):
{outcomes_str}

Provide a detailed JSON analysis with:
- "recommended_outcome": outcome name or null
- "our_probability": your true probability estimate (0.0-1.0)
- "market_probability": current market price for that outcome
- "edge": our_probability - market_probability
- "confidence": "high", "medium", or "low"
- "bet": true or false
- "suggested_size_multiplier": 0.25 to 1.0 (fraction of max bet size based on conviction)
- "key_factors": list of 3-5 key factors driving your estimate
- "risks": list of 2-3 main risks to your thesis
- "reasoning": 2-3 sentence summary

Respond ONLY with JSON."""

    client = _get_client()
    message = client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=2048,
        system=SYSTEM_PROMPT,
        messages=[{"role": "user", "content": prompt}],
    )

    raw = message.content[0].text.strip()
    if raw.startswith("```"):
        raw = raw.split("```")[1]
        if raw.startswith("json"):
            raw = raw[4:]
    raw = raw.strip()

    analysis = json.loads(raw)
    return {**market, **analysis}
