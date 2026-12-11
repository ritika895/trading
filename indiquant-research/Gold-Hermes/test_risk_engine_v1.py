import json
import os
import tempfile
from pathlib import Path

import pytest

from risk_engine import RiskConfig, RiskEngine


@pytest.fixture
def temp_env(tmp_path):
    state_path = tmp_path / "risk_state.json"
    log_path = tmp_path / "risk_engine.log"
    engine = RiskEngine(config=RiskConfig(), balance=10000.0, state_path=state_path, log_path=log_path)
    engine.reset_state()
    return engine, state_path, log_path


def test_normal_sizing_accepts(temp_env):
    engine, _, _ = temp_env
    decision = engine.evaluate({
        "signal_id": "sig-normal",
        "side": "LONG",
        "entry_price": 100.0,
        "stop_price": 99.5,
    })
    assert decision.accepted is True
    assert decision.quantity == pytest.approx(10000 * 0.005 / 0.5)
    assert decision.reason == ""


def test_missing_or_invalid_stop_rejects(temp_env):
    engine, _, _ = temp_env
    missing = engine.evaluate({"signal_id": "sig-missing-stop", "side": "LONG", "entry_price": 100.0})
    assert missing.accepted is False
    assert "missing stop_price" in missing.reason

    invalid = engine.evaluate({"signal_id": "sig-invalid-stop", "side": "LONG", "entry_price": 100.0, "stop_price": "bad"})
    assert invalid.accepted is False
    assert "invalid stop_price" in invalid.reason


def test_daily_loss_breach_rejects(temp_env):
    engine, _, _ = temp_env
    engine.state["daily_pnl"] = -150.0
    engine.save_state()
    decision = engine.evaluate({
        "signal_id": "sig-daily-loss",
        "side": "LONG",
        "entry_price": 100.0,
        "stop_price": 99.5,
    })
    assert decision.accepted is False
    assert "daily loss limit breached" in decision.reason


def test_three_consecutive_losses_pauses(temp_env):
    engine, _, _ = temp_env
    engine.state["consecutive_losses"] = 3
    engine.save_state()
    decision = engine.evaluate({
        "signal_id": "sig-three-loss",
        "side": "LONG",
        "entry_price": 100.0,
        "stop_price": 99.5,
    })
    assert decision.accepted is False
    assert "three consecutive losses reached" in decision.reason


def test_duplicate_signal_rejects(temp_env):
    engine, _, _ = temp_env
    first = engine.evaluate({"signal_id": "sig-dup", "side": "LONG", "entry_price": 100.0, "stop_price": 99.5})
    assert first.accepted is True
    second = engine.evaluate({"signal_id": "sig-dup", "side": "LONG", "entry_price": 101.0, "stop_price": 99.0})
    assert second.accepted is False
    assert "duplicate signal_id" in second.reason


def test_excessive_size_rejects(temp_env):
    engine, _, _ = temp_env
    # risk-distance tiny creates enormous quantity > max_position_size
    decision = engine.evaluate({
        "signal_id": "sig-size",
        "side": "LONG",
        "entry_price": 100.0,
        "stop_price": 99.99,
    })
    assert decision.accepted is False
    assert "excessive size" in decision.reason


def test_kill_switch_rejects(temp_env):
    engine, _, _ = temp_env
    engine.arm_kill_switch()
    decision = engine.evaluate({
        "signal_id": "sig-kill",
        "side": "LONG",
        "entry_price": 100.0,
        "stop_price": 99.5,
    })
    assert decision.accepted is False
    assert "kill switch armed" in decision.reason


def test_state_restores_after_restart(temp_env):
    engine, state_path, log_path = temp_env
    engine.evaluate({"signal_id": "sig-restore", "side": "LONG", "entry_price": 100.0, "stop_price": 99.5})
    engine2 = RiskEngine(config=RiskConfig(), balance=10000.0, state_path=state_path, log_path=log_path)
    assert engine2.state["seen_signal_ids"] == ["sig-restore"]
    assert engine2.state["open_positions"] == 1