import json
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from risk_engine import RiskConfig, RiskDecision, RiskEngine


PROJECT = Path(__file__).resolve().parent
REPORTS_DIR = PROJECT / "reports"
REPORTS_DIR.mkdir(exist_ok=True)

DEFAULT_STATE_FILE = PROJECT / "execution_simulator_state.json"
DEFAULT_LOG_FILE = REPORTS_DIR / "execution_simulator.log"


@dataclass
class ExecutionDecision:
    accepted: bool
    order_id: Optional[str]
    signal_id: Optional[str]
    entry_price: Optional[float]
    stop_price: Optional[float]
    target_price: Optional[float]
    quantity: float
    fees: float
    slippage_bps: int
    stress_bps: int
    reason: str
    open_position: Optional[Dict[str, Any]] = None
    flags: Optional[List[str]] = None


class ExecutionSimulator:
    """Paper-only execution simulator that runs every order through RiskEngine first.

    This module intentionally contains no broker/API code. Simulated market order
    execution, fee capture, base slippage (1 bp), stress result (2 bps), stops,
    targets, and position persistence are all implemented locally.
    """

    def __init__(
        self,
        risk_engine: Optional[RiskEngine] = None,
        config: Optional[RiskConfig] = None,
        balance: float = 10000.0,
        state_path: Optional[Path] = None,
        log_path: Optional[Path] = None,
        fee_bps: int = 1,
        slippage_bps: int = 1,
        stress_bps: int = 2,
    ) -> None:
        self.risk_engine = risk_engine or RiskEngine(config=config or RiskConfig(), balance=balance)
        self.config = self.risk_engine.config
        self.balance = float(balance)
        self.state_path = Path(state_path or DEFAULT_STATE_FILE)
        self.log_path = Path(log_path or DEFAULT_LOG_FILE)
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        self.fee_bps = int(fee_bps)
        self.slippage_bps = int(slippage_bps)
        self.stress_bps = int(stress_bps)
        self.state = self._load_state()
        self._ensure_state_shape()
        self.save_state()

    def _load_state(self) -> Dict[str, Any]:
        if not self.state_path.exists():
            return {
                "open_position": None,
                "orders": [],
                "processed_order_ids": [],
                "processed_signal_ids": [],
                "current_order_id": None,
                "realized_pnl": 0.0,
                "paper_only": True,
                "live_trading": False,
                "slippage_bps": self.slippage_bps,
                "stress_bps": self.stress_bps,
                "fee_bps": self.fee_bps,
            }
        try:
            data = json.loads(self.state_path.read_text(encoding="utf-8"))
        except Exception:
            data = {}
        merged = {
            "open_position": None,
            "orders": [],
            "processed_order_ids": [],
            "processed_signal_ids": [],
            "current_order_id": None,
            "realized_pnl": 0.0,
            "paper_only": True,
            "live_trading": False,
            "slippage_bps": self.slippage_bps,
            "stress_bps": self.stress_bps,
            "fee_bps": self.fee_bps,
        }
        merged.update(data)
        return merged

    def _ensure_state_shape(self) -> None:
        if self.state.get("open_position") is None:
            self.state["open_position"] = None
        if not isinstance(self.state.get("orders", []), list):
            self.state["orders"] = []
        if not isinstance(self.state.get("processed_order_ids", []), list):
            self.state["processed_order_ids"] = []
        if not isinstance(self.state.get("processed_signal_ids", []), list):
            self.state["processed_signal_ids"] = []
        self.state["paper_only"] = True
        self.state["live_trading"] = False
        self.state["slippage_bps"] = self.slippage_bps
        self.state["stress_bps"] = self.stress_bps
        self.state["fee_bps"] = self.fee_bps

    def save_state(self) -> Dict[str, Any]:
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        self.state["paper_only"] = True
        self.state["live_trading"] = False
        self.state["slippage_bps"] = self.slippage_bps
        self.state["stress_bps"] = self.stress_bps
        self.state["fee_bps"] = self.fee_bps
        self.state_path.write_text(json.dumps(self.state, indent=2, sort_keys=True), encoding="utf-8")
        return self.state

    def log(self, message: str) -> None:
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        with self.log_path.open("a", encoding="utf-8") as fp:
            fp.write(message + "\n")

    def submit(self, signal: Dict[str, Any]) -> ExecutionDecision:
        """Mandatory gate: pass through RiskEngine first, then simulate order in paper mode."""
        signal_id = str(signal.get("signal_id") or signal.get("id") or "")
        if not signal_id:
            return ExecutionDecision(False, None, signal_id, None, None, None, 0.0, 0.0, self.slippage_bps, self.stress_bps, "missing signal_id", flags=["SIGNAL_ID"])

        # If risk engine kill switch is active, all new submissions are blocked.
        if self.risk_engine.state.get("kill_switch"):
            self.log(f"REJECT signal_id={signal_id} reason=kill_switch_active flags=KILL_SWITCH")
            return ExecutionDecision(False, None, signal_id, None, None, None, 0.0, 0.0, self.slippage_bps, self.stress_bps, "kill switch active", flags=["KILL_SWITCH"])

        # Duplicate execution prevention in simulator state.
        if signal_id in self.state.get("processed_signal_ids", []):
            self.log(f"REJECT signal_id={signal_id} reason=duplicate_signal flags=DUPLICATE_SIGNAL")
            return ExecutionDecision(False, None, signal_id, None, None, None, 0.0, 0.0, self.slippage_bps, self.stress_bps, "duplicate signal_id", flags=["DUPLICATE_SIGNAL"])

        # Maximum one open position.
        if self.state.get("open_position"):
            self.log(f"REJECT signal_id={signal_id} reason=max_position flags=MAX_POSITIONS")
            return ExecutionDecision(False, None, signal_id, None, None, None, 0.0, 0.0, self.slippage_bps, self.stress_bps, "maximum simultaneous positions reached", flags=["MAX_POSITIONS"])

        # Mandatory risk engine pre-trade gate. The optional risk_entry_price lets
        # a caller size from the expected slipped fill while execution still owns slippage.
        risk_signal = dict(signal)
        if signal.get("risk_entry_price") is not None:
            risk_signal["entry_price"] = float(signal["risk_entry_price"])
        risk_decision = self.risk_engine.evaluate(risk_signal)
        if not risk_decision.accepted:
            self.log(f"REJECT signal_id={signal_id} reason={risk_decision.reason} flags={','.join(risk_decision.flags)}")
            return ExecutionDecision(False, None, signal_id, None, None, None, 0.0, 0.0, self.slippage_bps, self.stress_bps, risk_decision.reason, flags=list(risk_decision.flags))

        # Reject if risk engine state says kill switch active after evaluate.
        if self.risk_engine.state.get("kill_switch"):
            self.log(f"REJECT signal_id={signal_id} reason=kill_switch_active flags=KILL_SWITCH")
            return ExecutionDecision(False, None, signal_id, None, None, None, 0.0, 0.0, self.slippage_bps, self.stress_bps, "kill switch active", flags=["KILL_SWITCH"])

        # Prepare market entry simulation.
        side = str(signal.get("side") or signal.get("direction") or "LONG").upper()
        entry_price = float(signal.get("entry_price", risk_decision.entry_price))
        if entry_price <= 0:
            return ExecutionDecision(False, None, signal_id, entry_price, None, None, 0.0, 0.0, self.slippage_bps, self.stress_bps, "invalid entry_price", flags=["ENTRY_INVALID"])
        stop_price = float(signal.get("stop_price", risk_decision.stop_price))
        target_price = float(signal.get("target_price", entry_price))
        if signal.get("target_price") is None and signal.get("target") is not None:
            target_price = float(signal.get("target"))

        # Optional target based on long/short direction.
        if side == "LONG" and target_price <= entry_price:
            target_price = entry_price + abs(entry_price - stop_price) * 1.5
        elif side == "SHORT" and target_price >= entry_price:
            target_price = entry_price - abs(entry_price - stop_price) * 1.5

        # Base slippage: 1 bp simulated slippage applied to market entry.
        if side == "LONG":
            adjusted_entry = entry_price * (1.0 + self.slippage_bps / 10000.0)
        elif side == "SHORT":
            adjusted_entry = entry_price * (1.0 - self.slippage_bps / 10000.0)
        else:
            adjusted_entry = entry_price

        # Simulated fee in notional terms with 1 bp fee applied.
        notional = abs(adjusted_entry * risk_decision.quantity)
        fees = notional * (self.fee_bps / 10000.0)

        order_id = str(uuid.uuid4())
        open_position = {
            "order_id": order_id,
            "signal_id": signal_id,
            "side": side,
            "entry": adjusted_entry,
            "entry_source": entry_price,
            "stop": stop_price,
            "target": target_price,
            "quantity": float(risk_decision.quantity),
            "fees": fees,
            "realized_pnl": 0.0,
            "exit_reason": None,
            "opened_at": datetime.now(timezone.utc).isoformat(),
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "status": "OPEN",
            "slippage_bps": self.slippage_bps,
            "stress_bps": self.stress_bps,
            "fee_bps": self.fee_bps,
            "stress_result": None,
        }

        self.state["open_position"] = open_position
        self.state["orders"].append(open_position)
        self.state["processed_order_ids"].append(order_id)
        self.state["processed_signal_ids"].append(signal_id)
        self.state["current_order_id"] = order_id
        self.save_state()

        self.log(
            f"ORDER_ACCEPTED order_id={order_id} signal_id={signal_id} side={side} "
            f"entry={adjusted_entry:.6f} stop={stop_price:.6f} target={target_price:.6f} "
            f"quantity={risk_decision.quantity:.6f} fee={fees:.6f} slippage_bps={self.slippage_bps}"
        )

        return ExecutionDecision(
            accepted=True,
            order_id=order_id,
            signal_id=signal_id,
            entry_price=adjusted_entry,
            stop_price=stop_price,
            target_price=target_price,
            quantity=risk_decision.quantity,
            fees=fees,
            slippage_bps=self.slippage_bps,
            stress_bps=self.stress_bps,
            reason="",
            open_position=open_position,
            flags=[],
        )

    def close_position(self, exit_reason: str = "STOP_LOSS", exit_price: Optional[float] = None, stress: bool = False) -> Dict[str, Any]:
        """Simulate an exit for the currently open paper position."""
        pos = self.state.get("open_position")
        if not pos:
            return {"accepted": False, "reason": "no open position"}

        side = pos["side"]
        entry = pos["entry"]
        stop = pos.get("stop")
        target = pos.get("target")
        quantity = pos.get("quantity")
        fees = pos.get("fees")

        if exit_reason == "STOP_LOSS":
            close_price = float(exit_price or stop)
        elif exit_reason == "TAKE_PROFIT":
            close_price = float(exit_price or target)
        else:
            close_price = float(exit_price or entry)

        # Simulate stress result when requested: 2 bps impact on the exit outcome.
        if stress:
            if side == "LONG":
                close_price = close_price * (1.0 - self.stress_bps / 10000.0)
            elif side == "SHORT":
                close_price = close_price * (1.0 + self.stress_bps / 10000.0)

        if side == "LONG":
            gross_pnl = (close_price - entry) * quantity
        elif side == "SHORT":
            gross_pnl = (entry - close_price) * quantity
        else:
            gross_pnl = 0.0

        # Deduct fees from realized PnL.
        realized_pnl = gross_pnl - fees
        pos["realized_pnl"] = realized_pnl
        pos["exit_reason"] = exit_reason
        pos["exit_price"] = close_price
        pos["exited_at"] = datetime.now(timezone.utc).isoformat()
        pos["status"] = "CLOSED"
        pos["stress_result"] = stress

        self.state["realized_pnl"] = float(self.state.get("realized_pnl", 0.0)) + realized_pnl
        self.state["open_position"] = None
        self.state["orders"][-1] = pos

        # Settle the accepted signal in the risk ledger exactly once.
        self.risk_engine.record_result(pos["signal_id"], realized_pnl)
        self.save_state()

        self.log(
            f"ORDER_EXIT order_id={pos['order_id']} signal_id={pos['signal_id']} side={side} "
            f"exit_reason={exit_reason} exit_price={close_price:.6f} realized_pnl={realized_pnl:.6f} fees={fees:.6f}"
        )
        return pos

    def restore_open_position(self) -> Optional[Dict[str, Any]]:
        """Safely restore any open simulated position from disk on restart."""
        pos = self.state.get("open_position")
        if pos and pos.get("status") == "OPEN":
            return pos
        return None

    def signal_already_processed(self, signal_id: str) -> bool:
        return signal_id in self.state.get("processed_signal_ids", [])

    def reset(self) -> None:
        self.state = {
            "open_position": None,
            "orders": [],
            "processed_order_ids": [],
            "processed_signal_ids": [],
            "current_order_id": None,
            "realized_pnl": 0.0,
            "paper_only": True,
            "live_trading": False,
            "slippage_bps": self.slippage_bps,
            "stress_bps": self.stress_bps,
            "fee_bps": self.fee_bps,
        }
        self.save_state()


if __name__ == "__main__":
    engine = RiskEngine(config=RiskConfig(), balance=10000.0)
    sim = ExecutionSimulator(risk_engine=engine, balance=10000.0)
    print("Execution Simulator V1 ready; PAPER_ONLY=True LIVE_TRADING=False; no broker submission code active.")