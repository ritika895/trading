INDIQUANT Reliability V2 - independent research
No live orders, no changes to production V8 or Adaptive 500.
Clock guard: 7 tests passed. Live probe: 900 closed bars, valid current quote mapping. No production deployment.
Historical quote replay: 1,497,435 quotes, 440 bars, 8 trades; insufficient statistical evidence. Simulated executable quote sides, not actual fills. Tick-count volume proxy and raw-broker time mapping; no market impact model.
Forward plan: Dec 9 12:45 IST through Dec 16 12:45 IST, 2026. 96 nonempty M15 bars warmup. Frozen source hashes and gate thresholds; all gates currently false. Seven days is an initial pilot, not proof.
Collector saves interval files and status atomically; explicitly logs empty intervals. It can backfill after sleep while broker history remains available. Restart via Resume-Forward.ps1 after reboot, no duplicate worker expected. No automatic boot task installed. First interval is not due until after its close plus one M15 safety lag.
Review forward_7day/status.json, frozen_gate.json, plan.json and eventual forward_report.json. Early daily reports are monitoring only; do not tune against them.
Production integration withheld until independent data and gates support it.