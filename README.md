# TalentAtlas — separate MySQL evaluation

This branch adds a separate MySQL-backed deployment alongside the legacy PHP application. Start with [the MySQL deployment and preservation notes](docs/MYSQL_EVALUATION_DEPLOYMENT.md) and [current validation evidence](docs/MYSQL_VALIDATION.md). The original application and database remain running; the new database receives an initial verified copy. Changes do not synchronize automatically.

The VM deployment uses systemd, localhost Uvicorn, Apache HTTPS under `/talentatlas/`, a scoped MySQL account and local malware scanning. Existing account hashes are verified for first sign-in, followed by a password change and administrator MFA. PostgreSQL-specific semantic search is unavailable on MySQL.

No production database dump, resume file, session, environment secret or credentials belong in this repository. The instructions below describe the original PostgreSQL edition and are retained as historical/reference material; use the MySQL deployment notes for this branch.

---

# Talent Atlas
## A database-backed recruitment workspace

**Version 2.0.0 | Delivery review: 15 October 2026**

A replacement for the supplied CodeIgniter resume engine: candidate search, versioned resumes, recruiter workflows, administration, analytics and optional local AI. The interface uses a neutral graphite, sage and warm-white palette, with responsive candidate cards, dense search filters and a version-aware profile workspace.

**This is implemented source code, not only a UI prototype. It is not production-certified.** The supplied local test run passed **100 application tests**. Ten main screens, sign-in and a mobile explorer were rendered in Chromium against the local application. PostgreSQL, Docker, Ollama, ClamAV, the complete geography download, load tests and recovery drills still require execution on the target system. Read [validation evidence](docs/VALIDATION.md) and the [release gates](docs/ACCEPTANCE_CHECKLIST.md) before processing real resumes.

![Candidate explorer with synthetic demonstration records](docs/previews/03-candidate-explorer.png)

## Architecture

Browser -> Caddy HTTPS -> FastAPI application -> PostgreSQL 17 + pgvector.

A separate database-backed worker handles antivirus scanning, text extraction, imports and optional embeddings. Ollama runs locally in an optional Docker Compose profile. No Supabase, Firebase, hosted identity provider, paid AI API, Redis or externally hosted search service is required.

PostgreSQL stores user accounts, password hashes, sessions, roles, workspace settings, candidate data, original document bytes, document versions, extracted text, notes, reminders, saved searches, applications, audit events, import state and queued work. Deployment secrets, certificates, model weights, antivirus signatures and encrypted backup files are operational material outside the business database.

## Start on a development VM or Mac

Install Python 3 and Docker with the Compose v2 plugin. Python is used only to generate the initial configuration on the host; the application runs in containers.

```bash
cd TalentAtlas
python3 scripts/configure.py --development
docker compose up -d --build
docker compose logs -f initialize
# After initialize completes and app is running, exit logs with Ctrl-C:
docker compose exec app python -m app.cli bootstrap-admin --email admin@example.com --name "Workspace administrator"
```

Open `http://localhost:8080`. Choose a unique password at the interactive prompt, then enroll TOTP MFA at first sign-in. No account or production password is shipped. Use Administration to add recruiter/viewer accounts; their temporary passwords must be changed on first login.

The default initializer downloads and imports the full geography dataset. This requires Internet access, as do first-time container, Python package, antivirus signature and model downloads. For an explicitly reduced development demonstration, run the configure command with `--starter-geography`. That bundles 249 countries, 5,046 regions and 313 curated cities, including 269 Indian cities and all 36 Indian states/union territories. **Starter geography is not accepted for production.** See [geography](docs/GEOGRAPHY.md).

Synthetic data is optional and never created automatically:

```bash
docker compose exec app python -m app.cli demo
```

Never use the demo command on a real candidate database. Production mode rejects it.

## Production VM

For a new installation, point a DNS name to the VM, permit inbound 80/443, install Docker/Compose and run:

```bash
python3 scripts/configure.py --production --hostname resumes.example.com --email operator@example.com
docker compose up -d --build
# Inspect initialization, health and scanner logs before creating the admin:
docker compose logs initialize app worker clamav
docker compose exec app python -m app.cli bootstrap-admin --email admin@example.com --name "Workspace administrator"
```

Use actual organization values. This configuration binds public HTTP/HTTPS ports and requests TLS through Caddy. Do not run the generator twice or replace database passwords while reusing an existing volume. See [deployment](docs/DEPLOYMENT.md), [security](docs/SECURITY.md) and [operations](docs/OPERATIONS.md). A single VM is not high availability.

## Optional local AI

```bash
docker compose --profile ai up -d ollama
docker compose exec ollama ollama pull qwen2.5:7b
docker compose exec ollama ollama pull nomic-embed-text
```

In Administration, enable AI and optionally semantic search, confirm these model names, then queue a reindex. The server is configured with `OLLAMA_NO_CLOUD=1`. Model downloads and VM resources still cost time, storage and compute; this is not a claim of free hardware or unrestricted model licensing.

A request such as **"Find Python and AWS engineers in Bangalore with 5-8 years of experience and notice up to 30 days"** becomes a reviewable set of filters. Structured search works without AI. Semantic search requires PostgreSQL/pgvector, an installed 768-dimensional embedding model and completed indexing. Resume summaries remain drafts for human review. See [AI behavior and limitations](docs/AI.md).

## What is included

| Area | Implemented capability |
|---|---|
| Accounts | Database users and sessions, admin/recruiter/viewer roles, password change/reset, deactivation, TOTP MFA and session revocation |
| Candidates | Contact, headline, employment, experience, skills, current/preferred location, source/referral, salary units, availability, consent/basis and retention fields |
| Resumes | Immutable bytes and version numbers, hash-based duplicate checks, primary selection, document type/date, separate upload time and source/referral history |
| Search | Keywords/phrases/OR/exclusions, all/any canonical skills, location, experience, headline, source, referral, dates, notice, compensation, pools and saved searches |
| Recruiter work | Notes, in-app follow-ups, talent pools, jobs, application stages/history, explicit skill matching and CSV export |
| Intake | Manual entry and bounded preview-first CSV/ZIP imports with validation, identity conflict checks and row outcomes |
| Analytics | Candidate/resume counts, sources, skill/location/experience distributions, freshness, quality, search latency and job queue metrics |
| Operations | Migrations, isolated worker, quarantine, health endpoints, authenticated metrics, backup/restore scripts, maintenance and archived-record purge |
| Handover | Source audit, architecture/data dictionary, migration guide, tests, PostgreSQL CI workflow, screenshots and acceptance checklist |

The build does not include automatic LinkedIn scraping, mailbox synchronization, calendar integrations, email/SMS sending, OCR of scanned resumes, reliable extraction of legacy binary DOC text, SSO, multi-tenant isolation or automatic hiring decisions. Source labels do not imply third-party connectors.

## Documentation map

Start with [the original-code audit](docs/LEGACY_AUDIT.md), [feature status](docs/FEATURE_MATRIX.md), [architecture](docs/ARCHITECTURE.md), [migration](docs/MIGRATION.md), [deployment](docs/DEPLOYMENT.md) and [validation](docs/VALIDATION.md). `docs/START_HERE.html` is an offline, readable handover with screenshots. `docs/schema.postgresql.sql` is a generated reference; use Alembic, not a second manual schema installation.

The ZIP contains one self-contained source project folder. It does not depend on earlier deliveries. Dependencies, containers, complete geography and model binaries are installed/downloaded from their respective providers and are not bundled into this source archive.
