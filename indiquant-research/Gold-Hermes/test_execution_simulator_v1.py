import json
from pathlib import Path

import pytest

from execution_simulator import ExecutionSimulator
from risk_engine import RiskConfig, RiskEngine


@pytest.fixture
def fresh_env(tmp_path):
    state_path = tmp_path / "execution_state.json"
    log_path = tmp_path / "execution.log"
    risk_state_path = tmp_path / "risk_state.json"
    risk_log_path = tmp_path / "risk_log.log"
    risk_engine = RiskEngine(config=RiskConfig(), balance=10000.0, state_path=risk_state_path, log_path=risk_log_path)
    risk_engine.reset_state()
    sim = ExecutionSimulator(risk_engine=risk_engine, balance=10000.0, state_path=state_path, log_path=log_path)
    sim.reset()
    return sim, risk_engine, state_path, log_path


def test_accepted_entry(fresh_env):
    sim, risk, _, _ = fresh_env
    decision = sim.submit({
        "signal_id": "sig-open",
        "side": "LONG",
        "entry_price": 100.0,
        "stop_price": 99.5,
        "target_price": 101.5,
    })
    assert decision.accepted is True
    assert decision.open_position is not None
    assert decision.order_id is not None
    assert decision.quantity == pytest.approx(10000 * 0.005 / 0.5)


def test_risk_engine_rejection_blocks(fresh_env):
    sim, risk, _, _ = fresh_env
    risk.state["daily_pnl"] = -150.0
    risk.save_state()
    decision = sim.submit({
        "signal_id": "sig-reject-risk",
        "side": "LONG",
        "entry_price": 100.0,
        "stop_price": 99.5,
        "target_price": 101.5,
    })
    assert decision.accepted is False
    assert decision.reason == "daily loss limit breached"
    assert sim.state.get("open_position") is None


def test_duplicate_order_rejects(fresh_env):
    sim, risk, _, _ = fresh_env
    first = sim.submit({
        "signal_id": "sig-dup",
        "side": "LONG",
        "entry_price": 100.0,
        "stop_price": 99.5,
        "target_price": 101.5,
    })
    assert first.accepted is True
    second = sim.submit({
        "signal_id": "sig-dup",
        "side": "LONG",
        "entry_price": 101.0,
        "stop_price": 99.0,
        "target_price": 102.0,
    })
    assert second.accepted is False
    assert second.reason == "duplicate signal_id"
    assert sim.state["open_position"] is not None


def test_stop_loss_exit(fresh_env):
    sim, risk, _, _ = fresh_env
    first = sim.submit({
        "signal_id": "sig-sl",
        "side": "LONG",
        "entry_price": 100.0,
        "stop_price": 99.5,
        "target_price": 101.5,
    })
    pos = sim.close_position("STOP_LOSS", exit_price=99.0)
    assert pos["status"] == "CLOSED"
    assert pos["exit_reason"] == "STOP_LOSS"
    assert pos["realized_pnl"] < 0


def test_take_profit_exit(fresh_env):
    sim, risk, _, _ = fresh_env
    sim.submit({
        "signal_id": "sig-tp",
        "side": "LONG",
        "entry_price": 100.0,
        "stop_price": 99.5,
        "target_price": 101.5,
    })
    pos = sim.close_position("TAKE_PROFIT", exit_price=101.5)
    assert pos["status"] == "CLOSED"
    assert pos["exit_reason"] == "TAKE_PROFIT"
    assert pos["realized_pnl"] > 0


def test_fee_and_slippage_applied(fresh_env):
    sim, risk, _, _ = fresh_env
    first = sim.submit({
        "signal_id": "sig-fee",
        "side": "LONG",
        "entry_price": 100.0,
        "stop_price": 99.5,
        "target_price": 101.5,
    })
    assert first.accepted is True
    pos = first.open_position
    assert pos["fees"] > 0
    assert pos["entry"] > 100.0


def test_restart_with_open_position(fresh_env):
    sim, risk, state_path, log_path = fresh_env
    first = sim.submit({
        "signal_id": "sig-restore",
        "side": "LONG",
        "entry_price": 100.0,
        "stop_price": 99.5,
        "target_price": 101.5,
    })
    assert first.accepted is True
    sim2 = ExecutionSimulator(risk_engine=risk, balance=10000.0, state_path=state_path, log_path=log_path)
    restored = sim2.restore_open_position()
    assert restored is not None
    assert restored["signal_id"] == "sig-restore"
    assert restored["status"] == "OPEN"


def test_kill_switch_rejects_new_positions(fresh_env):
    sim, risk, _, _ = fresh_env
    risk.arm_kill_switch()
    decision = sim.submit({
        "signal_id": "sig-kill",
        "side": "LONG",
        "entry_price": 100.0,
        "stop_price": 99.5,
        "target_price": 101.5,
    })
    assert decision.accepted is False
    assert decision.reason == "kill switch active"
    assert sim.state.get("open_position") is None