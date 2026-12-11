import csv
import math
import os
from dataclasses import dataclass
from datetime import datetime, timezone


DATA_FILE = "paxg_15m_history.csv"
TRADES_FILE = "trades.csv"
REQUIRED_COLUMNS = {"time", "open", "high", "low", "close", "volume"}


@dataclass(frozen=True)
class BacktestConfig:
    initial_equity: float = 10_000.0
    risk_per_trade: float = 0.01
    trading_fee_rate: float = 0.0005
    slippage_bps: float = 2.0
    fast_period: int = 20
    slow_period: int = 50
    atr_period: int = 14
    stop_atr_multiple: float = 2.0
    target_atr_multiple: float = 3.0


def parse_timestamp(value):
    timestamp = int(value)
    if timestamp <= 0:
        raise ValueError("timestamps must be positive millisecond values")
    return timestamp


def load_candles(path):
    if not os.path.exists(path):
        raise FileNotFoundError(f"Missing historical data file: {path}")

    candles = []
    with open(path, newline="", encoding="utf-8") as file:
        reader = csv.DictReader(file)
        columns = set(reader.fieldnames or [])
        missing = REQUIRED_COLUMNS - columns
        if missing:
            raise ValueError(f"Missing required OHLCV columns: {sorted(missing)}")

        previous_time = None
        for row_number, row in enumerate(reader, start=2):
            try:
                candle = {
                    "time": parse_timestamp(row["time"]),
                    "open": float(row["open"]),
                    "high": float(row["high"]),
                    "low": float(row["low"]),
                    "close": float(row["close"]),
                    "volume": float(row["volume"]),
                }
            except (KeyError, TypeError, ValueError) as error:
                raise ValueError(f"Invalid candle on CSV row {row_number}") from error

            values = [candle[column] for column in REQUIRED_COLUMNS]
            if not all(math.isfinite(value) for value in values):
                raise ValueError(f"Non-finite OHLCV value on CSV row {row_number}")
            if candle["high"] < max(candle["open"], candle["close"]):
                raise ValueError(f"High is below open/close on CSV row {row_number}")
            if candle["low"] > min(candle["open"], candle["close"]):
                raise ValueError(f"Low is above open/close on CSV row {row_number}")
            if candle["low"] > candle["high"] or candle["volume"] < 0:
                raise ValueError(f"Invalid range or volume on CSV row {row_number}")
            if previous_time is not None and candle["time"] <= previous_time:
                raise ValueError("timestamps must be strictly chronological and unique")

            candles.append(candle)
            previous_time = candle["time"]

    if len(candles) < 3:
        raise ValueError("at least three candles are required")
    return candles


def split_data(candles):
    training_end = int(len(candles) * 0.60)
    validation_end = training_end + int(len(candles) * 0.20)
    return {
        "training": candles[:training_end],
        "validation": candles[training_end:validation_end],
        "test": candles[validation_end:],
    }


def simple_moving_average(candles, index, period):
    if index + 1 < period:
        return None
    closes = [candle["close"] for candle in candles[index + 1 - period:index + 1]]
    return sum(closes) / period


def average_true_range(candles, index, period):
    if index < period:
        return None
    true_ranges = []
    for current_index in range(index - period + 1, index + 1):
        current = candles[current_index]
        previous_close = candles[current_index - 1]["close"]
        true_ranges.append(
            max(
                current["high"] - current["low"],
                abs(current["high"] - previous_close),
                abs(current["low"] - previous_close),
            )
        )
    return sum(true_ranges) / period


def entry_signal(candles, index, config):
    """Fixed placeholder: enter long after a completed bullish SMA crossover."""
    if index < config.slow_period:
        return False
    fast_now = simple_moving_average(candles, index, config.fast_period)
    slow_now = simple_moving_average(candles, index, config.slow_period)
    fast_previous = simple_moving_average(candles, index - 1, config.fast_period)
    slow_previous = simple_moving_average(candles, index - 1, config.slow_period)
    return (
        fast_previous is not None
        and slow_previous is not None
        and fast_now is not None
        and slow_now is not None
        and fast_previous <= slow_previous
        and fast_now > slow_now
    )


def stop_loss(entry_price, atr, config):
    return entry_price - atr * config.stop_atr_multiple


def take_profit(entry_price, atr, config):
    return entry_price + atr * config.target_atr_multiple


def position_size(equity, entry_price, stop_price, config):
    risk_amount = equity * config.risk_per_trade
    risk_per_unit = entry_price - stop_price
    if risk_per_unit <= 0:
        return 0.0
    return risk_amount / risk_per_unit


def apply_entry_slippage(price, config):
    return price * (1 + config.slippage_bps / 10000)


def apply_exit_slippage(price, config):
    return price * (1 - config.slippage_bps / 10000)


