# Original application: code and migration audit

## Scope and evidence

Reviewed inputs: `ResumeSearchEngineV1.zip` and the separately supplied `database.php`. The archive contains 784 files totaling 2,159,006 uncompressed bytes. Its SHA-256 is `0e19cb4abcdd2359372a9bfa29f4fbecb16fbd5b08be783bac38532ba8f22083`. A generated path/size/hash inventory is included as `LEGACY_INVENTORY.json`; original secrets, sessions and font files are deliberately not redistributed.

The review examined the application controllers, models, libraries, configuration, views, routing, dependency declaration and relevant framework bootstrapping. Bundled CodeIgniter framework files were inventoried, not represented as an exhaustive line-by-line third-party security audit. Findings are static-source observations, not a penetration test of the running old VM. No connection was made to the old database, OAuth accounts or storage endpoints.

The supplied archive has CodeIgniter 3.1.8 (`system/core/CodeIgniter.php`, CI_VERSION declaration). The database configuration selects `mysqli`. No SQL dump, migrations, stored-procedure definitions, populated reference tables or original resume archive was supplied. Therefore the old database schema, constraints, production counts and stored-procedure behavior cannot be verified from this delivery.

## What the original already did

This was more than an empty screen: database login, candidate create/update/search, resume upload and primary selection, notes, reminders, submissions, a dashboard and CSV/ZIP intake are represented in the source. `User_model.php` uses an active-user database query and `password_verify`; it would be inaccurate to describe that code as plaintext password authentication. `Candidate_model.php` uses bound query parameters in its search path and MySQL FULLTEXT; no blanket SQL-injection claim is made merely because it is PHP.

## Findings

| Priority | Evidence in supplied source | Consequence / required action |
|---|---|---|
| Critical operational exposure | `application/config/resume_engine.php` contains OAuth credential-like values; separately uploaded `database.php` has credential-like material in a password comment | Treat as exposed until proven inactive; revoke/rotate at the provider/database. Do not copy these values into the new build. Validity was not tested. |
| High | 505 files under `application/cache/sessions` were packaged | Potential session/user-context exposure. Revoke sessions, remove cached sessions from distributable archives and investigate access to prior copies. |
| High | `application/config/config.php` sets CSRF protection to FALSE; its later encryption-key assignment is empty; `index.php` falls back to development | Requires hardened deployment configuration and request protections. An empty encryption key does not by itself prove every session is unencrypted or compromised. |
| High | `MY_Controller.php` gates login, not granular roles; `Auth_lib.php` caches the user in the session | No evidenced admin/recruiter/viewer separation in these paths. A disabled account is not visibly reloaded from the DB on every authenticated request. |
| High reliability / migration | `Candidate_model.php` invokes stored procedures whose definitions are absent | Cannot reconstruct all insert/update/delete semantics or guarantee data preservation without schema and routine export. |
| High import integrity | `Import.php` assigns newly created location rows to India and flattens ZIP member names; identity matching combines email/phone conditions | Overseas locations can be mislabeled; duplicate filenames can collide; blank or conflicting identifiers require careful reconciliation. |
| High upload hardening | Old upload/import paths do not evidence the new build's archive expansion/entry bounds, malware quarantine and isolated parser controls | Do not infer a live exploit, but do not accept untrusted resumes at scale without these controls. |
| Medium dependency / storage | Composer declares Google API client 2.2.4, but a lockfile/vendor tree is absent; `Storage_lib.php` loads Google dependencies even for local operation | The upload path is not reproducible from the archive alone; local mode can still fail due to missing dependencies. |
| Medium storage semantics | `Storage_lib.php` has local storage below `FCPATH`, remote-storage branches and failure handling; GCS configuration is not a complete implemented backend | Public reachability depends on actual webserver rules and was not verified. Remote writes and database writes can diverge; failed deletes may be hidden. |
| Medium source completeness | `application/views/candidates/view.php` physically ends inside the rejected-option markup | The supplied candidate page is truncated. This establishes incomplete markup, not necessarily a PHP parse error because the tail is outside PHP. |
| Medium search / metrics | Search uses a fixed 200-result cap, limited explicit filters and no complete pagination/count/relevance workflow; notice logic treats zero/unknown poorly | Difficult to explain whether results are complete or truly available immediately. Existing dashboard counts also need archived/deleted-record scope definitions. |
| Medium deployment | Base URL derived from host input; cookie security settings disabled in general config; utf8 rather than utf8mb4; save_queries enabled in supplied DB configuration | Review host validation, HTTPS/session settings, text fidelity and debug/query retention. CodeIgniter's actual session-cookie behavior must be checked separately from generic cookie settings. |

Configuration line references in the separate upload: DB driver/connection settings 76-95; disabled connection encryption 91; query saving 95. In the archive: `config.php` CSRF setting near 456, encryption key near 332, and session save path near 388. Line numbers are tied to the supplied version, not future edits.

## Workflow-by-workflow replacement

Authentication moves to database-backed random sessions with password hashing, role checks, CSRF/origin enforcement, session revocation and optional/required administrator TOTP. Candidate writes become validated ORM transactions with optimistic version checks. Resume originals and metadata share PostgreSQL transactions instead of split filesystem/cloud writes. Search uses relational filters and PostgreSQL full-text indexes, with optional vector retrieval. CSV intake becomes preview-first and preserves blank-vs-zero distinctions; ambiguous identity matches are blocked rather than guessed.

Notes, reminders and submissions are retained conceptually, with submissions expanded into jobs, applications and stage history. Counts are now given explicit scopes, not presented as universal recruitment conversion metrics. Source and referral metadata exist both on the candidate and on individual resume versions.

## Migration risk register

The highest unknown is the missing database. A database connection file is not a data backup. Do not recreate tables by guessing from stored-procedure calls and immediately load production records. Obtain the schema, routines, lookup values, row counts and actual resume bytes. Reconcile orphaned files, duplicate candidates, primary flags, source history, old country assignments and timestamp zones. Old users should receive newly issued credentials after role mapping; cached sessions must not migrate.

The included CSV importer migrates candidate rows and explicitly mapped attachments. It does **not** automatically migrate every old note, reminder, submission, user or historical resume timestamp. A read-only inventory/export helper is provided, but live MySQL behavior and complete old-to-new reconciliation remain untested. See `MIGRATION.md` for the required sequence.

## Review limitations

No old production execution, database inspection, OAuth token verification, malware scan, network access test, penetration test or full vendor-code audit was performed. The evidence supports the risks above; it does not establish whether historical exploitation occurred. Original credential-like strings are intentionally omitted from this report.
