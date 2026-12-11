import csv
from dataclasses import dataclass

from backtest_paxg import (
    BacktestConfig,
    apply_entry_slippage,
    apply_exit_slippage,
    average_true_range,
    calculate_metrics,
    entry_signal,
    load_candles,
    log_trade,
    position_size,
    simple_moving_average,
    split_data,
)


DATA_FILE = "paxg_15m_history.csv"
MIN_VOLATILITY_RATIO = 0.001
MIN_EXPECTED_MOVEMENT_RATIO = 0.002
MIN_MEANINGFUL_VALIDATION_TRADES = 200


@dataclass(frozen=True)
class StrategySpec:
    key: str
    name: str
    warmup: int
    signal: object


def strategy_a_signal(candles, index, config):
    """Trend continuation: higher trend, pullback to SMA20, recovery close."""
    trend = simple_moving_average(candles, index, 100)
    fast = simple_moving_average(candles, index, 20)
    previous_fast = simple_moving_average(candles, index - 1, 20)
    atr = average_true_range(candles, index, config.atr_period)
    if None in (trend, fast, previous_fast, atr) or atr <= 0:
        return None
    previous = candles[index - 1]
    current = candles[index]
    if (
        previous["close"] > trend
        and previous["low"] <= previous_fast
        and current["close"] > fast
    ):
        return {"stop_price": current["close"] - 1.5 * atr, "risk_multiple": 2.0}
    return None


def strategy_b_signal(candles, index, config):
    """Liquidity sweep reversal: sweep a prior low, then close back inside range."""
    lookback = 10
    atr = average_true_range(candles, index, config.atr_period)
    if index < lookback or atr is None or atr <= 0:
        return None
    prior_range = candles[index - lookback:index]
    prior_low = min(candle["low"] for candle in prior_range)
    current = candles[index]
    if current["low"] < prior_low and current["close"] > prior_low:
        return {
            "stop_price": current["low"] - 0.25 * atr,
            "risk_multiple": 2.0,
        }
    return None


@dataclass(frozen=True)
class StrategyDConfig:
    key: str
    target_r: float
    stop_atr_multiple: float


def strategy_d_signal(candles, index, config, variant):
    """Strategy B with fixed volatility, movement, stop, and target controls."""
    lookback = 10
    atr = average_true_range(candles, index, config.atr_period)
    if index < lookback or atr is None or atr <= 0:
        return None

    current = candles[index]
    if atr / current["close"] < MIN_VOLATILITY_RATIO:
        return None
    expected_movement = atr * variant.target_r
    if expected_movement / current["close"] < MIN_EXPECTED_MOVEMENT_RATIO:
        return None

    prior_range = candles[index - lookback:index]
    prior_low = min(candle["low"] for candle in prior_range)
    if current["low"] < prior_low and current["close"] > prior_low:
        return {
            "stop_atr_multiple": variant.stop_atr_multiple,
            "risk_multiple": variant.target_r,
        }
    return None


def strategy_c_signal(candles, index, config):
    """Regime filter: trade SMA recovery only when trend displacement is high."""
    fast = simple_moving_average(candles, index, 20)
    slow = simple_moving_average(candles, index, 50)
    previous_fast = simple_moving_average(candles, index - 1, 20)
    previous_slow = simple_moving_average(candles, index - 1, 50)
    atr = average_true_range(candles, index, config.atr_period)
    if None in (fast, slow, previous_fast, previous_slow, atr) or atr <= 0:
        return None
    current = candles[index]
    previous = candles[index - 1]
    trending = abs(fast - slow) / atr >= 1.5
    bullish = current["close"] > slow and fast > slow
    recovery = previous["close"] <= previous_fast and current["close"] > fast
    if trending and bullish and recovery:
        return {"stop_price": current["close"] - 1.5 * atr, "risk_multiple": 2.0}
    return None


