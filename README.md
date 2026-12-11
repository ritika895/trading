# Ritika | Quantitative research and engineering

INDIQUANT is an independent research portfolio exploring market microstructure, portfolio construction, execution risk and strategy robustness. The repository contains original research code and historical experiments, not investment advice or a production trading service.

## Featured engineering work

**INDIQUANT V8** — local paper-research application with a React/TypeScript frontend and Python/SQLite backend. Existing fixture-based unit tests were run in an isolated copy on 2026-12-11: **23 passed**. Coverage includes risk gates, sizing, simulated fill handling, stale data, clock normalization, restart recovery and backtest calculations. This verifies specific software behavior, not trading profitability. Full implementation is not included in this public snapshot.

## Legacy development archive

[Gold ICT development archive](legacy-gold-ict/) groups the older scripts and phase notes by topic. Original content hashes are retained, with a [file map](legacy-gold-ict/FILE-MAP.tsv) documenting each original path. These are historical snapshots, not confirmed runnable or validated releases.

## Research projects

| Project | Focus |
| --- | --- |
| [Research 009](indiquant-research/INDIQUANT-Research-009/) | Portfolio model comparison, holdout limitations and statistical uncertainty |
| [Reliability V2](indiquant-research/INDIQUANT-Reliability-20261209/) | Causal quote replay, timestamp validation and forward-test gates |
| [SSPE quote pilot](indiquant-research/INDIQUANT-SSPE-Quote-Pilot-20261208/) | Exploratory quote analysis |
| [V9 execution overlay](indiquant-research/INDIQUANT-V9-Execution-Overlay/) | Execution-risk experiments |
| [Gap 010G](indiquant-research/INDIQUANT-V9-Gap-010G/) | Gap-risk and guard-engine research |
| [Research 010](indiquant-research/INDIQUANT-V9-Research-010/) | Replay, gap forensics, verification and dashboard |
| [Jarvis FX](indiquant-research/Jarvis_Forex_Research/) | Chronological forex research |
| [Jarvis Institutional V6](indiquant-research/Jarvis-Institutional-V6/) | Risk controls, paper-trade components, tests and mechanics results |
| [Gold Hermes](indiquant-research/Gold-Hermes/) | Earlier PAXG backtests, cost audits, walk-forward research and simulated execution tests |
| [Legacy Gold ICT prototype](indiquant-research/legacy-gold-ict.pine) | Earlier TradingView indicator |

## Market microstructure series

- [RAR-005D: Order-book identification](market-microstructure/RAR_005D_Order_Book_Identification/) — mechanical attribution versus latent intent.
- [RAR-005E: External anchors](market-microstructure/RAR_005E_External_Anchor_Study/) — event context and candidate clock alignment.
- [RAR-005F: Synchronized liquidity](market-microstructure/RAR_005F_Synchronized_Liquidity_Study/) — single-event liquidity response on gold-linked crypto.
- [RAR-005G: Multi-event replication](market-microstructure/RAR_005G_Multi_Event_Replication/) — five archived JOLTS releases with separate depth/volume measurements and missing-price sensitivity.

These are exploratory, not evidence of a validated latent-intent classifier or profitability. Public-source datasets are referenced but are not redistributed.

## Evidence and limitations

- Research 009 is exploratory: its historical holdout had been examined before, confidence intervals crossed zero, and gap losses exceeded intended risk.
- Reliability V2 used 1,497,435 historical quotes but produced only eight simulated trades. This is insufficient evidence for deployment.
- Quote simulations do not establish actual fills, market impact or live profitability.
- Results and verification files are preserved as research snapshots; the release does not claim fresh independent reproduction.
- Raw broker data, local credentials, private configurations and live execution components are omitted. Some scripts require locally supplied data or dependencies and are not standalone.
- [File inventory](indiquant-research/FILES.txt)

## Collaboration

Research questions, reproducibility feedback and methodological criticism are welcome. Begin with a narrowly scoped experiment and distinguish exploratory evidence from genuinely unseen-data validation.

Research only. No live-order execution is enabled by this public portfolio.
