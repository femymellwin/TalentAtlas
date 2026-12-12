# MySQL evaluation verification

Verification performed during the separate VM deployment preparation on 12 December 2026.

- Local isolated SQLite/API suite: 104 passed; includes legacy bcrypt verification and prefixed login/assets/cookie/redirect checks.
- Actual VM Python runtime: Python 3.10, dependencies from `requirements.txt`.
- Actual database: MySQL 5.7.43, disposable `talent_atlas_v1_test`; final full suite: **104 passed** in 161.69 seconds, with one upstream deprecation warning. The log is retained privately on the VM.
- MySQL initialization migrations through 0004 applied to the separate target database.
- Initial copy: 444 candidates (438 active, 6 archived), 405 active resume files with matching SHA-256, 2 users, 378 original notes plus 4 status-history notes, 1 reminder. One deleted resume's metadata is retained in the source archive.
- Twelve duplicate-email groups are preserved without merges. Zero dates and oversized skill descriptions are handled without overwriting source values.
- All original source table rows retained in target `legacy_source_rows`; the legacy source was read under a consistent snapshot.
- ClamAV localhost INSTREAM check returned `stream: OK` for harmless bytes. Actual imported documents remain quarantined until their scans succeed.
- Deployment completed after the administrator applied the scoped DML grant. Public HTTPS readiness/login/JavaScript/CSS routes return 200; protected candidate API returns 401; protected HTML redirects to the prefixed login. Secure HttpOnly cookies are scoped to `/talentatlas/`.
- The runtime account is denied SELECT access to the legacy database. Existing Apache and both new systemd services are active; the original PHP login returns 200.
- Imported documents: 400 scanned clean. Five resumes linked to archived candidates remain quarantined; restoring the candidate now requeues pending scans (verified on disposable MySQL). Text extraction: 386 ready, 11 unsupported legacy DOC, 2 need OCR, 1 failed after bounded retries. All original bytes remain stored; clean originals can still be downloaded when text extraction fails.
- GitHub MySQL validation passed on commit `2ccac30`. The subsequent archive-restore regression passed locally and on disposable MySQL (2 targeted checks); its next full CI run is separate from the original 104-test result.
- The computer-use browser host was unavailable, so a normal-browser visual/E2E check could not be completed. Public-origin HTTP checks and the isolated prefix tests passed. Real-user password-change/MFA interaction still needs user validation.

No claim is made that these tests establish a complete production audit. Full HTTPS browser account/password/MFA and document flows, restore testing, and final incremental reconciliation remain necessary before retiring the old application. Semantic vector search is PostgreSQL-only and is not enabled on MySQL. Optional AI has not been deployed.

External workstation verification: Zscaler intercepted requests to both TalentAtlas and the legacy login with HTTP 403, stating the Miscellaneous or Unknown category is not allowed. This was a network-filter response, not the Apache/FastAPI response. VM-origin HTTPS checks passed; browser access on that network requires the domain classification to be allowed.
