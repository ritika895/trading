import csv
import math
import statistics
from datetime import datetime, timezone


DATA_FILE = "paxg_1h_history.csv"
REPORT_FILE = "paxg_1h_training_research_report.txt"
FEE_PER_SIDE = 0.0001
BASE_SLIPPAGE_PER_SIDE = 0.0001
STRESS_SLIPPAGE_PER_SIDE = 0.0002
REQUIRED_COLUMNS = {"time", "open", "high", "low", "close", "volume"}


def load_candles(path):
    candles = []
    with open(path, newline="", encoding="utf-8") as file:
        reader = csv.DictReader(file)
        if REQUIRED_COLUMNS - set(reader.fieldnames or []):
            raise ValueError("H1 CSV is missing required OHLCV columns")
        previous_time = None
        for row in reader:
            candle = {key: float(row[key]) for key in REQUIRED_COLUMNS if key != "time"}
            candle["time"] = int(row["time"])
            if previous_time is not None and candle["time"] <= previous_time:
                raise ValueError("H1 timestamps are not strictly chronological")
            if candle["high"] < max(candle["open"], candle["close"]):
                raise ValueError("H1 high is below open/close")
            if candle["low"] > min(candle["open"], candle["close"]):
                raise ValueError("H1 low is above open/close")
            if not all(math.isfinite(candle[key]) for key in candle if key != "time"):
                raise ValueError("H1 contains non-finite OHLCV values")
            candles.append(candle)
            previous_time = candle["time"]
    if len(candles) < 100:
        raise ValueError("At least 100 H1 candles are required")
    return candles


def percentile(values, fraction):
    values = sorted(values)
    if not values:
        return 0.0
    if len(values) == 1:
        return values[0]
    position = (len(values) - 1) * fraction
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return values[lower]
    weight = position - lower
    return values[lower] * (1 - weight) + values[upper] * weight


def summary(values):
    values = [value for value in values if math.isfinite(value)]
    return {
        "median": statistics.median(values),
        "average": statistics.mean(values),
        "p90": percentile(values, 0.90),
        "minimum": min(values),
        "maximum": max(values),
    }


def atr(candles, index, period=14):
    if index < period:
        return None
    ranges = []
    for current_index in range(index - period + 1, index + 1):
        current = candles[current_index]
        previous_close = candles[current_index - 1]["close"]
        ranges.append(max(
            current["high"] - current["low"],
            abs(current["high"] - previous_close),
            abs(current["low"] - previous_close),
        ))
    return sum(ranges) / period


def signed_return(candles, index, horizon):
    if index + horizon >= len(candles):
        return None
    return candles[index + horizon]["close"] / candles[index]["close"] - 1


def trend_persistence(candles):
    results = {}
    for horizon in (3, 6, 12, 24):
        same_direction = []
        for index in range(len(candles) - horizon):
            first = candles[index + 1]["close"] - candles[index]["close"]
            later = candles[index + horizon]["close"] - candles[index + 1]["close"]
            if first != 0 and later != 0:
                same_direction.append(first * later > 0)
        results[horizon] = sum(same_direction) / len(same_direction)
    return results


def excursion_stats(candles, horizon=24):
    favorable = []
    adverse = []
    for index in range(len(candles) - horizon):
        entry = candles[index]["close"]
        future = candles[index + 1:index + horizon + 1]
        favorable.append(max(candle["high"] for candle in future) / entry - 1)
        adverse.append(1 - min(candle["low"] for candle in future) / entry)
    return summary(favorable), summary(adverse)


def liquidity_sweeps(candles, lookback=10):
    sweeps = 0
    for index in range(lookback, len(candles)):
        prior = candles[index - lookback:index]
        prior_low = min(candle["low"] for candle in prior)
        prior_high = max(candle["high"] for candle in prior)
        current = candles[index]
        swept_low = current["low"] < prior_low and current["close"] > prior_low
        swept_high = current["high"] > prior_high and current["close"] < prior_high
        sweeps += swept_low or swept_high
    return sweeps, len(candles) - lookback


def movement_distribution(candles, horizon):
    values = [abs(signed_return(candles, index, horizon))
              for index in range(len(candles) - horizon)]
    return summary(values)


def pct(value):
    return f"{value * 100:.3f}%"


def money(value):
    return f"{value:.4f}"


