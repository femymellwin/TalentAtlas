# Security and privacy handover

## Implemented controls

Passwords use Argon2id. Random session tokens are stored as hashes in PostgreSQL, with 12-hour maximum duration and 45-minute idle expiry. Current user status/role is checked against the database; deactivation and password/role changes revoke sessions. Accounts created/reset by an administrator receive one-time displayed temporary passwords and are forced to change them. The last active administrator cannot be disabled/demoted through the normal API.

TOTP secrets are encrypted with the deployment encryption key, and repeated time-step codes are rejected. Administrator MFA is required by default; users enroll through Security. Recovery is host-privileged and audited, not a backdoor default password. Keep VM time synchronized.

Unsafe API requests require session CSRF tokens and validate Origin where present. The application uses explicit allowed hosts, secure/HttpOnly/SameSite cookies in production, CSP and other security headers. Login attempts use database-backed throttling by account/network key. This is not a complete DDoS protection service; enforce reverse-proxy/network controls too.

Admin/recruiter roles can write candidate/workflow data. Viewers can read/search within the same workspace but are restricted from privileged writes, exports and original-file downloads. All roles in a workspace can see candidate personal information permitted by these routes; there is no per-department or tenant row isolation. Notes are workspace records, not a private medical/HR vault.

Uploads enforce size/type/signature rules, hash duplicate detection and archive safety checks. Default malware scanning fails closed. Original documents are returned as authenticated attachments rather than publicly exposed storage paths or inline executable content. Extraction runs in a constrained subprocess under an unprivileged, read-only container configuration. Sandbox/antivirus/parser controls reduce risk; no claim of perfect malware detection is made.

Audit rows are append-only to the runtime role on PostgreSQL through privileges and a trigger. A database owner/superuser or VM administrator can defeat those controls; this is not WORM storage or cryptographic tamper evidence. Audit events avoid storing original passwords/tokens. Search telemetry stores filter-key names, counts and latency, not full query contents.

## Secrets and trust boundaries

`.env` holds connection and encryption secrets because the app needs them before it can open the DB. Never store it in the source repository, screenshots, tickets or backups alongside an unprotected decryption key. Caddy certificates, Ollama weights and antivirus signatures live in their own volumes. The app/worker do not receive the schema-owner or database-root passwords.

Rotate credential-like values from the original uploads. Revoke old cached sessions and old OAuth refresh tokens where applicable. Do not reuse those credentials in the new application. A masked assignment does not neutralize a real-looking secret left in a comment.

The delivered Compose network is internal to the VM but is not application-layer TLS between every container. Protect the VM and bridge network; use TLS for a database/Ollama endpoint moved onto another host. No service except Caddy should be published publicly. Encrypt disks/backups and restrict administrator Docker/shell access.

## Retention, consent and erasure

The schema records consent/other-basis status, notes and retention-review dates. The default retention value is an operational placeholder (730 days), not a legal recommendation. Configure an organization-approved policy. The app flags due reviews; it does not silently purge resumes on a schedule.

Archiving removes a candidate from normal search but retains the data. Permanent removal is an explicit host operation on an archived candidate. Stop the worker and ensure no running task before using `python -m app.cli purge-candidate ID`; it removes the profile, documents, related records and linked retained import payloads. Retained audit IDs remain. Files exported by users, offsite backups, logs or free-text mentions in unrelated records are outside that cascade and require a separate procedure. This is not a blanket claim of regulatory compliance or complete data-subject erasure.

## Required security acceptance

Test actual DB runtime-role privileges, HTTPS cookies/origins, MFA and recovery, cross-role API access, rate limiting under concurrency, upload quarantine, EICAR handling, parser limits, session revocation and backup restoration. Review dependency/image/model licenses and vulnerability reports. Perform an independent security review and privacy/legal assessment appropriate to recruiting before production rollout. The delivered test suite is not a penetration-test certificate.
