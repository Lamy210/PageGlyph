## MODIFIED Requirements

### Requirement: Batch translation with context

Groups from one image SHALL be translated in one batch, in reading order, and
the model SHALL return the same number of segments. When
`translate.segment_ids` is enabled, structured providers SHALL receive stable
segment IDs and SHALL return the same IDs in the same order. Missing, duplicate,
unknown, reordered or empty segments SHALL be rejected and retried per segment,
never cached. The default positional contract SHALL validate count and
non-empty output.

#### Scenario: batch count mismatch

- **WHEN** a model returns the wrong number of segments
- **THEN** the pipeline retries each segment individually
- **AND** never silently shifts translations between boxes.
- **AND** an over-long response is never truncated to fit the request.

#### Scenario: segment ID mismatch

- **WHEN** a structured batch response has missing, duplicate, unknown or
  reordered IDs, or an empty translation
- **THEN** the batch is rejected
- **AND** each segment is retried individually
- **AND** no pair from the rejected batch is cached.

#### Scenario: segment-ID mode is opt-in

- **WHEN** `translate.segment_ids` is not enabled
- **THEN** the default positional contract is used
- **AND** segment-ID mode remains opt-in because it measurably costs output
  tokens on Hy-MT3.
