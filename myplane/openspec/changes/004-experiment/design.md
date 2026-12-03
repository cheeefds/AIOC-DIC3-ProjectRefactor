# Design: 004-Experiment Section

## 1. Structure
- **[Q] Quality & Quantity Metrics**: Numerical Accuracy, Provenance Fidelity, Unsupported-claim Rate, Abstention Accuracy, Direct-Answer Rate.
- **[R] Related Methods to Compare**: LLM-only, LLM + Raw Data (ablation: the agent's retrieved records, no analytics, constrained prompt or Evidence Guard), Deterministic Tools, Proposed Agent.
- **[S] Simulation Setup**: 75 curated Taiwan queries (15 trend, 15 comparison, 15 AQI interpretation, 15 direct-answer, 15 abstention).
- **[T] Tuning Parameters & Error Taxonomy**: Timestamp edge analysis, missing data, conflict detection.
- **[U] Useful Effectiveness Results**: Table II quantitative results proving zero hallucination and 100% provenance fidelity.
