# Operations, recovery and maintenance

## Health and observability

`/healthz` is a basic application liveness endpoint. `/readyz` checks database access. Neither alone proves Ollama, antivirus or every queue item is healthy. Administration shows worker heartbeat, queue failures, geography coverage and local AI reachability. `/metrics` requires the configured bearer metrics token; keep it private. Avoid enabling unredacted reverse-proxy access logs because search URLs can contain personal information.

Inspect `docker compose ps` and service logs for initialization, worker and scanning errors. Alert externally on sustained readiness failure, heartbeat age, failed/pending work growth, disk/WAL capacity, backup age, certificate expiry and antivirus signature age. No external alert transport is preconfigured.

## Daily maintenance

Run `docker compose exec -T app python -m app.cli maintenance` from a scheduler. It removes expired sessions/throttle buckets, search telemetry older than 90 days and old finished/abandoned raw import payloads after seven days. It does not delete candidates, audit records or active imports. Review unusual task backlog and retained documents separately.

Example systemd service/timer files are under `deploy/`. They assume installation at `/opt/talent-atlas`; edit that path, install under `/etc/systemd/system`, reload systemd and enable the timer. This executes current synchronous commands; no background service was installed on your VM by this delivery.

## Encrypted backup

Prepare a GPG recipient public key on the VM; escrow the private decryption key securely elsewhere. Run:

```bash
bash scripts/backup.sh backup-recipient@example.com /secure/atlas-backups
```

The script streams a PostgreSQL custom-format logical dump through GPG, writes privately and produces a checksum. Original resumes are inside the dump because they are BYTEA. Verify encryption, move a protected copy off the VM and alert on missed runs. A daily example schedule is not an approved recovery-point objective; choose a policy and add WAL/PITR tooling if your required recovery point demands it.

Escrow `.env`/encryption key separately; without the MFA encryption key restored secrets cannot be decrypted. A pg_dump does not replace role/global configuration backup, VM configuration, image digests or keys. Ollama weights can be redownloaded subject to availability; model version reproducibility should be recorded.

## Restore verification, not destructive cutover

```bash
bash scripts/restore-verify.sh /secure/atlas-backups/talent-atlas-TIMESTAMP.dump.gpg atlas_restore_20261015
```

The script requires explicit confirmation and creates a NEW database whose name begins `atlas_restore_`. It fails if that database already exists. It uses roles already created by the deployment, restores and reports basic entity counts. The live app remains connected to `talent_atlas`; no live database is overwritten.

Then inspect document hashes, constraints/privileges, migrations, primary versions, users/MFA and representative filters on an isolated application pointing to the restored DB. Protect that copy because it contains personal information; remove it after the verification window. A real cutover requires a maintenance/write-freeze plan, final reconciliation, connection switch, validation and rollback decision. The shipped script is not automated disaster recovery. No backup/restore drill was executed here.

## Account recovery

```bash
docker compose exec app python -m app.cli recover-admin --email admin@example.com --reset-mfa
```

The command requires VM-level access, a confirmation and a new password; it revokes sessions and records a host-recovery audit event. Omit `--reset-mfa` when retaining the existing enrollment. Treat Docker and VM shell access as equivalent to privileged access to candidate data.

## Archived-candidate purge

Archive through Administration, stop the worker, verify no task remains running, then execute:

```bash
docker compose stop worker
docker compose exec app python -m app.cli purge-candidate 123
# After confirmation and verification:
docker compose up -d worker
```

If a task was interrupted while marked running, allow its lease to recover and reach a safe settled state before purge; do not blindly edit queue rows. The command refuses to purge while any work is running. Protect exports and honor backup retention separately. Retention flags do not automatically invoke this command.

## Secret and model rotation

Do not rerun the initial configuration generator on an existing DB volume. Plan database role-password changes with an operator, update the private configuration and recreate dependent services. Rotating `SECRET_KEY` changes throttle-bucket keys; it does not automatically revoke existing sessions. Revoke sessions explicitly as part of a security rotation. Replacing `ENCRYPTION_KEY` without re-encrypting existing MFA secrets breaks them; this build has no automatic multi-key rotation migration, so use a tested recovery/re-enrollment or explicit re-encryption procedure.

Changing embedding models clears vectors; trigger reindex and monitor coverage. Pin deployment images to approved digests and keep a resolved dependency inventory. The supplied requirements pin direct dependencies, not every transitive package with hashes.