def run_strategy(candles, split_name, strategy, config):
    equity = config.initial_equity
    equity_curve = [equity]
    trades = []
    position = None

    for index in range(strategy.warmup + 1, len(candles)):
        candle = candles[index]
        if position is not None:
            exit_price = None
            exit_reason = None
            if candle["low"] <= position["stop_price"]:
                exit_price = apply_exit_slippage(position["stop_price"], config)
                exit_reason = "stop_loss"
            elif candle["high"] >= position["target_price"]:
                exit_price = apply_exit_slippage(position["target_price"], config)
                exit_reason = "take_profit"
            if exit_price is not None:
                fee = exit_price * position["quantity"] * config.trading_fee_rate
                pnl = (exit_price - position["entry_price"]) * position["quantity"]
                pnl -= position["entry_fee"] + fee
                equity += pnl
                risk_amount = position["risk_amount"]
                log_trade(
                    trades,
                    position,
                    candle["time"],
                    exit_price,
                    exit_reason,
                    position["entry_fee"] + fee,
                    pnl,
                    pnl / risk_amount if risk_amount else 0.0,
                )
                equity_curve.append(equity)
                position = None

        if position is None:
            signal = strategy.signal(candles, index - 1, config)
            if signal is None:
                continue
            entry_price = apply_entry_slippage(candle["open"], config)
            if "stop_atr_multiple" in signal:
                stop_price = entry_price - signal["stop_atr_multiple"] * average_true_range(
                    candles, index - 1, config.atr_period
                )
            else:
                stop_price = signal["stop_price"]
            if stop_price >= entry_price:
                continue
            risk_per_unit = entry_price - stop_price
            target_price = entry_price + risk_per_unit * signal["risk_multiple"]
            quantity = position_size(equity, entry_price, stop_price, config)
            entry_fee = entry_price * quantity * config.trading_fee_rate
            position = {
                "split": split_name,
                "entry_time": candle["time"],
                "entry_price": entry_price,
                "stop_price": stop_price,
                "target_price": target_price,
                "quantity": quantity,
                "entry_fee": entry_fee,
                "risk_amount": equity * config.risk_per_trade,
            }

    if position is not None:
        candle = candles[-1]
        exit_price = apply_exit_slippage(candle["close"], config)
        fee = exit_price * position["quantity"] * config.trading_fee_rate
        pnl = (exit_price - position["entry_price"]) * position["quantity"]
        pnl -= position["entry_fee"] + fee
        equity += pnl
        risk_amount = position["risk_amount"]
        log_trade(
            trades,
            position,
            candle["time"],
            exit_price,
            "end_of_data",
            position["entry_fee"] + fee,
            pnl,
            pnl / risk_amount if risk_amount else 0.0,
        )
        equity_curve.append(equity)

    return trades, equity_curve


