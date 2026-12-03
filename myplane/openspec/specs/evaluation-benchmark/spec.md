# Evaluation Benchmark Specification

## Purpose
Defines the 75-question evaluation suite, multi-condition benchmark execution, and scoring metrics for trustworthiness and precision.

## Requirements

### Requirement: Fixed 75-Question Benchmark Suite
The system SHALL provide a standardized test suite consisting of exactly 75 curated questions covering five distinct categories: 15 trend queries, 15 station comparison queries, 15 AQI/pollutant interpretation queries, 15 direct-answer queries, and 15 data-limitation/unsupported queries. Ground truth for answerable questions SHALL be computed from the cleaned dataset independently of the agent's retrieval and analytics code.

#### Scenario: Running test suite execution
- **WHEN** the benchmark evaluation script is executed
- **THEN** all 75 benchmark items are loaded and evaluated against ground truth values derived from deterministic reference queries

### Requirement: Multi-Condition Comparative Evaluation
The system SHALL run the benchmark across four evaluation conditions: (1) LLM-only direct answering, (2) Deterministic Tools tabular output, (3) Tool-augmented Evidence Agent, and (4) LLM + Raw Data, an ablation in which the LLM receives the same retrieved records as condition (3) as a table, without derived statistics, a constrained prompt, or the Evidence Guard.

#### Scenario: Multi-condition benchmarking
- **WHEN** evaluation script runs in comparative mode
- **THEN** system logs responses and structured outputs across all four conditions for every test item

#### Scenario: Single-condition rerun
- **WHEN** only the LLM-only or the LLM + Raw Data condition is rerun
- **THEN** the saved answers of the other conditions are kept and all conditions are re-scored with the current rules

### Requirement: Quantitative Metric Assessment
The system SHALL compute quantitative metrics for all runs: Numerical Answer Accuracy, Provenance Fidelity, Unsupported-claim Rate, Limitation/Abstention Accuracy, and Direct-Answer Rate.

#### Scenario: Metric calculation and reporting
- **WHEN** all benchmark evaluations complete
- **THEN** system outputs a summary score report comparing all four conditions across the defined metrics and generates an error taxonomy breakdown

#### Scenario: Comparison means are credited only as means
- **WHEN** a comparison question is scored on each station's window mean
- **THEN** a mean counts only when the response presents it as a mean (after a mean label in the same sentence, or in a table column headed as a mean), so that an hourly reading that rounds to the mean is not credited

### Requirement: Direct-Answer Evaluation
Each direct-answer question SHALL carry a data-derived short answer (trend direction, hour of the peak or minimum, higher or lower station, AQI category, or dominant pollutant) and pre-defined synonym patterns. The system SHALL record whether the response's first sentence states the short answer (Direct-Answer Rate) and whether the response states it anywhere (answer present rate).

#### Scenario: Short answer stated after a list or table
- **WHEN** a response gives the short answer only in a table, bullet list, or later sentence
- **THEN** the item counts toward the answer present rate but not toward the Direct-Answer Rate
