## MODIFIED Requirements

### Requirement: Durable background jobs

Long PDFs SHALL be runnable as background jobs through
`POST /api/v1/translate/pdf/jobs`. A job SHALL expose status, progress, a
downloadable result and cancellation through `/api/v1/translate/pdf/jobs/{id}`,
`/result` and `DELETE`. Job metadata and results SHALL persist under the
PageGlyph home directory. An unfinished job found after a restart SHALL be
marked failed, never completed.

#### Scenario: resume after failure

- **WHEN** a job fails after some pages completed and is resumed
- **THEN** checkpointed pages are reused
- **AND** only unfinished pages are rendered and translated.

#### Scenario: browser disconnect

- **WHEN** the client closes the tab during a job
- **THEN** the job continues
- **AND** the result can be fetched by job ID.

#### Scenario: admission limit

- **WHEN** active plus queued jobs reach `pdf.job_max_active +
  pdf.job_max_queued`
- **THEN** a new job is rejected with 429 and `Retry-After`.

#### Scenario: delete a terminal job

- **WHEN** the client deletes a completed, failed or cancelled job
- **THEN** its metadata, source and result are removed.

#### Scenario: cancel a running job

- **WHEN** the client cancels a queued or running job
- **THEN** the cancellation signal is set
- **AND** the job ends as `cancelled`
- **AND** no result is served.

#### Scenario: restart after a crash

- **WHEN** the server starts and finds a job still marked running
- **THEN** that job is marked `failed` with an explicit restart reason.

#### Scenario: result not ready

- **WHEN** a result is requested before the job completes
- **THEN** the response is 409
- **AND** no partial PDF is returned.

#### Scenario: resume reuses checkpointed pages

- **WHEN** a failed job is resumed through `POST .../jobs/{id}/resume`
- **THEN** each completed page checkpointed under the job directory is reused
  without re-translating it
- **AND** only unfinished pages are rendered and translated.

#### Scenario: bounded store and retention

- **WHEN** the job store is operated
- **THEN** active and queued jobs are bounded
- **AND** a retention age is applied and a bounded number of recent jobs is kept.

#### Scenario: cancel races completion

- **WHEN** a cancel races with completion
- **THEN** the job ends as `cancelled`
- **AND** no result is published.
