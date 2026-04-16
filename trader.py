"""Trade execution engine — applies position sizing and sends orders."""

from config import MAX_BET_SIZE_USDC, MIN_EDGE_THRESHOLD, DRY_RUN
from polymarket_client import place_market_order, get_wallet_balance


def kelly_size(edge: float, probability: float, max_size: float) -> float:
    """Fractional Kelly criterion bet size (quarter-Kelly for safety)."""
    if probability <= 0 or probability >= 1 or edge <= 0:
        return 0.0
    q = 1 - probability
    b = (1 / probability) - 1
    kelly = (b * probability - q) / b
    quarter_kelly = kelly * 0.25
    return min(max_size, max(0, round(quarter_kelly * max_size, 2)))


def execute_recommended_bets(
    analyses: list[dict],
    dry_run: bool = None,
    max_bet: float = None,
    min_edge: float = None,
) -> list[dict]:
    """
    Given a list of analyzed markets, execute bets on those that pass thresholds.
    Returns a list of execution results.
    """
    if dry_run is None:
        dry_run = DRY_RUN
    if max_bet is None:
        max_bet = MAX_BET_SIZE_USDC
    if min_edge is None:
        min_edge = MIN_EDGE_THRESHOLD

    balance = get_wallet_balance()

    results = []
    for analysis in analyses:
        if not analysis.get("bet"):
            continue

        edge = analysis.get("edge", 0)
        if edge < min_edge:
            continue

        our_prob = analysis.get("our_probability", 0.5)
        size_multiplier = analysis.get("suggested_size_multiplier", 1.0)
        size = kelly_size(edge, our_prob, max_bet) * size_multiplier

        if size < 1.0:
            results.append({
                "question": analysis.get("question", ""),
                "outcome": analysis.get("recommended_outcome"),
                "status": "skipped",
                "reason": f"Size too small: ${size:.2f}",
            })
            continue

        if balance is not None and not dry_run and size > balance:
            results.append({
                "question": analysis.get("question", ""),
                "outcome": analysis.get("recommended_outcome"),
                "status": "skipped",
                "reason": f"Insufficient balance: ${balance:.2f} < ${size:.2f}",
            })
            continue

        token_id = _find_token_id(analysis)
        if not token_id:
            results.append({
                "question": analysis.get("question", ""),
                "outcome": analysis.get("recommended_outcome"),
                "status": "error",
                "reason": "No token_id found for recommended outcome",
            })
            continue

        order_result = place_market_order(
            token_id=token_id,
            side="BUY",
            size_usdc=size,
            dry_run=dry_run,
        )
        results.append({
            "question": analysis.get("question", ""),
            "outcome": analysis.get("recommended_outcome"),
            "edge": edge,
            "our_probability": our_prob,
            "market_probability": analysis.get("market_probability"),
            "size_usdc": size,
            "token_id": token_id,
            **order_result,
        })

    return results


def _find_token_id(analysis: dict) -> str | None:
    """Find the CLOB token ID for the recommended outcome."""
    recommended = analysis.get("recommended_outcome")
    for outcome in analysis.get("enriched_outcomes", []):
        if outcome.get("name") == recommended:
            return outcome.get("token_id")
    return None