def main():
    candles = load_candles(DATA_FILE)
    training_end = int(len(candles) * 0.60)
    validation_end = training_end + int(len(candles) * 0.20)
    training = candles[:training_end]
    report = []
    report.append("PAXG-USDT H1 TRAINING-ONLY RESEARCH REPORT")
    report.append("Source: public CoinDCX market-data candles; no API keys or orders.")
    report.append(f"Candles: total={len(candles)}, training={training_end}, "
                  f"validation={validation_end - training_end}, "
                  f"test={len(candles) - validation_end} (not evaluated)")
    report.append(f"Training range: {datetime.fromtimestamp(training[0]['time'] / 1000, timezone.utc).isoformat()} "
                  f"to {datetime.fromtimestamp(training[-1]['time'] / 1000, timezone.utc).isoformat()}")
    report.append(f"Cost reference: fee={FEE_PER_SIDE:.2%}/side, "
                  f"base slippage={BASE_SLIPPAGE_PER_SIDE:.2%}/side, "
                  f"stress slippage={STRESS_SLIPPAGE_PER_SIDE:.2%}/side")

    atr_ratios = []
    hourly_ranges = []
    for index, candle in enumerate(training):
        current_atr = atr(training, index)
        if current_atr is not None:
            atr_ratios.append(current_atr / candle["close"])
        hourly_ranges.append((candle["high"] - candle["low"]) / candle["close"])
    report.append("\nATR / price distribution")
    for label, values in (("ATR14/close", atr_ratios), ("hourly high-low/close", hourly_ranges)):
        result = summary(values)
        report.append(f"{label}: median={pct(result['median'])}, average={pct(result['average'])}, "
                      f"p90={pct(result['p90'])}, max={pct(result['maximum'])}")

    report.append("\nTypical absolute price movement")
    for horizon in (1, 3, 6, 12, 24):
        result = movement_distribution(training, horizon)
        report.append(f"{horizon}h: median={pct(result['median'])}, average={pct(result['average'])}, "
                      f"p90={pct(result['p90'])}, max={pct(result['maximum'])}")

    report.append("\nTrend persistence")
    persistence = trend_persistence(training)
    for horizon, value in persistence.items():
        report.append(f"Continuation after first-hour direction over next {horizon}h: {pct(value)}")

    favorable, adverse = excursion_stats(training)
    report.append("\n24-hour maximum excursions from hourly close")
    report.append(f"MFE: median={pct(favorable['median'])}, average={pct(favorable['average'])}, "
                  f"p90={pct(favorable['p90'])}, max={pct(favorable['maximum'])}")
    report.append(f"MAE: median={pct(adverse['median'])}, average={pct(adverse['average'])}, "
                  f"p90={pct(adverse['p90'])}, max={pct(adverse['maximum'])}")

    sweep_count, eligible = liquidity_sweeps(training)
    report.append("\nMeaningful liquidity sweeps")
    report.append(f"10-hour prior-range sweep-and-close-back events: {sweep_count} / {eligible} "
                  f"({pct(sweep_count / eligible)})")

    report.append("\nEconomic interpretation")
    report.append("The round-trip reference hurdle is approximately 0.04%: 0.02% fees plus 0.02% base slippage.")
    report.append("Movement distributions should be compared with this hurdle and with stop/target distances; no parameter was optimized.")
    report.append("A persistence rate above 50% supports continuation; a rate below 50% supports reversal, subject to costs and sample size.")

    report.append("\nRecommended H1 hypotheses (at most three; not backtested)")
    report.append("1. Volatility-gated trend continuation: trade only when ATR14/price is materially above its training median, with a multi-hour continuation filter. The aim is to seek moves comfortably larger than the 0.04% round-trip hurdle.")
    report.append("2. Range-bound liquidity-sweep reversal: fade only confirmed sweeps that close back inside a prior range during lower-persistence regimes. The edge must target a mean reversion move larger than costs.")
    report.append("3. Breakout retest continuation: require a prior-range breakout followed by a successful retest, then target the observed 6h-24h movement distribution. This reduces entries whose expected movement is too small to pay costs.")
    report.append("No hypothesis was optimized or backtested in this stage. No conclusion is made about validation or test performance.")

    with open(REPORT_FILE, "w", encoding="utf-8") as file:
        file.write("\n".join(report) + "\n")
    print("\n".join(report))
    print(f"\nSaved report: {REPORT_FILE}")


if __name__ == "__main__":
    main()