# Third-party attribution and dependency notes

This source delivery includes newly authored application code and its local assets. It does not redistribute the original legacy archive, cached session files, credential-like configuration, original font file, model binaries or third-party container images. No font files are included; UI typography uses system fonts.

## Bundled geography starter

Country and subdivision names/codes were derived from pycountry 24.6.1 and its iso-codes data, with an explicit 36-region India reference and a separately curated recruitment-city starter list. Upstream projects:

- https://github.com/pycountry/pycountry
- https://salsa.debian.org/iso-codes-team/iso-codes

The iso-codes copyright notice and LGPL-2.1 license text are retained in `docs/licenses/`. The starter is not an authoritative or exhaustive gazetteer. The manifest records counts and origin. Preserve the relevant attribution/license material when redistributing derived location data.

## Optional full geography

Countries States Cities Database by dr5hn and contributors:
https://github.com/dr5hn/countries-states-cities-database

Database license: Open Data Commons Open Database License v1.0:
https://opendatacommons.org/licenses/odbl/1-0/

The full bundle is downloaded/imported at setup and is not embedded in this source ZIP. Review upstream database/content notices and obligations for your use/distribution. Keep provenance and license material with any offline bundle. This document is attribution, not a legal opinion.

## Runtime dependencies

Python packages are declared in `requirements.txt`, development packages in `requirements-dev.txt`, and the optional read-only MySQL helper in `requirements-migration.txt`. Docker image references are in Compose/config. Those providers' own licenses and security advisories apply. Direct requirements are version-pinned but transitive dependencies and base-image contents are not locked by hashes; resolve, scan and archive an approved bill of materials on the deployment system.

Optional local model defaults: `qwen2.5:7b` and `nomic-embed-text`. Obtain model weights from the chosen provider and review the exact model license/version before deployment. A local runtime with no API bill does not confer unlimited rights to every model or dataset.

Reference documentation consulted for design: PostgreSQL 17 text-search indexes, pgvector README, Ollama FAQ/structured-output/API documentation, and the geography provider's repository/license. Source-specific legacy findings are identified separately in `LEGACY_AUDIT.md`.
