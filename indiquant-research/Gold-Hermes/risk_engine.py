import json
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple


PROJECT = Path(__file__).resolve().parent
REPORTS_DIR = PROJECT / "reports"
REPORTS_DIR.mkdir(exist_ok=True)

DEFAULT_STATE_FILE = PROJECT / "risk_engine_state.json"
DEFAULT_LOG_FILE = REPORTS_DIR / "risk_engine.log"


@dataclass
class RiskConfig:
    risk_per_trade: float = 0.005
    max_simultaneous_positions: int = 1
    daily_loss_limit: float = 0.015
    max_consecutive_losses: int = 3
    max_position_size: float = 100.0
    paper_only: bool = True
    live_trading: bool = False


@dataclass
class RiskDecision:
    accepted: bool
    reason: str
    signal_id: str
    side: str
    risk_amount: float
    quantity: float
    entry_price: float
    stop_price: float
    state: Dict[str, Any]
    flags: List[str]


class RiskEngine:
    """Isolated V1 risk gate for future paper/live evaluation only.

    No broker communication or order submission is included. This module is
    reusable and retains state on disk for restart-style restoration.
    """

    def __init__(
        self,
        config: Optional[RiskConfig] = None,
        balance: float = 10000.0,
        state_path: Optional[Path] = None,
        log_path: Optional[Path] = None,
    ) -> None:
        self.config = config or RiskConfig()
        self.balance = float(balance)
        self.state_path = Path(state_path or DEFAULT_STATE_FILE)
        self.log_path = Path(log_path or DEFAULT_LOG_FILE)
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        self.state = self._load_state()
        self.state.setdefault("balance", self.balance)
        self.state.setdefault("daily_pnl", 0.0)
        self.state.setdefault("open_positions", 0)
        self.state.setdefault("consecutive_losses", 0)
        self.state.setdefault("seen_signal_ids", [])
        self.state.setdefault("kill_switch", False)
        self.state.setdefault("paper_only", self.config.paper_only)
        self.state.setdefault("live_trading", self.config.live_trading)
        self.save_state()

    def _load_state(self) -> Dict[str, Any]:
        if not self.state_path.exists():
            return {
                "balance": self.balance,
                "daily_pnl": 0.0,
                "open_positions": 0,
                "consecutive_losses": 0,
                "seen_signal_ids": [],
                "kill_switch": False,
                "paper_only": self.config.paper_only,
                "live_trading": self.config.live_trading,
                "last_decision": None,
            }

        try:
            data = json.loads(self.state_path.read_text(encoding="utf-8"))
        except Exception:
            data = {}

        merged = {
            "balance": self.balance,
            "daily_pnl": 0.0,
            "open_positions": 0,
            "consecutive_losses": 0,
            "seen_signal_ids": [],
            "kill_switch": False,
            "paper_only": self.config.paper_only,
            "live_trading": self.config.live_trading,
            "last_decision": None,
        }
        merged.update(data)
        merged["balance"] = float(merged.get("balance", self.balance))
        merged["daily_pnl"] = float(merged.get("daily_pnl", 0.0))
        merged["open_positions"] = int(merged.get("open_positions", 0))
        merged["consecutive_losses"] = int(merged.get("consecutive_losses", 0))
        merged["seen_signal_ids"] = list(merged.get("seen_signal_ids", []))
        merged["kill_switch"] = bool(merged.get("kill_switch", False))
        merged["paper_only"] = bool(merged.get("paper_only", self.config.paper_only))
        merged["live_trading"] = bool(merged.get("live_trading", self.config.live_trading))
        return merged

    def save_state(self) -> Dict[str, Any]:
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        self.state["balance"] = float(self.state.get("balance", self.balance))
        self.state["daily_pnl"] = float(self.state.get("daily_pnl", 0.0))
        self.state["open_positions"] = int(self.state.get("open_positions", 0))
        self.state["consecutive_losses"] = int(self.state.get("consecutive_losses", 0))
        self.state["seen_signal_ids"] = list(self.state.get("seen_signal_ids", []))
        self.state["kill_switch"] = bool(self.state.get("kill_switch", False))
        self.state["paper_only"] = bool(self.state.get("paper_only", self.config.paper_only))
        self.state["live_trading"] = bool(self.state.get("live_trading", self.config.live_trading))
        self.state_path.write_text(json.dumps(self.state, indent=2, sort_keys=True), encoding="utf-8")
        return self.state

    def log(self, message: str) -> None:
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        with self.log_path.open("a", encoding="utf-8") as fp:
            fp.write(message + "\n")

    def evaluate(self, signal: Dict[str, Any]) -> RiskDecision:
        """Evaluate a candidate signal and return an accept/reject decision.

        The decision is journaled to the log file and persisted to the risk state file.
        """
        signal_id = str(signal.get("signal_id") or signal.get("id") or "")
        side = str(signal.get("side") or signal.get("direction") or "LONG").upper()
        entry_price = float(signal.get("entry_price") or 0.0)
        stop_price = signal.get("stop_price")

        flags: List[str] = []
        reasons: List[str] = []

        if self.state.get("kill_switch"):
            reasons.append("kill switch armed")
            flags.append("KILL_SWITCH")
            return self._reject(signal_id, side, entry_price, stop_price, reasons, flags, signal)

        if self.config.paper_only is not True:
            reasons.append("paper_only disabled")
            flags.append("PAPER_ONLY")
            return self._reject(signal_id, side, entry_price, stop_price, reasons, flags, signal)

        if self.config.live_trading is not False:
            reasons.append("live trading must remain disabled")
            flags.append("LIVE_TRADING")
            return self._reject(signal_id, side, entry_price, stop_price, reasons, flags, signal)

        if not signal_id:
            reasons.append("missing signal_id")
            flags.append("SIGNAL_ID")
            return self._reject(signal_id, side, entry_price, stop_price, reasons, flags, signal)

        if signal_id in self.state.get("seen_signal_ids", []):
            reasons.append("duplicate signal_id")
            flags.append("DUPLICATE_SIGNAL")
            return self._reject(signal_id, side, entry_price, stop_price, reasons, flags, signal)

        if self.state.get("open_positions", 0) >= self.config.max_simultaneous_positions:
            reasons.append("maximum simultaneous positions reached")
            flags.append("MAX_POSITIONS")
            return self._reject(signal_id, side, entry_price, stop_price, reasons, flags, signal)

        if self.state.get("consecutive_losses", 0) >= self.config.max_consecutive_losses:
            reasons.append("three consecutive losses reached")
            flags.append("CONSECUTIVE_LOSSES")
            return self._reject(signal_id, side, entry_price, stop_price, reasons, flags, signal)

        if self._daily_loss_breached():
            reasons.append("daily loss limit breached")
            flags.append("DAILY_LOSS_LIMIT")
            return self._reject(signal_id, side, entry_price, stop_price, reasons, flags, signal)

        if stop_price is None:
            reasons.append("missing stop_price")
            flags.append("STOP_MISSING")
            return self._reject(signal_id, side, entry_price, stop_price, reasons, flags, signal)

        try:
            stop_price = float(stop_price)
        except (TypeError, ValueError):
            reasons.append("invalid stop_price")
            flags.append("STOP_INVALID")
            return self._reject(signal_id, side, entry_price, stop_price, reasons, flags, signal)

        if stop_price <= 0 or entry_price <= 0:
            reasons.append("stop or entry must be positive")
            flags.append("STOP_INVALID")
            return self._reject(signal_id, side, entry_price, stop_price, reasons, flags, signal)

        # Enforce long vs short stop direction checks.
        if side == "LONG" and stop_price >= entry_price:
            reasons.append("long stop must be below entry")
            flags.append("STOP_DIRECTION")
            return self._reject(signal_id, side, entry_price, stop_price, reasons, flags, signal)

        if side == "SHORT" and stop_price <= entry_price:
            reasons.append("short stop must be above entry")
            flags.append("STOP_DIRECTION")
            return self._reject(signal_id, side, entry_price, stop_price, reasons, flags, signal)

        # Risk engine V1 position sizing: 0.5% risk per trade from balance.
        risk_amount = self.balance * self.config.risk_per_trade
        risk_distance = abs(entry_price - stop_price)
        if risk_distance <= 0:
            reasons.append("invalid price distance")
            flags.append("STOP_INVALID")
            return self._reject(signal_id, side, entry_price, stop_price, reasons, flags, signal)

        quantity = risk_amount / risk_distance
        if quantity <= 0:
            reasons.append("non-positive calculated size")
            flags.append("POSITION_SIZE")
            return self._reject(signal_id, side, entry_price, stop_price, reasons, flags, signal)

        if quantity > self.config.max_position_size:
            reasons.append(f"excessive size {quantity} > {self.config.max_position_size}")
            flags.append("MAX_SIZE")
            return self._reject(signal_id, side, entry_price, stop_price, reasons, flags, signal)

        # Accept.
        self.state["open_positions"] = int(self.state.get("open_positions", 0)) + 1
        self.state["seen_signal_ids"] = list(self.state.get("seen_signal_ids", []))
        self.state["seen_signal_ids"].append(signal_id)
        self.state["last_decision"] = {
            "accepted": True,
            "signal_id": signal_id,
            "side": side,
            "entry_price": entry_price,
            "stop_price": stop_price,
            "risk_amount": risk_amount,
            "quantity": quantity,
        }
        self.save_state()

        msg = (
            f"ACCEPT signal_id={signal_id} side={side} entry={entry_price} stop={stop_price} "
            f"quantity={quantity:.6f} risk_amount={risk_amount:.6f} reasons=[]"
        )
        self.log(msg)

        return RiskDecision(
            accepted=True,
            reason="",
            signal_id=signal_id,
            side=side,
            risk_amount=risk_amount,
            quantity=quantity,
            entry_price=entry_price,
            stop_price=stop_price,
            state=dict(self.state),
            flags=flags,
        )

    def _reject(
        self,
        signal_id: str,
        side: str,
        entry_price: float,
        stop_price: Optional[float],
        reasons: List[str],
        flags: List[str],
        signal: Dict[str, Any],
    ) -> RiskDecision:
        reason = "; ".join(reasons)
        self.state["last_decision"] = {
            "accepted": False,
            "signal_id": signal_id,
            "side": side,
            "entry_price": entry_price,
            "stop_price": stop_price,
            "reasons": reasons,
            "flags": flags,
        }
        self.save_state()
        msg = f"REJECT signal_id={signal_id} side={side} entry={entry_price} stop={stop_price} reason={reason} flags={','.join(flags)}"
        self.log(msg)
        safe_stop = 0.0
        if stop_price is not None:
            try:
                safe_stop = float(stop_price)
            except (TypeError, ValueError):
                safe_stop = 0.0

        return RiskDecision(
            accepted=False,
            reason=reason,
            signal_id=signal_id,
            side=side,
            risk_amount=0.0,
            quantity=0.0,
            entry_price=entry_price,
            stop_price=safe_stop,
            state=dict(self.state),
            flags=flags,
        )

    def _daily_loss_breached(self) -> bool:
        # Daily loss limit: 1.5% of balance; should be tested against positive and negative pnl.
        limit = self.balance * self.config.daily_loss_limit
        return self.state.get("daily_pnl", 0.0) <= -limit

    def record_result(self, signal_id: str, pnl: float) -> Dict[str, Any]:
        """Record an outcome for a previously accepted signal id.

        This updates daily PnL, consecutive losses, and open position counts while
        remaining strictly in the local persistent state file.
        """
        pnl = float(pnl)
        self.state["daily_pnl"] = float(self.state.get("daily_pnl", 0.0)) + pnl
        self.balance = float(self.state.get("balance", self.balance)) + pnl
        self.state["balance"] = self.balance
        if pnl < 0:
            self.state["consecutive_losses"] = int(self.state.get("consecutive_losses", 0)) + 1
        else:
            self.state["consecutive_losses"] = 0

        # Remove one position if this signal existed and is now settled.
        if signal_id in self.state.get("seen_signal_ids", []):
            # Keep signal id in history but remove the active position occupancy.
            self.state["open_positions"] = max(0, int(self.state.get("open_positions", 0)) - 1)

        if self.state.get("open_positions", 0) < 0:
            self.state["open_positions"] = 0

        if self.state.get("consecutive_losses", 0) >= self.config.max_consecutive_losses:
            self.log(f"PAUSE signal_id={signal_id} consecutive_losses={self.state['consecutive_losses']} reason=three_losses")

        self.save_state()
        return dict(self.state)

    def arm_kill_switch(self) -> None:
        self.state["kill_switch"] = True
        self.save_state()
        self.log("KILL_SWITCH armed")

    def disable_kill_switch(self) -> None:
        self.state["kill_switch"] = False
        self.save_state()
        self.log("KILL_SWITCH disabled")

    def reset_state(self) -> None:
        self.state = {
            "balance": self.balance,
            "daily_pnl": 0.0,
            "open_positions": 0,
            "consecutive_losses": 0,
            "seen_signal_ids": [],
            "kill_switch": False,
            "paper_only": self.config.paper_only,
            "live_trading": self.config.live_trading,
            "last_decision": None,
        }
        self.save_state()


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--balance", type=float, default=10000.0)
    parser.add_argument("--state", default=str(DEFAULT_STATE_FILE))
    parser.add_argument("--log", default=str(DEFAULT_LOG_FILE))
    args = parser.parse_args()

    engine = RiskEngine(balance=args.balance, state_path=Path(args.state), log_path=Path(args.log))
    print("Risk Engine V1 ready; PAPER_ONLY=True LIVE_TRADING=False; no broker submission path implemented.")