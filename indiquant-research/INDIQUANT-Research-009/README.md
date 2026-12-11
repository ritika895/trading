# Research 009 | INDIQUANT V9 laboratory
Historical experiment only; no live orders, no existing source modifications.
A is a reimplemented all-model shared portfolio control, not exact V8 runtime parity.
B (Acceptance + Rotation) passes this exploratory historical screen; C/D fail. Keep C/D as research variants, not deployment choices.
Holdout was already examined in earlier research. No claim of independent confirmation. Paired daily differences have intervals crossing zero.
The report includes an approximate block-bootstrap CI; no multiple-testing adjustment.
Execution uses lagged spread proxies and next open, not executable quote fills. Worst B holdout trade was -4.343R: gaps invalidate any guarantee of capped realized risk.
Important: verify actual quoted spread, fill slippage, marked-equity drawdown and gap losses in a new, independently frozen paper-only comparison before further deployment.
Next experiment: A/B on fresh data after this study's freeze; leave existing Shadow Forward Study 007 intact. Use paired daily net P&L, risk-normalized expectancy, realized and marked equity drawdown, tail loss, sample size, and out-of-sample confidence bounds. Do not reuse this holdout to optimize thresholds.
Files: research009.py, report.json, trades.csv, dashboard.html, verify009.py, verification.json.
Reproduce: python research009.py ; python verify009.py