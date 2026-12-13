# Design: 004-Experiment Section

## 1. Structure
- **[Q] Quality & Quantity Metrics**: Numerical Accuracy, Provenance Fidelity, Unsupported-claim Rate, Abstention Accuracy, Direct-Answer Rate.
- **[R] Related Methods to Compare**: LLM-only, LLM + Raw Data (ablation: the agent's retrieved records, no analytics, constrained prompt or Evidence Guard), Deterministic Tools, Proposed Agent.
- **[S] Simulation Setup**: 75 curated Taiwan queries (15 trend, 15 comparison, 15 AQI interpretation, 15 direct-answer, 15 abstention); answerable queries spread over 60 distinct dates (January–October 2026) and all times of day.
- **[T] Tuning Parameters & Error Taxonomy**: Timestamp edge analysis, missing data, conflict detection.
- **[U] Useful Effectiveness Results**: Table II quantitative results: Proposed Agent 100% numerical accuracy (after manual review; 98.3% automatic), no fabricated readings, 99.9% provenance fidelity.
