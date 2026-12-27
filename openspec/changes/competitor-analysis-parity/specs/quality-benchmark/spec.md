## ADDED Requirements

### Requirement: Competitor benchmark framework

PageGlyph SHALL maintain a structured benchmark framework for comparing
translation quality and performance against competitor products and OSS
projects including Torii, Koharu, and BallonsTranslator.

#### Scenario: benchmark evidence recording

- **WHEN** a competitor evaluation is completed
- **THEN** the results are recorded as structured evidence documents under `docs/`
- **AND** the evidence includes git SHA, runtime versions, and per-metric comparisons.

#### Scenario: license compatibility audit

- **WHEN** an evaluated OSS component uses a non-Apache-2.0 license
- **THEN** the framework records the license type and compatibility assessment
- **AND** GPL/AGPL components are flagged as architecture-reference only.
