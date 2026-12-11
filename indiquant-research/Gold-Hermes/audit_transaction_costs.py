import csv
import math
import os


STRATEGIES = {
    "D1": "trades_strategy_d1.csv",
    "D2": "trades_strategy_d2.csv",
    "D3": "trades_strategy_d3.csv",
}
INITIAL_EQUITY = 10_000.0
RISK_PER_TRADE = 0.01
PROMOTIONAL_FEE_RATE = 0.0001
RECORDED_SLIPPAGE_BPS = 2.0
RECORDED_SLIPPAGE_RATE = RECORDED_SLIPPAGE_BPS / 10_000
SCENARIOS = (
    ("Scenario 1", 0.0),
    ("Scenario 2", 1.0),
    ("Scenario 3", 2.0),
    ("Scenario 4", 3.0),
)
REQUIRED_COLUMNS = {
    "split", "entry_price", "exit_price", "quantity", "stop_price",
    "fees", "pnl", "r_multiple", "exit_reason",
}


def read_validation_trades(path):
    with open(path, newline="", encoding="utf-8") as file:
        rows = list(csv.DictReader(file))
    if not rows:
        raise ValueError(f"Trade log is empty: {path}")
    missing = REQUIRED_COLUMNS - set(rows[0])
    if missing:
        raise ValueError(f"Missing columns in {path}: {sorted(missing)}")
    return [
        {
            **row,
            "entry_price": float(row["entry_price"]),
            "exit_price": float(row["exit_price"]),
            "quantity": float(row["quantity"]),
            "stop_price": float(row["stop_price"]),
            "fees": float(row["fees"]),
            "pnl": float(row["pnl"]),
            "r_multiple": float(row["r_multiple"]),
        }
        for row in rows
        if row["split"] == "validation"
    ]


def enrich_trade(trade):
    raw_entry = trade["entry_price"] / (1 + RECORDED_SLIPPAGE_RATE)
    raw_exit = trade["exit_price"] / (1 - RECORDED_SLIPPAGE_RATE)
    gross_pnl = (raw_exit - raw_entry) * trade["quantity"]
    trade.update(
        {
            "raw_entry": raw_entry,
            "raw_exit": raw_exit,
            "gross_pnl": gross_pnl,
            "entry_notional": raw_entry * trade["quantity"],
            "exit_notional": raw_exit * trade["quantity"],
        }
    )
    return trade


def metrics(trades, pnl_field):
    pnls = [trade[pnl_field] for trade in trades]
    wins = [pnl for pnl in pnls if pnl > 0]
    losses = [pnl for pnl in pnls if pnl < 0]
    equity = INITIAL_EQUITY
    peak = equity
    max_drawdown = 0.0
    losing_streak = 0
    longest_losing_streak = 0
    for pnl in pnls:
        equity += pnl
        peak = max(peak, equity)
        max_drawdown = max(max_drawdown, peak - equity)
        if pnl < 0:
            losing_streak += 1
            longest_losing_streak = max(longest_losing_streak, losing_streak)
        else:
            losing_streak = 0
    gross_profit = sum(wins)
    gross_loss = abs(sum(losses))
    return {
        "trades": len(trades),
        "win_rate": len(wins) / len(trades) if trades else 0.0,
        "profit_factor": gross_profit / gross_loss if gross_loss else math.inf,
        "expectancy": sum(pnls) / len(pnls) if pnls else 0.0,
        "max_drawdown": max_drawdown,
        "average_r": sum(pnl / ((trade["entry_price"] - trade["stop_price"])
                      * trade["quantity"])
                         for trade, pnl in zip(trades, pnls)) / len(trades)
        if trades else 0.0,
        "longest_losing_streak": longest_losing_streak,
        "gross_pnl": sum(trade["gross_pnl"] for trade in trades),
        "net_pnl": sum(pnls),
    }


def format_metric(value):
    return "inf" if value == math.inf else f"{value:.2f}"


def apply_scenario(trades, fee_rate, slippage_bps):
    slippage_rate = slippage_bps / 10_000
    scenario_trades = []
    total_cost = 0.0
    for trade in trades:
        entry_price = trade["raw_entry"] * (1 + slippage_rate)
        exit_price = trade["raw_exit"] * (1 - slippage_rate)
        entry_slippage = (entry_price - trade["raw_entry"]) * trade["quantity"]
        exit_slippage = (trade["raw_exit"] - exit_price) * trade["quantity"]
        fees = (
            entry_price * trade["quantity"] * fee_rate
            + exit_price * trade["quantity"] * fee_rate
        )
        pnl = (exit_price - entry_price) * trade["quantity"] - fees
        total_cost += trade["gross_pnl"] - pnl
        scenario_trade = dict(trade)
        scenario_trade["scenario_pnl"] = pnl
        scenario_trades.append(scenario_trade)
    return scenario_trades, total_cost


def main():
    print("TRANSACTION-COST AUDIT: VALIDATION TRADES ONLY")
    print("Promotional fee: 0.0100% per side")
    print("Recorded trades use 2.0 bps per side; no signals are rerun.")
    for strategy, path in STRATEGIES.items():
        if not os.path.exists(path):
            raise FileNotFoundError(path)
        trades = [enrich_trade(trade) for trade in read_validation_trades(path)]
        print(f"\n{strategy}: {len(trades)} validation trades")
        for name, slippage_bps in SCENARIOS:
            scenario_trades, total_cost = apply_scenario(
                trades, PROMOTIONAL_FEE_RATE, slippage_bps
            )
            result = metrics(scenario_trades, "scenario_pnl")
            print(
                f"{name} ({PROMOTIONAL_FEE_RATE:.2%}/side + {slippage_bps:.0f} bps/side): "
                f"net_pnl={result['net_pnl']:.2f}, "
                f"expectancy={result['expectancy']:.2f}, "
                f"profit_factor={format_metric(result['profit_factor'])}, "
                f"average_R={result['average_r']:.4f}, "
                f"total_transaction_cost={total_cost:.2f}"
            )


if __name__ == "__main__":
    main()