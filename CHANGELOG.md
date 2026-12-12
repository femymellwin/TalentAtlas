## 2.2.0 Workspace UI

- HelpNivo-inspired navigation and styling with a talent-focused search dashboard.
- Compact candidate lists with availability and consistent profile styling.
- Global talent search and corrected prefixed candidate navigation.
- Removed the visible evaluation banner; data and authentication behavior are retained.
- Isolated local synthetic-data preview for future UI reviews.

## 2.1.0 MySQL evaluation

- Independent MySQL deployment, prefix-aware HTTPS UI, and isolated runtime services.
- One-time preservation importer with resume hash verification and full source-row archive.
- Legacy login hash compatibility, forced password change and administrator MFA.
- Preserve duplicate candidate identities, original status codes, zero dates and unconfirmed salary units.
- MySQL-safe timestamp precision, transaction isolation, identity locking, primary-resume uniqueness and throttling.
- MySQL integration and prefix-routing checks; no automatic legacy synchronization.

# Release 2.0.0

A fresh implementation replacing the supplied CodeIgniter application, not an in-place patch.

Database-backed identities, recruiter roles, TOTP, candidate lifecycle, immutable resume versions and provenance; PostgreSQL full-text/relational filters and optional local Ollama/pgvector; imports, jobs/pools/follow-ups, analytics and a neutral responsive interface. Includes deployment controls, migrations, maintenance/backup scripts, read-only legacy export, audit, tests and acceptance runbooks.

Local evidence: 100 tests passed on SQLite test mode; Chromium render checks passed. PostgreSQL, target images, antivirus, actual models, full geography and recovery remain deployment acceptance gates. See docs/VALIDATION.md.
