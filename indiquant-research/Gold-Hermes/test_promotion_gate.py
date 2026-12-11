import promotion_gate as pg


def m(trades, pf=1.2, exp=5, dd=.05, losing=3):
    return {
        "trades": trades,
        "stress_profit_factor": pf,
        "stress_expectancy": exp,
        "max_drawdown_pct": dd,
        "longest_losing_streak": losing,
    }


def test_wait_before_initial_sample():
    r = pg.evaluate_forward_metrics(m(9))
    assert r["decision"] == "WAIT"
    assert r["eligible_final_20"] is False


def test_reject_bad_stress_pf():
    r = pg.evaluate_forward_metrics(m(10, pf=0.9))
    assert r["decision"] == "REJECT"


def test_continue_if_initial_gate_passes():
    r = pg.evaluate_forward_metrics(m(10))
    assert r["decision"] == "CONTINUE"


def test_candidate_after_strong_sample_but_final_stays_locked():
    r = pg.evaluate_forward_metrics(m(20))
    assert r["decision"] == "PROMOTION_CANDIDATE"
    assert r["eligible_final_20"] is False