def write_strategy_trades(path, trades):
    fields = [
        "split", "entry_time", "exit_time", "entry_price", "exit_price",
        "quantity", "stop_price", "target_price", "exit_reason", "fees",
        "pnl", "gross_pnl", "r_multiple",
    ]
    with open(path, "w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=fields)
        writer.writeheader()
        writer.writerows(trades)


def print_metrics(strategy_name, split_name, metrics):
    profit_factor = metrics["profit_factor"]
    profit_factor_text = f"{profit_factor:.4f}" if profit_factor != float("inf") else "inf"
    print(f"\n{strategy_name} | {split_name}")
    print(f"Total trades: {metrics['total_trades']}")
    print(f"Win rate: {metrics['win_rate']:.2%}")
    print(f"Profit factor: {profit_factor_text}")
    print(f"Expectancy: {metrics['expectancy']:.2f}")
    print(f"Maximum drawdown: {metrics['maximum_drawdown']:.2f}")
    print(f"Average R: {metrics['average_R']:.4f}")
    print(f"Longest losing streak: {metrics['longest_losing_streak']}")


def add_gross_pnl(trades, candles):
    candles_by_time = {candle["time"]: candle for candle in candles}
    for trade in trades:
        entry_candle = candles_by_time[trade["entry_time"]]
        exit_candle = candles_by_time[trade["exit_time"]]
        raw_exit = (
            trade["stop_price"] if trade["exit_reason"] == "stop_loss"
            else trade["target_price"] if trade["exit_reason"] == "take_profit"
            else exit_candle["close"]
        )
        trade["gross_pnl"] = (raw_exit - entry_candle["open"]) * trade["quantity"]


def print_full_metrics(strategy_name, split_name, metrics, trades):
    print_metrics(strategy_name, split_name, metrics)
    print(f"Gross PnL: {sum(trade['gross_pnl'] for trade in trades):.2f}")
    print(f"Net PnL: {sum(trade['pnl'] for trade in trades):.2f}")


def main():
    candles = load_candles(DATA_FILE)
    splits = split_data(candles)
    config = BacktestConfig()
    strategies = [
        StrategySpec("a", "Strategy A - Trend continuation", 100, strategy_a_signal),
        StrategySpec("b", "Strategy B - Liquidity sweep reversal", 14, strategy_b_signal),
        StrategySpec("c", "Strategy C - Regime-filtered trend", 50, strategy_c_signal),
    ]
    d_variants = [
        StrategyDConfig("d1", 1.25, 1.25),
        StrategyDConfig("d2", 1.50, 1.25),
        StrategyDConfig("d3", 1.50, 1.50),
    ]
    strategies.extend(
        StrategySpec(
            variant.key,
            f"Strategy {variant.key.upper()} - Filtered liquidity sweep",
            14,
            lambda candles, index, config, variant=variant: strategy_d_signal(
                candles, index, config, variant
            ),
        )
        for variant in d_variants
    )
    validation_results = {}

    print("Comparing fixed strategy candidates on TRAIN and VALIDATION only.")
    print("The final 20% test split is intentionally not loaded or evaluated.")

    for strategy in strategies:
        strategy_results = {}
        all_strategy_trades = []
        for split_name in ("training", "validation"):
            trades, equity_curve = run_strategy(
                splits[split_name], split_name, strategy, config
            )
            add_gross_pnl(trades, splits[split_name])
            all_strategy_trades.extend(trades)
            metrics = calculate_metrics(trades, equity_curve, config.initial_equity)
            strategy_results[split_name] = metrics
            print_full_metrics(strategy.name, split_name, metrics, trades)
        validation_results[strategy.name] = strategy_results["validation"]
        write_strategy_trades(f"trades_strategy_{strategy.key}.csv", all_strategy_trades)
        print(f"Saved trades_strategy_{strategy.key}.csv ({len(all_strategy_trades)} trades)")

    ranking = sorted(
        ((name, metrics) for name, metrics in validation_results.items()
         if name.startswith("Strategy D")),
        key=lambda item: (
            item[1]["total_trades"] >= MIN_MEANINGFUL_VALIDATION_TRADES,
            item[1]["expectancy"],
            item[1]["profit_factor"],
            -item[1]["maximum_drawdown"],
        ),
        reverse=True,
    )
    print(
        "\nSTRATEGY D VALIDATION RANKING "
        "(eligibility, expectancy, profit factor, drawdown)"
    )
    for rank, (name, metrics) in enumerate(ranking, start=1):
        meaningful = metrics["total_trades"] >= MIN_MEANINGFUL_VALIDATION_TRADES
        print(
            f"{rank}. {name}: {'MEANINGFUL' if meaningful else 'INSUFFICIENT TRADES'}, "
            f"trades={metrics['total_trades']}, expectancy={metrics['expectancy']:.2f}, "
            f"profit_factor={metrics['profit_factor']:.4f}, "
            f"max_drawdown={metrics['maximum_drawdown']:.2f}"
        )
    meaningful_variants = [
        name for name, metrics in ranking
        if metrics["total_trades"] >= MIN_MEANINGFUL_VALIDATION_TRADES
        and metrics["expectancy"] > 0
    ]
    if meaningful_variants:
        print("\nOUT-OF-SAMPLE DECISION: D variants above are candidates only; no test was run.")
    else:
        print("\nOUT-OF-SAMPLE DECISION: No D variant qualifies for test consideration.")


if __name__ == "__main__":
    main()