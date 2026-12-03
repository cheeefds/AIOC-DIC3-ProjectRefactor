# Spec Delta: 004-Experiment

## Purpose
Specifies the metrics, baseline configurations, benchmark execution, and results tabulation following A-to-Z Stages Q~U.

## ADDED Requirements

### Requirement: Quantitative Evaluation Framework and Table II
The Experiment section SHALL define the 5 target metrics, compare the 3 evaluation modes over the 75-item benchmark, and provide Table II.

#### Scenario: Table II rendering
- **WHEN** Section IV is rendered
- **THEN** it contains Table II reporting Numerical Accuracy, Provenance Fidelity, Unsupported Claims, Abstention Accuracy, and Direct-Answer Rate across LLM-only, LLM + Raw Data, Deterministic Tools, and Proposed Agent
