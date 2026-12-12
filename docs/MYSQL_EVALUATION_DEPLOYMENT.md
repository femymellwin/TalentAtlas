# Separate MySQL evaluation deployment

This branch adapts the supplied TalentAtlas source for an independent MySQL deployment. The original PHP installation and its database remain authoritative until a separately reviewed cutover. This is an initial snapshot, not automatic synchronization.

## Layout

- Application working copy: `/mnt/data/talentatlas/app`
- Isolated Python runtime: `/mnt/data/talentatlas/venv`
- Private environment: `/mnt/data/talentatlas/.env` (never commit)
- Target database: `talent_atlas_v1`
- Disposable integration database: `talent_atlas_v1_test`
- Runtime account: `talent_atlas_v1`, scoped to the new database and VM client address
- Planned public route: `https://leadoerp.com/talentatlas/`
- Backend: loopback port 8010; existing Apache terminates HTTPS and proxies the prefix
- Scanner: localhost port 3310; signatures on the data disk
- Application and worker: separate systemd services, restricted filesystem access, no access to `/var/www`

The original Docker/PostgreSQL deployment files and historical handover documents remain available for reference. Do not run the original Compose stack on the legacy VM: it uses a different database design and can compete for HTTP ports/resources. Use the new systemd/Apache files in `deploy/` for this evaluation.

## Data preservation

The one-time importer reads a consistent source JSON export plus original local resume bytes. It refuses a populated target candidate/user database. Candidate IDs/codes, account IDs and compatible password hashes are preserved. Existing user sessions are not copied. Users must change passwords and administrators enroll MFA on the new application.

All original source rows are retained in `legacy_source_rows` in the new database, including deleted resume metadata, original salary values/units, exact lookup values and timestamps. This archive is for operator reconciliation, not a new application API. The private source snapshot remains on the server as well. These contain personal information and must not enter GitHub.

Active resume bytes are COPIED into the new database after SHA-256 verification; original files remain in their existing location. A previously deleted resume has only its source metadata preserved; the importer does not recreate nonexistent bytes. Archive candidate records remain archived. No historical duplicate identities are merged. Duplicate emails remain separate records; new identity claims are serialized with a database lock row. Long legacy skill descriptions stay visible in original details and remain searchable, without forcing an oversized skill label into the new normalized lookup.

Legacy zero dates become unknown dates in the new UI, with original values retained. Legacy status codes remain selectable. Unconfirmed salary units are not invented: original CTC values are visible separately. Notes retain original categories as a prefix, and status-history rows are also displayed as notes. All source fields remain in the archive. Nonempty source client/submission tables cause the current importer to stop rather than silently omit their mapping.

The importer queues antivirus scanning and extraction. Downloads remain quarantined until scanning succeeds. Files attached to archived candidates are retained without processing; restoring a candidate requeues pending scans. Legacy binary DOC files may scan successfully but require manual conversion for text extraction. MySQL uses bounded parameterized keyword matching rather than PostgreSQL ranking; pgvector semantic search is unavailable on MySQL. AI is disabled by default. Geography is explicitly reduced for this evaluation; the UI labels its coverage.

## Runtime access and launch

The supplied source account can create databases/users but does not have GRANT OPTION. A MySQL administrator applied `deploy/grant-runtime-access.sql` for this deployment. Reprovisioned installations need that scoped grant once. No administrator password is stored in the application. The on-VM bridge reads the existing config only for initialization/import/disposable tests, passes credentials in process memory, and never serves HTTP with that connection.

After the grant, run as the VM operator:

```sh
cd /mnt/data/talentatlas/app
bash deploy/finish-vm-deployment.sh
```

It checks runtime DB access and backend readiness before changing Apache, validates configuration before a graceful reload, and preserves the original virtual-host file. Then verify HTTPS login, forced password change, MFA, candidate search, resume downloads, upload/scanning, imports, notes and reminders. Use the old application URL for existing work until evaluation is signed off.

## Cutover

There is no dual write and no scheduled synchronization. Do not rerun the one-time importer against the populated database. Track TalentAtlas evaluation edits. Before cutover, take another backup, agree a legacy write freeze, build an ID-based incremental reconciliation that does not overwrite independent changes, reconcile entity counts and every file hash, and verify account/document workflows. Decommissioning the old application requires a separate decision. Simply switching URLs would lose visibility of changes made after the initial snapshot.

## Verification and recovery

Test output and reconciliation counts remain private on the VM. Unit/API tests run both with isolated SQLite fixtures and a disposable MySQL database; actual MySQL tests are the relevant backend check. No test uses the live legacy or TalentAtlas candidate database. Backup restore rehearsal, full normal-browser E2E and cutover reconciliation remain separate release gates.

The prior SafeHarbor backup remains outside the web root. A backup on the same VM is not an off-host recovery copy. The new database is independent: restore it only into a new empty database first. Original historical PostgreSQL backup scripts are not MySQL backup scripts. Before evaluation changes become authoritative, establish and restore-test a MySQL backup of the new database as well.

MySQL dialect references used during the port: https://docs.sqlalchemy.org/en/20/dialects/mysql.html
