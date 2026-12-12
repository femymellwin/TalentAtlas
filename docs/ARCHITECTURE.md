# Architecture and data model

## Deployment boundary

Talent Atlas is a modular monolith with a separate worker, for one organization/workspace per installation. It is not a multi-tenant SaaS security boundary. Deploy separate instances/databases for unrelated customers until tested tenant isolation is deliberately added.

Caddy terminates HTTPS and forwards only to the app's private container port. FastAPI serves both JSON endpoints and a Jinja/vanilla-JavaScript UI; local assets mean there is no frontend CDN or node build step. SQLAlchemy uses synchronous database access. Alembic owns schema evolution. The worker claims database work items, scans files, extracts text in a constrained subprocess, applies import rows and requests local embeddings. PostgreSQL is the system of record; there is no independent queue datastore.

Compose creates three DB roles: bootstrap superuser (`atlas_root`), schema owner (`atlas_owner`) and runtime (`atlas_app`). The owner runs migrations; runtime has data privileges but no schema-creation permission and cannot mutate audit history or migration state. These role grants and the PostgreSQL audit trigger need execution against the actual server before release.

## 29 application tables

| Group | Tables | Purpose |
|---|---|---|
| Identity | users, login_sessions, rate_buckets | Hashed passwords, roles, MFA state, hashed session tokens and login throttling |
| Configuration | workspace_settings, countries, regions, cities, sources, skills | Business settings, location hierarchy, source taxonomy and canonical skill aliases |
| Candidate | candidates, candidate_skills, candidate_locations | Profile, current/preferred locations and exact skill membership |
| Documents | resumes, candidate_embeddings | Original BYTEA bytes, immutable versions, provenance, text, summary draft and 768-dimensional profile vector |
| Recruiter work | notes, reminders, pools, pool_members, saved_searches | Context, follow-ups, reusable groups and private filter definitions |
| Hiring workflow | jobs, applications, application_events | Job requirements, candidate stage and transition history |
| Intake | import_batches, import_rows | Validated preview, uploaded payloads, per-row status and committed outcomes |
| Operations | work_items, worker_heartbeats, audit_events, search_events, legacy_mappings | Retriable tasks, health, audit, limited telemetry and migration identity mapping |

Alembic additionally creates `alembic_version`. `schema.postgresql.sql` is an offline-generated reference, not evidence of server execution. Application values use bound parameters. PostgreSQL `tsvector` plus GIN handles keyword retrieval; trigram indexes support common text lookups; pgvector stores profile embeddings with an HNSW index. Structured criteria are applied to vector retrieval as filters, not left to model discretion.

## Candidate and document semantics

A candidate has a stable `TA-000001`-style identifier and an optimistic `row_version`. Duplicate email is constrained; blank email is NULL, not a shared identity. Phone can legitimately be shared and is not globally unique. Multiple identity matches require manual review. Profile edits do not replace original resume versions.

Every document has a version, SHA-256, filename, detected type, size, document category, user-recorded document date, upload timestamp/uploader, source/referral fields, scan state and parse state. Content is immutable. Uploading identical bytes for the same candidate returns the existing version rather than creating false history. At most one primary resume is enforced. All versions remain visible; the primary ready resume contributes text to the candidate search document.

`created_at` on the candidate means profile creation. Candidate `updated_at` means a profile/related search-document update. Resume `created_at` means upload. Resume `document_date` is the declared date of the underlying document, not inferred from upload. Candidate `resume_updated_date` aggregates known resume/CV document dates. Unknown dates stay unknown; adding a cover letter does not make the resume fresh. Aggregate document dates can differ from the selected primary version; review the timeline when it matters. Upload-related counts can include non-resume document categories; filter the category when interpreting them.

UTC is used for stored timestamps; document dates are dates without a timezone. UI timestamps use the browser's locale/timezone. Search date-range boundaries are UTC. Salary amounts require an explicit ISO-style currency code and annual/monthly/hourly period; there is no exchange-rate or lakh conversion engine.

## Background processing

The worker uses row locking and `SKIP LOCKED` on PostgreSQL, a lease, retry attempts and backoff. Parsing is separate from the web request. Failed jobs remain visible; administrators can review/retry. A stale worker heartbeat and growing pending/failed work are operational alerts, not invisible success. Document bytes and queue records commit together.

ClamAV scans before extraction and download eligibility. Unavailable or rejected scans fail closed when the default production setting is retained. PDF/DOCX/TXT extraction is limited by byte/page/text and subprocess resource bounds. No external macro execution or Office conversion is used. Legacy `.doc` can be retained as an original but does not have a dependable text extractor in this build. Image-only PDFs require a future explicitly reviewed OCR path.

Embeddings record the model and source-document hash; edits invalidate stale vectors, and the worker rechecks state after model inference before publishing. Work items are idempotent where appropriate, but at-least-once processing and concurrent operations still require PostgreSQL stress testing.

## Scale and recovery tradeoffs

Storing original files in PostgreSQL satisfies the database-centric requirement and simplifies relational backup consistency. It increases WAL, backup duration and database size. This is a deliberate tradeoff, not a claim that BYTEA is ideal for unlimited documents. At larger volumes, benchmark representative workloads before changing storage; an authenticated private object store would require a new durability/transaction design.

The default deployment is a single VM, not an HA cluster. Disk encryption, encrypted offsite backups, tested restoration, volume capacity alerts and VM patching belong to the operator. Recovery time and recovery point objectives must be selected and proven with actual data; no throughput, million-record capacity or SLA has been benchmarked here.

## References

PostgreSQL full-text indexing: https://www.postgresql.org/docs/17/textsearch-indexes.html

pgvector storage/index behavior: https://github.com/pgvector/pgvector

Ollama local-only configuration: https://docs.ollama.com/faq
