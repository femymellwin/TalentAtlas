# VM deployment runbook

## Host prerequisites and sizing assumptions

Use a maintained Linux VM with Docker Engine and Compose v2. macOS development can use a compatible Docker runtime. No managed platform is required. The source archive is complete but not an air-gapped dependency bundle: image pulls, Python packages, full geography, model weights and antivirus signatures need Internet access or a separately prepared internal mirror/offline transfer.

For planning only, budget about 4 vCPU / 12-16 GB RAM without an LLM, and more memory (for example 24 GB or more) when hosting the configured 7B model alongside the application. These are starting assumptions, not benchmarked minimums or sizing guarantees. Compose memory caps are visible in `compose.yaml`; disk needs depend primarily on original documents, WAL/backups and model weights. Provision encrypted storage and monitor it. Containerized Ollama on a Mac may not use Apple GPU acceleration; native local Ollama can be selected through an administrator-controlled endpoint, but it needs separate privacy/network validation.

Choose a DNS hostname and TLS contact for production. Permit inbound 80/443 to Caddy, restrict SSH, and do not expose PostgreSQL, Ollama or ClamAV ports publicly. Change the private Compose subnet before first deployment if it conflicts with the VM network. Keep `GATEWAY_IP` inside that subnet; the app trusts proxy headers only from that address.

## New installation

1. Extract the one project folder. Run `python3 scripts/configure.py --production --hostname resumes.example.com --email operator@example.com` with real values. The generator writes a private `.env` and refuses to overwrite an existing one.
2. Review image versions/digests, DNS, firewall, memory, private subnet, secrets storage and geography egress. Execute `docker compose config` locally for validation; do not publish its output because it expands secrets.
3. Run `docker compose up -d --build`. Check `docker compose ps` and `docker compose logs initialize app worker clamav`. Initialization must complete successfully; the scanner may need its initial signature download before worker startup.
4. Create the first account with `docker compose exec app python -m app.cli bootstrap-admin --email admin@example.com --name "Workspace administrator"`. The interactive prompt requires a long password and confirmation. Enroll MFA at first sign-in.
5. Configure organization label, source/skill reference data, freshness/retention defaults and account roles. No synthetic records are inserted in production.
6. Complete the acceptance checklist, then enable controlled access to real candidate data.

DB initialization runs only on an empty PostgreSQL volume. `atlas_root` creates the restricted owner/runtime roles and extensions. `initialize` runs migrations under `atlas_owner`, restricts audit/migration privileges, and imports reference geography. `app` does not receive the owner/root passwords. Never publish `.env`, Docker inspection output or generated connection URLs.

**Do not use `docker compose down -v` on a real installation:** it deletes persistent volumes. Changing `.env` passwords does not automatically rotate existing PostgreSQL role passwords; coordinate SQL role rotation and service recreation.

## Geography initialization / offline transfer

Production requires `GEO_MODE=full`. If GitHub access is blocked, prepare the full provider bundle on an approved connected machine with the project dependencies installed:

```bash
python -m app.cli download-geography /secure-transfer/geography
```

This command does not connect to the database. Copy the returned `manifest.json` and referenced data files into `TalentAtlas/data/geography/`. The initializer reads the bind-mounted directory; the import validates hashes, hierarchy and minimum dataset sizes. Keep the original provider license/attribution. Full download/import has not been exercised in this sandbox; confirm compatibility and actual India/world counts on your target before onboarding users.

The starter list is for development only. Do not rename its manifest to claim full coverage. A failed full import must be fixed, not bypassed to advertise all locations.

## Local AI setup

Start the optional service, pull the configured local models, and verify they are listed:

```bash
docker compose --profile ai up -d ollama
docker compose exec ollama ollama pull qwen2.5:7b
docker compose exec ollama ollama pull nomic-embed-text
docker compose exec ollama ollama list
```

Enable AI/semantic search in Administration. Queue reindexing there or run `docker compose exec app python -m app.cli reindex`. Verify worker completion and model availability. Changing the embedding model clears old vectors; a new full index must be built. A replacement embedding model must return exactly 768 dimensions unless you also implement a vector-schema migration.

Keep Ollama internal and local-only; `OLLAMA_NO_CLOUD=1` is set in Compose and cloud-labeled model names are rejected by application calls. Administrators can still misconfigure a remote endpoint, so enforce egress/network policy outside the application. Do not confuse an unavailable model's rule-based fallback with model intelligence.

## Upgrade and rollback

Create and verify an encrypted backup first. Read migration notes and test on a restored staging copy. Stop writes and workers for schema changes when necessary. Build the new image, run the owner-role initialization job (`docker compose run --rm initialize`), then recreate app/worker and check health and migrations. Existing successful initializer containers may need recreation during an upgrade; do not assume Compose reruns every finished one-shot automatically.

Prefer a forward fix. An Alembic downgrade can remove data and is not a production rollback strategy without a tested backup/cutover plan. Never run automated tests against the live database. Preserve prior image digests, source and dependency lock evidence for rollback.

## Native deployment boundary

Docker Compose is the supported handover path. A direct systemd/virtualenv install is possible from this source, but no fully validated native installation script is shipped. It must reproduce PostgreSQL extensions/roles, owner-only migrations, private networking, TLS, worker isolation, read-only filesystem controls, ClamAV, secrets and service supervision. Do not replace PostgreSQL with SQLite outside isolated tests.
