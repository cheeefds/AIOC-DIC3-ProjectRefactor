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
The system SHALL run the benchmark across three evaluation conditions: (1) LLM-only direct answering, (2) Deterministic Tools tabular output, and (3) Tool-augmented Evidence Agent.

#### Scenario: Multi-condition benchmarking
- **WHEN** evaluation script runs in comparative mode
- **THEN** system logs responses and structured outputs across all three conditions for every test item

### Requirement: Quantitative Metric Assessment
The system SHALL compute quantitative metrics for all runs: Numerical Answer Accuracy, Provenance Fidelity, Unsupported-claim Rate, Limitation/Abstention Accuracy, and Direct-Answer Rate.

#### Scenario: Metric calculation and reporting
- **WHEN** all benchmark evaluations complete
- **THEN** system outputs a summary score report comparing all three conditions across the defined metrics and generates an error taxonomy breakdown

### Requirement: Direct-Answer Evaluation
Each direct-answer question SHALL carry a data-derived short answer (trend direction, hour of the peak or minimum, higher or lower station, AQI category, or dominant pollutant) and pre-defined synonym patterns. The system SHALL record whether the response's first sentence states the short answer (Direct-Answer Rate) and whether the response states it anywhere (answer present rate).

#### Scenario: Short answer stated after a list or table
- **WHEN** a response gives the short answer only in a table, bullet list, or later sentence
- **THEN** the item counts toward the answer present rate but not toward the Direct-Answer Rate
