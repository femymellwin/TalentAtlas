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
- The existing Apache service remains active. Backend and public browser workflow checks are pending the scoped runtime database grant and deployment completion.

No claim is made that these tests establish a complete production audit. Full HTTPS browser account/password/MFA and document flows, restore testing, and final incremental reconciliation remain necessary before retiring the old application. Semantic vector search is PostgreSQL-only and is not enabled on MySQL. Optional AI has not been deployed.
