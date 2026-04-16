#!/usr/bin/env python3
"""CLI entry point — fetch markets, analyze with Claude, optionally trade."""

import argparse
import json
import sys
from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from rich import print as rprint

console = Console()


def cmd_fetch(args):
    from polymarket_client import fetch_active_markets, enrich_market
    console.print(f"[bold]Fetching top {args.limit} markets (min 24h vol ${args.min_volume:,.0f})...[/]")
    markets = fetch_active_markets(limit=args.limit, min_volume=args.min_volume)
    enriched = [enrich_market(m) for m in markets]
    console.print(f"[green]Loaded {len(enriched)} markets[/]")

    table = Table(title="Active Markets", show_lines=True)
    table.add_column("Question", max_width=60)
    table.add_column("Volume 24h", justify="right")
    table.add_column("Outcomes & Prices")

    for m in enriched[:20]:
        outcomes = ", ".join(f"{o['name']} {o['price']:.0%}" for o in m.get("enriched_outcomes", []))
        table.add_row(
            m.get("question", "")[:60],
            f"${float(m.get('volume24hr') or 0):,.0f}",
            outcomes,
        )
    console.print(table)

    if args.output:
        with open(args.output, "w") as f:
            json.dump(enriched, f, indent=2)
        console.print(f"[dim]Saved to {args.output}[/]")
    return enriched


def cmd_analyze(args):
    if args.input:
        with open(args.input) as f:
            markets = json.load(f)
        console.print(f"[bold]Loaded {len(markets)} markets from {args.input}[/]")
    else:
        markets = cmd_fetch(args)

    from claude_analyzer import analyze_markets_batch
    console.print(f"\n[bold]Analyzing {len(markets)} markets with Claude...[/]")
    analyses = analyze_markets_batch(markets)

    bets = [a for a in analyses if a.get("bet")]
    console.print(f"[green]Found {len(bets)} bet opportunities[/]\n")

    table = Table(title="Best Bets", show_lines=True)
    table.add_column("#", width=3)
    table.add_column("Question", max_width=55)
    table.add_column("Outcome", max_width=20)
    table.add_column("Mkt", justify="right", width=6)
    table.add_column("Ours", justify="right", width=6)
    table.add_column("Edge", justify="right", width=7)
    table.add_column("Conf", width=7)

    for i, a in enumerate(bets, 1):
        edge = a.get("edge", 0)
        color = "green" if edge > 0.1 else "yellow"
        table.add_row(
            str(i),
            a.get("question", "")[:55],
            a.get("recommended_outcome", "—")[:20],
            f"{a.get('market_probability', 0):.0%}",
            f"{a.get('our_probability', 0):.0%}",
            f"[{color}]{edge:+.1%}[/{color}]",
            a.get("confidence", "—").title(),
        )

    console.print(table)

    for a in bets:
        console.print(Panel(
            a.get("reasoning", ""),
            title=f"[bold]{a.get('question', '')[:60]}[/]",
            subtitle=f"Bet: {a.get('recommended_outcome')} | Edge: {a.get('edge', 0):+.1%}",
            expand=False,
        ))

    if args.output:
        with open(args.output, "w") as f:
            json.dump(analyses, f, indent=2)
        console.print(f"[dim]Analysis saved to {args.output}[/]")
    return analyses


def cmd_trade(args):
    if args.input:
        with open(args.input) as f:
            analyses = json.load(f)
    else:
        analyses = cmd_analyze(args)

    from trader import execute_recommended_bets
    from config import DRY_RUN, MAX_BET_SIZE_USDC, MIN_EDGE_THRESHOLD

    dry_run = not args.live
    max_bet = args.max_bet or MAX_BET_SIZE_USDC
    min_edge = args.min_edge or MIN_EDGE_THRESHOLD

    if not dry_run:
        console.print("[bold red]LIVE TRADING MODE — real money will be spent[/]")
        confirm = input("Type 'yes' to confirm: ")
        if confirm.strip().lower() != "yes":
            console.print("[yellow]Aborted.[/]")
            return

    console.print(f"\n[bold]Executing bets (dry_run={dry_run}, max=${max_bet}, min_edge={min_edge:.0%})...[/]")
    results = execute_recommended_bets(analyses, dry_run=dry_run, max_bet=max_bet, min_edge=min_edge)

    table = Table(title="Trade Results", show_lines=True)
    table.add_column("Question", max_width=50)
    table.add_column("Outcome", max_width=20)
    table.add_column("Size", justify="right")
    table.add_column("Status")

    for r in results:
        status_color = "green" if r["status"] in ("success", "dry_run") else "red"
        table.add_row(
            r.get("question", "")[:50],
            r.get("outcome", "—")[:20],
            f"${r.get('size_usdc', 0):.2f}",
            f"[{status_color}]{r['status'].upper()}[/{status_color}]",
        )
    console.print(table)


def main():
    parser = argparse.ArgumentParser(description="Polymarket AI Trading Bot")
    sub = parser.add_subparsers(dest="command")

    # fetch
    p_fetch = sub.add_parser("fetch", help="Fetch active markets")
    p_fetch.add_argument("--limit", type=int, default=30)
    p_fetch.add_argument("--min-volume", type=float, default=1000)
    p_fetch.add_argument("--output", "-o", help="Save JSON to file")

    # analyze
    p_analyze = sub.add_parser("analyze", help="Analyze markets with Claude")
    p_analyze.add_argument("--input", "-i", help="Load markets from JSON file")
    p_analyze.add_argument("--limit", type=int, default=20)
    p_analyze.add_argument("--min-volume", type=float, default=1000)
    p_analyze.add_argument("--output", "-o", help="Save analysis to JSON file")

    # trade
    p_trade = sub.add_parser("trade", help="Analyze and execute trades")
    p_trade.add_argument("--input", "-i", help="Load analysis from JSON file")
    p_trade.add_argument("--limit", type=int, default=20)
    p_trade.add_argument("--min-volume", type=float, default=1000)
    p_trade.add_argument("--live", action="store_true", help="Execute real trades (default: dry run)")
    p_trade.add_argument("--max-bet", type=float, help="Max bet size in USDC")
    p_trade.add_argument("--min-edge", type=float, help="Min edge threshold (0.0-1.0)")

    # dashboard
    p_dash = sub.add_parser("dashboard", help="Launch Streamlit dashboard")

    args = parser.parse_args()

    if args.command == "fetch":
        cmd_fetch(args)
    elif args.command == "analyze":
        cmd_analyze(args)
    elif args.command == "trade":
        cmd_trade(args)
    elif args.command == "dashboard":
        import subprocess
        subprocess.run([sys.executable, "-m", "streamlit", "run", "dashboard.py"])
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