def log_trade(trades, position, exit_time, exit_price, exit_reason, fee, pnl, r_multiple):
    trades.append(
        {
            "split": position["split"],
            "entry_time": position["entry_time"],
            "exit_time": exit_time,
            "entry_price": position["entry_price"],
            "exit_price": exit_price,
            "quantity": position["quantity"],
            "stop_price": position["stop_price"],
            "target_price": position["target_price"],
            "exit_reason": exit_reason,
            "fees": fee,
            "pnl": pnl,
            "r_multiple": r_multiple,
        }
    )


def run_backtest(candles, split_name, config):
    equity = config.initial_equity
    equity_curve = [equity]
    trades = []
    position = None

    for index in range(config.slow_period + 1, len(candles)):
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
                exit_notional = exit_price * position["quantity"]
                fee = exit_notional * config.trading_fee_rate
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

        if position is None and index >= config.slow_period + 1:
            signal_index = index - 1
            atr = average_true_range(candles, signal_index, config.atr_period)
            if entry_signal(candles, signal_index, config) and atr and atr > 0:
                entry_price = apply_entry_slippage(candle["open"], config)
                stop_price = stop_loss(entry_price, atr, config)
                target_price = take_profit(entry_price, atr, config)
                quantity = position_size(equity, entry_price, stop_price, config)
                entry_fee = entry_price * quantity * config.trading_fee_rate
                risk_amount = equity * config.risk_per_trade
                position = {
                    "split": split_name,
                    "entry_time": candle["time"],
                    "entry_price": entry_price,
                    "stop_price": stop_price,
                    "target_price": target_price,
                    "quantity": quantity,
                    "entry_fee": entry_fee,
                    "risk_amount": risk_amount,
                }

    if position is not None:
        candle = candles[-1]
        exit_price = apply_exit_slippage(candle["close"], config)
        exit_notional = exit_price * position["quantity"]
        fee = exit_notional * config.trading_fee_rate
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


def calculate_metrics(trades, equity_curve, initial_equity):
    wins = [trade["pnl"] for trade in trades if trade["pnl"] > 0]
    losses = [trade["pnl"] for trade in trades if trade["pnl"] < 0]
    gross_profit = sum(wins)
    gross_loss = abs(sum(losses))
    peak = initial_equity
    max_drawdown = 0.0
    losing_streak = 0
    longest_losing_streak = 0
    for equity in equity_curve:
        peak = max(peak, equity)
        max_drawdown = max(max_drawdown, peak - equity)
    for trade in trades:
        if trade["pnl"] < 0:
            losing_streak += 1
            longest_losing_streak = max(longest_losing_streak, losing_streak)
        else:
            losing_streak = 0

    total = len(trades)
    return {
        "total_trades": total,
        "win_rate": len(wins) / total if total else 0.0,
        "profit_factor": gross_profit / gross_loss if gross_loss else float("inf"),
        "expectancy": sum(trade["pnl"] for trade in trades) / total if total else 0.0,
        "maximum_drawdown": max_drawdown,
        "average_R": sum(trade["r_multiple"] for trade in trades) / total if total else 0.0,
        "longest_losing_streak": longest_losing_streak,
    }


def write_trades(path, trades):
    fields = [
        "split", "entry_time", "exit_time", "entry_price", "exit_price",
        "quantity", "stop_price", "target_price", "exit_reason", "fees",
        "pnl", "r_multiple",
    ]
    with open(path, "w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=fields)
        writer.writeheader()
        writer.writerows(trades)


def format_timestamp(timestamp):
    return datetime.fromtimestamp(timestamp / 1000, tz=timezone.utc).isoformat()


def print_report(name, metrics):
    print(f"\n{name.upper()}")
    print(f"Total trades: {metrics['total_trades']}")
    print(f"Win rate: {metrics['win_rate']:.2%}")
    print(f"Profit factor: {metrics['profit_factor']:.4f}")
    print(f"Expectancy: {metrics['expectancy']:.2f}")
    print(f"Maximum drawdown: {metrics['maximum_drawdown']:.2f}")
    print(f"Average R: {metrics['average_R']:.4f}")
    print(f"Longest losing streak: {metrics['longest_losing_streak']}")


def main():
    candles = load_candles(DATA_FILE)
    splits = split_data(candles)
    config = BacktestConfig()
    all_trades = []

    print(f"Loaded candles: {len(candles)}")
    print(f"Data range: {format_timestamp(candles[0]['time'])} to {format_timestamp(candles[-1]['time'])}")
    print("Split sizes: " + ", ".join(f"{name}={len(rows)}" for name, rows in splits.items()))
    print("Placeholder strategy: fixed SMA(20/50) bullish crossover, ATR stop/target")
    print("The final test split is evaluated with unchanged parameters and is not optimized.")

    for split_name, split_candles in splits.items():
        trades, equity_curve = run_backtest(split_candles, split_name, config)
        all_trades.extend(trades)
        print_report(split_name, calculate_metrics(trades, equity_curve, config.initial_equity))

    write_trades(TRADES_FILE, all_trades)
    print(f"\nSaved trades: {TRADES_FILE} ({len(all_trades)} trades)")
    print("This placeholder result is an engine verification, not a profitability claim.")


if __name__ == "__main__":
    main()