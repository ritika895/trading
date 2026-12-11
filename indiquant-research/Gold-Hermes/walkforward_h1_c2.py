import csv
import math
from datetime import datetime, timezone

from compare_h1_c_refinements import refinement_signal, RefinementSpec
from compare_h1_strategies import (
    BASE_SLIPPAGE_BPS,
    INITIAL_EQUITY,
    RISK_PER_TRADE,
    STRESS_SLIPPAGE_BPS,
    StrategySpec,
    close_position,
    load_candles,
    metrics,
    recalculate_stress,
    slippage_price,
    position_size,
)


DATA_FILE = "paxg_1h_history.csv"
OUTPUT_FILE = "trades_h1_c2_walkforward.csv"
TOTAL_CANDLES = 36570
FIRST_80_END = int(TOTAL_CANDLES * 0.80)
BLOCK_SIZE = int(TOTAL_CANDLES * 0.20)
MIN_TOTAL_TRADES = 100
REQUIRED_POSITIVE_FOLDS = 2


# These are chronological 20% blocks. The first block supplies initial context;
# each later block is one non-overlapping validation fold.
FOLDS = (
    (BLOCK_SIZE, BLOCK_SIZE * 2, "Fold 1"),
    (BLOCK_SIZE * 2, BLOCK_SIZE * 3, "Fold 2"),
    (BLOCK_SIZE * 3, BLOCK_SIZE * 4, "Fold 3"),
)


def load_first_80_percent(path):
    candles = []
    with open(path, newline="", encoding="utf-8") as file:
        reader = csv.DictReader(file)
        for row_number, row in enumerate(reader):
            if row_number >= FIRST_80_END:
                break
            candles.append({
                "time": int(row["time"]),
                "open": float(row["open"]),
                "high": float(row["high"]),
                "low": float(row["low"]),
                "close": float(row["close"]),
                "volume": float(row["volume"]),
            })
    if len(candles) != FIRST_80_END:
        raise ValueError("H1 data did not contain the expected first 80% boundary")
    return candles


def format_date(timestamp):
    return datetime.fromtimestamp(timestamp / 1000, timezone.utc).date().isoformat()


def close_fold_position(position, candle, reason):
    net_pnl, gross_pnl, fees, exit_price = close_position(
        position, candle, reason, BASE_SLIPPAGE_BPS
    )
    trade = dict(position)
    trade.update({
        "exit_time": candle["time"],
        "exit_price": exit_price,
        "exit_reason": reason,
        "gross_pnl": gross_pnl,
        "fees": fees,
        "net_pnl_1bp": net_pnl,
        "r_multiple_1bp": net_pnl / position["risk_amount"],
    })
    return trade, net_pnl


def run_fold(candles, validation_start, validation_end, strategy, fold_name):
    equity = INITIAL_EQUITY
    trades = []
    position = None
    # The prior block is context only. No position can be opened before validation_start.
    for index in range(validation_start, validation_end):
        candle = candles[index]
        if position is not None:
            stop_hit = (
                candle["low"] <= position["stop_price"]
                if position["direction"] == 1
                else candle["high"] >= position["stop_price"]
            )
            target_hit = (
                candle["high"] >= position["target_price"]
                if position["direction"] == 1
                else candle["low"] <= position["target_price"]
            )
            if stop_hit or target_hit:
                reason = "stop_loss" if stop_hit else "take_profit"
                trade, net_pnl = close_fold_position(position, candle, reason)
                trade["fold"] = fold_name
                equity += net_pnl
                trades.append(trade)
                position = None
        if position is not None:
            continue

        signal = strategy.signal(candles, index - 1)
        if signal is None:
            continue
        direction = signal["direction"]
        entry_price = slippage_price(
            candle["open"], direction, True, BASE_SLIPPAGE_BPS
        )
        stop_price = signal["stop"]
        if (direction == 1 and stop_price >= entry_price) or (
            direction == -1 and stop_price <= entry_price
        ):
            continue
        risk_per_unit = abs(entry_price - stop_price)
        target_price = entry_price + direction * risk_per_unit * signal["target_r"]
        quantity = position_size(equity, entry_price, stop_price)
        position = {
            "fold": fold_name,
            "entry_time": candle["time"],
            "entry_price": entry_price,
            "stop_price": stop_price,
            "target_price": target_price,
            "quantity": quantity,
            "direction": direction,
            "risk_amount": equity * RISK_PER_TRADE,
        }

    if position is not None:
        trade, net_pnl = close_fold_position(
            position, candles[validation_end - 1], "fold_end"
        )
        trade["fold"] = fold_name
        equity += net_pnl
        trades.append(trade)
    return trades


