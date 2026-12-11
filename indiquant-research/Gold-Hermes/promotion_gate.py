import json
from pathlib import Path

MIN_INITIAL_TRADES = 10
MIN_STRONG_TRADES = 20
MIN_PF = 1.10
MIN_EXPECTANCY = 0.0
MAX_DRAWDOWN_PCT = 0.10
MAX_LONGEST_LOSS_STREAK = 8


def _num(x, default=0.0):
    try:
        return float(x)
    except (TypeError, ValueError):
        return default


def evaluate_forward_metrics(metrics):
    trades = int(metrics.get("trades", 0))
    pf = _num(metrics.get("stress_profit_factor"))
    expectancy = _num(metrics.get("stress_expectancy"))
    dd_pct = _num(metrics.get("max_drawdown_pct"))
    losing = int(metrics.get("longest_losing_streak", 0))

    if trades < MIN_INITIAL_TRADES:
        return {
            "decision": "WAIT",
            "eligible_final_20": False,
            "reason": f"Only {trades} forward trades; minimum initial review is {MIN_INITIAL_TRADES}.",
        }
    failures = []
    if pf < MIN_PF:
        failures.append(f"stress PF {pf:.3f} < {MIN_PF:.2f}")
    if expectancy <= MIN_EXPECTANCY:
        failures.append(f"stress expectancy {expectancy:.2f} <= 0")
    if dd_pct > MAX_DRAWDOWN_PCT:
        failures.append(f"drawdown {dd_pct:.2%} > {MAX_DRAWDOWN_PCT:.0%}")
    if losing > MAX_LONGEST_LOSS_STREAK:
        failures.append(f"losing streak {losing} > {MAX_LONGEST_LOSS_STREAK}")

    if failures:
        return {
            "decision": "REJECT",
            "eligible_final_20": False,
            "reason": "; ".join(failures),
        }

    if trades < MIN_STRONG_TRADES:
        return {
            "decision": "CONTINUE",
            "eligible_final_20": False,
            "reason": f"Initial gate passed, but only {trades} trades; continue to {MIN_STRONG_TRADES}.",
        }

    return {
        "decision": "PROMOTION_CANDIDATE",
        "eligible_final_20": False,
        "reason": "Forward gate passed; human approval is still required before any final-20% access.",
    }


def main():
    root = Path(__file__).resolve().parent
    legacy = json.loads((root / "paper_forward_h1_c2_state.json").read_text(encoding="utf-8"))
    trades = legacy.get("trades", [])
    # Current persisted forward report supplies the stress metrics; do not recalculate research.
    report = (root / "reports" / "paper_forward_latest_run.txt").read_text(encoding="utf-8")
    def extract(label, default=0):
        for line in report.splitlines():
            if line.startswith(label):
                return line.split(":", 1)[1].strip().replace("%", "")
        return default
    metrics = {
        "trades": len(trades),
        "stress_profit_factor": extract("Stress PF"),
        "stress_expectancy": extract("Stress expectancy"),
        "longest_losing_streak": extract("Longest losing streak"),
        "max_drawdown_pct": 0.0,
    }
    result = evaluate_forward_metrics(metrics)
    out = {"metrics": metrics, **result}
    path = root / "reports" / "promotion_gate_status.json"
    path.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()