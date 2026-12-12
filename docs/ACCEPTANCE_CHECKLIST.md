# Production acceptance checklist

Record owner, execution date, evidence and result for each gate. These boxes are intentionally unchecked because target-VM tests were not executed in this delivery.

## Installation and data

- [ ] Pin/review approved container digests and resolve all dependencies; scan packages/images and review licenses.
- [ ] `docker compose config` succeeds without publishing expanded secrets; all required services and health ordering run on the VM.
- [ ] Full geography import completes with verified hashes and actual country/region/India-city/world-city counts; sample Bengaluru/Bangalore, Hyderabad, remote Indian locations and overseas cities.
- [ ] PostgreSQL migrations upgrade/downgrade on a disposable DB; do not downgrade production blindly.
- [ ] Runtime role cannot create schema objects, alter migration state or mutate audit history; it can complete normal app workflows.
- [ ] Legacy DB/routines/files are exported, mapped and reconciled by row count and file hash; unresolved exceptions documented.

## Security and privacy

- [ ] Original credential-like values and sessions are revoked/rotated; no original secrets are copied into the new deployment.
- [ ] HTTPS, allowed hosts, secure cookies, CSRF/origin behavior and reverse-proxy trust are tested under ordinary browser navigation.
- [ ] Admin/recruiter/viewer permissions, exports/downloads, session revocation, temporary passwords, MFA and host recovery are exercised.
- [ ] Real ClamAV scan, signature update, scanner outage and EICAR quarantine scenarios behave correctly; no infected content is searchable/downloadable.
- [ ] Parser resource limits and hostile/malformed documents are tested in the deployment container.
- [ ] Retention/basis policy, access scope, exports, archival/purge and backup retention are approved by the organization.
- [ ] Independent security and privacy review completed for the actual deployment and jurisdiction.

## Functional and operational

- [ ] Rerun all application tests against PostgreSQL and the delivered dependency versions; run PostgreSQL smoke/CI.
- [ ] Verify full-text/phrase/OR/negative search, exact skills, source/referral, zero-vs-unknown notice, salary units and date filtering with representative data.
- [ ] Test concurrent updates, duplicate uploads, multiple workers, crashed leases, import retries and actual row outcomes.
- [ ] Verify original-file SHA-256 and primary/version/date behavior, including old documents uploaded today.
- [ ] Execute actual Ollama structured/embedding/summary calls, inspect truncation effects, model license and coverage, and prove local-only routing.
- [ ] Test real user workflows in supported desktop/mobile browsers and review keyboard/accessibility behavior.
- [ ] Benchmark representative dataset sizes and concurrency; agree capacity, latency objectives and monitoring thresholds.
- [ ] Execute encrypted offsite backup and isolated restore, verify candidate/document hashes, and measure recovery time.
- [ ] Prove disk, heartbeat, queue, certificate, antivirus-signature and backup-age alerting.
- [ ] Approve rollback, support ownership, upgrade cadence and release sign-off.

Passing the local SQLite suite or viewing screenshots alone does not close these gates.
