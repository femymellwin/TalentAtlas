# Legacy MySQL migration plan

## What is and is not available

The old source archive and connection configuration were supplied. The actual MySQL schema/data, routine definitions, resume files and production counts were not. This build therefore supplies a **read-only export helper, field mappings and a tested candidate-intake path**, not a proven full migration of the unknown database.

Retain the old installation read-only until reconciliation and business sign-off. Rotate exposed credentials before creating an export account. Do not upload active passwords, OAuth refresh tokens, cached sessions or an unredacted production dump to public repositories.

## Read-only inventory and export

Use a dedicated least-privilege MySQL account. Install the optional helper dependency in an isolated environment:

```bash
python3 -m venv .venv-migration
. .venv-migration/bin/activate
python -m pip install -r requirements-migration.txt
python scripts/export_legacy.py --host legacy-db.example.com --database resume_engine_v1 --user migration_reader --ssl-ca /secure/ca.pem --output /secure/atlas-legacy-inventory
```

Add `--export-data` to export all base-table rows. The password is entered interactively, not placed in command history. A local SSH tunnel can use the explicit `--allow-insecure-local` option instead of TLS; do not use it for an untrusted network.

The helper issues read-only SELECT/SHOW operations and a consistent-snapshot transaction, writes table DDL, routine metadata/definitions where permitted, JSONL data, row counts and checksums. NULL values and typed decimal/date/binary values are preserved. Files are private by default. Non-InnoDB tables are flagged because consistent-snapshot guarantees differ. Errors leave a manifest marked incomplete. The helper was syntax checked but was not connected to a real MySQL server in this delivery. Use the database operator's normal backup tooling as an independent source of truth, especially for triggers/events and full routine privileges; this helper is not a substitute for a complete backup.

Collect original resume bytes separately, including files referenced by local/Google Drive storage IDs. Listing a storage ID is not proof the file still exists. Obtain database/server timezone settings and any import conventions used for phone numbers, currency/lakhs and location IDs.

## Mapping and reconciliation

| Legacy concept | New destination / handling |
|---|---|
| User/account | Create a new DB account, assign an explicit role and issue a forced-change password; do not migrate session files |
| Candidate ID/code | Preserve original identifier in a mapping table during a bespoke migration; new UI IDs are TA-prefixed |
| Full name/contact/summary | Candidate fields after normalization; blank email becomes NULL; no match on blank contact |
| `total_experience_years` | `experience_years` |
| `notice_period_days` | `notice_days`; numeric zero is retained, unknown remains NULL |
| `skills_text` / skills | Canonical skills and aliases; exact membership is separate from full resume text |
| `summary_text` | Candidate summary |
| `current_ctc` / `expected_ctc` | Salary fields only after explicit currency/period and lakh-vs-absolute-unit reconciliation |
| `current_location_id`, status IDs | Resolve using original lookup tables; intake rejects unmapped IDs rather than assuming equivalence |
| Current/preferred locations | Resolve country, state and city; correct old India-default errors through review |
| Resume files | Actual bytes + hash + declared document date; preserve true historical upload dates only with a dedicated migration, not by misusing the document date |
| Primary/history | Reconcile one primary per candidate and all distinct versions before cutover |
| Notes/reminders/submissions | Map authors, timestamps and entities; direct candidate CSV import does not migrate these tables |
| Provenance | Record known source/referral values; unknown stays unknown rather than inventing LinkedIn/referral labels |

`legacy_mappings` is available for a custom all-entity loader. The general intake importer accepts some legacy column aliases but does not populate every old-ID mapping or preserve every historical event timestamp automatically.

## Candidate CSV/ZIP intake

Download the template from Resume Intake or use `examples/candidates-template.csv`. Use UTF-8 CSV, a maximum of 1,000 rows and 5 MiB; optional resume ZIP is capped at 50 MiB with bounded entries/expansion. Every referenced filename must be a unique safe basename in the ZIP. Individual resumes are limited to 10 MiB and are scanned before extraction/download.

Use ISO2 country codes and recognizable state/city names. Skills use `|` or commas; preferred locations can be `IN:Bengaluru|AE:Dubai`. A resume document date requires an attached `resume_filename`; it cannot silently set profile freshness without a document. Add unknown sources/locations first. Numeric legacy IDs are not new-system IDs.

Preview before applying. Fix every blocking row error; ambiguous email/phone matches are not auto-merged. Create-only mode skips an existing identity; merge mode preserves existing values when incoming fields are blank and preserves numeric zero. A blank CSV value is not a deletion command. The preview is a point-in-time check, not a reservation: concurrent edits or duplicates within the same batch may change final per-row outcomes. Inspect committed results, not only preview totals. Failed rows are reported; successful rows are separate transactions, not an all-or-nothing batch.

## Cutover acceptance

Build a dry-run staging copy. Reconcile totals by entity, candidate identity, file hash, historical version, primary flag, source and location. Sample every common old document type and each storage backend. Compare empty/zero fields and date zones. Confirm searchable text and viewer restrictions. Record exceptions explicitly.

Plan a final write freeze, repeat the export/reconciliation, create new accounts, switch users, and retain a secured rollback copy for the approved retention interval. Do not claim migration completion until the actual old database and files have passed reconciliation. The source-only audit cannot provide those counts.
