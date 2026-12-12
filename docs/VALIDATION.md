# Validation report

**Delivery review date: 15 October 2026.** Tests were executed in the build container, not on the user's VM. The artifact should not be described as production-certified.

## Executed evidence

| Check | Actual result / scope |
|---|---|
| Application test suite | **100 passed in 22.55 seconds** on the final recorded run; see `validation/pytest.txt` |
| Database used by local tests | SQLite in explicit test-only mode; production code refuses this backend |
| Python compilation | `compileall` passed for app, scripts and tests |
| Migration portability | SQLite Alembic upgrade -> downgrade -> upgrade passed on a disposable database |
| PostgreSQL SQL generation | Offline DDL rendered; assertions for vector(768), HNSW, GIN, boolean partial index and audit trigger passed |
| Compose/CI syntax | YAML parsed successfully; not the same as `docker compose config` or an image startup |
| Shell syntax | Backup/restore and DB-init scripts passed shell syntax checks |
| Setup helper | Temporary copy generated a mode-0600 config and refused overwrite |
| UI | Ten main application routes rendered with expected selectors, plus sign-in and mobile explorer; no captured page errors; mobile horizontal overflow false |

The 100 tests cover authentication/MFA/session storage and revocation; roles/CSRF/origins; input ranges; reference and identity validation; optimistic updates; aliases/skills/notice-zero and salary-unit filters; resume signatures/hash versions/provenance/document-date semantics; parser and mocked scan behavior; imports/conflicts/blank merges; jobs/stage notes; pools/reminders/saved searches; analytics; geography fixture validation/idempotence; cloud-model rejection and embedding invalidation; and archived-record purge behavior.

## Browser method and limitations

Chromium's sandbox policy blocked ordinary URL navigation in this environment. The renderer therefore fetched the real local FastAPI HTML/API using HTTPX, rendered HTML with Playwright `set_content`, and proxied assets/API calls to that same local app. A runtime location-picker error was found and fixed. Twelve screenshots are included, using explicitly synthetic demonstration records.

This confirms rendering and JavaScript execution against real local API responses. It does **not** establish normal-origin cookie/CSP/navigation behavior in a production browser, every interactive write flow, accessibility compliance or cross-browser coverage. Normal HTTPS browser E2E on the target is an open release gate. The proxy altered origin/CSP conditions to support rendering; API security is separately tested by the application tests.

## Not executed here

There was no PostgreSQL/psycopg server, Docker runtime, Ollama model, ClamAV service, live MySQL connection, full geography download or target-VM access. Therefore PostgreSQL full-text ranking, pgvector query/index behavior, actual DB role grants/audit enforcement, row-lock concurrency, container health ordering, TLS issuance, real antivirus handling, model quality/latency and complete import coverage are **not verified by the local run**.

The provided GitHub Actions workflow installs the pinned target dependencies and runs the application suite against disposable PostgreSQL plus a separate migration roundtrip/smoke database. It has not been run in this delivery. `scripts/postgres_smoke.py` is provided for that job, not represented as a passed test. Load/security/backup-restore testing remains separate even after CI passes.

## Dependency delta

Local execution used Python 3.13.5 with FastAPI 0.128.2, SQLAlchemy 2.0.50, Pydantic 2.13.5 and the installed supporting packages. Local PDF extraction used **pypdf 5.9.0**; the deployment requirements pin **pypdf 6.20.1**. Psycopg 3.3.6 and the optional PyMySQL helper dependency were not installed/executed here. The target must reinstall from the delivered manifests and rerun the suite, including real document fixtures. Direct dependency pins are not a fully hashed transitive lock or a vulnerability certification.

## Production decision

The code, tests and deployment controls form an implementation to validate and deploy, not proof of operational maturity at unknown scale. Do not enter real personal data until the relevant gates in `ACCEPTANCE_CHECKLIST.md` are closed and a responsible owner has signed off. No legacy-data reconciliation can be completed from the source ZIP alone.

## Supplied normal-browser smoke command

On a staging installation with completed administrator password/MFA enrollment:

```bash
python -m pip install -r requirements-dev.txt
python -m playwright install chromium
python scripts/browser_smoke.py --url https://resumes.example.com --email staging-admin@example.com --mfa --output browser-result.json
```

This script uses normal navigation, prompts for credentials, reads main views, checks mobile overflow and logs out. It does not save screenshots or candidate contents. It was supplied but not executed here; it supplements, not replaces, complete interactive workflow and security testing. Omit `--mfa` only for a staging account without MFA.