def write_trades(path, trades):
    fields = [
        "fold", "entry_time", "exit_time", "direction", "entry_price", "exit_price",
        "stop_price", "target_price", "quantity", "risk_amount", "exit_reason",
        "gross_pnl", "fees", "net_pnl_1bp", "net_pnl_2bp", "r_multiple_1bp", "r_multiple_2bp",
    ]
    with open(path, "w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=fields)
        writer.writeheader()
        writer.writerows({field: trade[field] for field in fields} for trade in trades)


def print_metrics(label, result):
    profit_factor = "inf" if result["profit_factor"] == math.inf else f"{result['profit_factor']:.4f}"
    print(
        f"{label}: trades={result['trades']}, win_rate={result['win_rate']:.2%}, "
        f"profit_factor={profit_factor}, expectancy={result['expectancy']:.2f}, "
        f"average_R={result['average_r']:.4f}, max_drawdown={result['max_drawdown']:.2f}, "
        f"longest_losing_streak={result['longest_losing_streak']}, "
        f"gross_pnl={result['gross_pnl']:.2f}, net_pnl={result['net_pnl']:.2f}"
    )


def main():
    candles = load_first_80_percent(DATA_FILE)
    strategy = StrategySpec(
        "c2",
        "Frozen H1-C2",
        50,
        lambda rows, index: refinement_signal(
            rows, index, RefinementSpec("c2", "Frozen H1-C2", True)
        ),
    )
    all_trades = []
    fold_results = []
    print("Frozen C2 walk-forward uses only the first 80%; final 20% was not read.")
    for start, end, fold_name in FOLDS:
        trades = run_fold(candles, start, end, strategy, fold_name)
        recalculate_stress(trades)
        all_trades.extend(trades)
        base = metrics(trades, "net_pnl_1bp", "r_multiple_1bp")
        stress = metrics(trades, "net_pnl_2bp", "r_multiple_2bp")
        fold_results.append((fold_name, trades, base, stress))
        print(
            f"\n{fold_name}: {format_date(candles[start]['time'])} to "
            f"{format_date(candles[end - 1]['time'])}"
        )
        print_metrics("1 bp", base)
        print_metrics("2 bps", stress)

    aggregate_base = metrics(all_trades, "net_pnl_1bp", "r_multiple_1bp")
    aggregate_stress = metrics(all_trades, "net_pnl_2bp", "r_multiple_2bp")
    positive_stress_folds = sum(
        stress["net_pnl"] > 0 for _, _, _, stress in fold_results
    )
    period_pnl = [base["net_pnl"] for _, _, base, _ in fold_results]
    concentrated = max(period_pnl) > 2 * max(1.0, sum(max(value, 0) for value in period_pnl)) / len(period_pnl)

    print("\nAGGREGATE NON-OVERLAPPING WALK-FORWARD VALIDATION")
    print_metrics("1 bp", aggregate_base)
    print_metrics("2 bps", aggregate_stress)
    print(f"Positive 2-bps folds: {positive_stress_folds}/{len(fold_results)}")
    print(f"Performance concentrated in one period: {'YES' if concentrated else 'NO'}")
    sampled = aggregate_base["trades"] >= MIN_TOTAL_TRADES
    passes = sampled and positive_stress_folds >= REQUIRED_POSITIVE_FOLDS and not concentrated
    print(f"Total out-of-fold trades >= {MIN_TOTAL_TRADES}: {'YES' if sampled else 'NO'}")
    print(
        "FINAL DECISION: PASS - C2 deserves one-time untouched out-of-sample test."
        if passes else
        "FINAL DECISION: FAIL - C2 does not yet deserve the untouched out-of-sample test."
    )
    write_trades(OUTPUT_FILE, all_trades)
    print(f"Saved combined walk-forward trade log: {OUTPUT_FILE} ({len(all_trades)} trades)")


if __name__ == "__main__":
    main()