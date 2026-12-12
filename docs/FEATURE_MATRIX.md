# Feature status and acceptance boundaries

**Implemented** means executable code and UI/API wiring exist. It does not mean every external dependency has been deployed or every production scenario has been certified.

| Capability | Delivery status | Important boundary |
|---|---|---|
| Neutral responsive UI | Implemented; Chromium render checks | Full normal-navigation browser E2E was blocked by sandbox policy, so deployment E2E remains open |
| Real PostgreSQL database | Schema, migrations, roles and Compose implemented | Local tests used SQLite test mode; actual PostgreSQL integration remains a release gate |
| Database authentication/admin | Implemented; tests for roles, MFA, passwords and revocation | One workspace; no self-service public signup, SSO or email reset delivery |
| Candidate full entry/edit | Implemented | Manual/CSV/API input; no promised full automatic structured-profile extraction |
| Resume versions/provenance | Implemented; version/date/hash/referral tests | No source-system file history available to migrate yet |
| Search and saved filters | Implemented; filter/permission tests | PostgreSQL lexical ranking and planner performance require target validation |
| India/global locations | Bundled starter + full import pipeline | Full dataset is not bundled or locally downloaded; production initializer requires it |
| AI request-to-filters | Implemented with rule fallback | Local model not run here; proposed filters must be reviewed |
| Semantic retrieval | Implemented, 768-dimension pgvector | Requires model downloads, PostgreSQL and completed embeddings; not locally end-to-end validated |
| Resume summary draft | Implemented with exact-evidence checks for listed skills | Free-text summary remains fallible and may omit content due to truncation |
| Notes/follow-ups | Implemented | In-app only; no email/SMS reminder transport |
| Jobs/applications/stages | Implemented; stage history tests | Manual workflows, not automatic hiring decisions or a full enterprise ATS integration suite |
| Pools/export | Implemented | CSV export limited to 10,000 results; viewers are not granted export/download privileges |
| Import preview and apply | Implemented; error/duplicate/blank-merge tests | Up to 1,000 CSV rows/batch; not an all-entity legacy migration tool |
| Analytics | Implemented from database records | Snapshot counts, not validated hiring predictions or cohort conversion analytics |
| Antivirus/isolated parser | Implemented; parser/mock-scan tests | Real ClamAV signature/runtime validation still needed |
| Audit/metrics | Implemented | Audit immutability is PostgreSQL enforcement; DB superuser can bypass; not a cryptographic ledger |
| Backup/restore/maintenance | Scripts and runbooks supplied | Encrypted backup and restore drill not executed in this environment |
| CI | PostgreSQL service workflow supplied | Not executed on GitHub Actions in this delivery |

## Deliberately not represented as complete

Mailbox ingestion, LinkedIn/job-board APIs, scraping, OAuth connectors, OCR, automatic candidate enrichment, multi-tenant isolation, SSO, advanced configurable permission policies, email notifications, high availability, disaster-recovery automation, multilingual fairness evaluation and legally certified retention/compliance are not implemented end to end.

The application is useful without AI: manual candidate entry, resume storage, structured search, workflow, administration and analytics do not require paid APIs. A source called LinkedIn or Email is provenance metadata, not permission to access that service or proof that a connector is installed.

## Analytics definitions

Candidate counts/distributions generally exclude archived candidates. Resume inventory/storage counts include retained documents, including those attached to archived profiles. Open-reminder counts are workspace-wide, not silently filtered by candidate archive state. Recruiter activity counts candidate creation in the recent window; it is not a performance score. The pipeline is current application-stage distribution, not stage-to-stage conversion by cohort. Search p95 uses up to the latest 10,000 observed search durations in the 30-day window; raw prompt/filter values are not stored as telemetry. Freshness uses declared resume/CV document dates with a configurable threshold; unknown is a separate category, not implicitly stale or fresh.
