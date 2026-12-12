# TalentAtlas workspace UI

The approved workspace refresh uses HelpNivo-inspired navy navigation, purple accents and a connected metrics masthead, adapted for talent discovery. The overview puts candidate search, resume coverage, recent profiles and recruiter follow-ups first. Candidate explorer defaults to a compact list, with availability alongside experience and status. The global search and candidate URLs preserve the deployed `/talentatlas` prefix.

The evaluation banner is removed from the visible shell. This does not enable synchronization or change which database stores records. The legacy application and TalentAtlas still use independent databases; reconcile later legacy edits before cutover.

Local review uses `scripts/local_ui_preview.py`, an isolated SQLite database in ignored `.local-preview/`, and synthetic candidates. Its automatic preview entry is registered only by that standalone launcher. Production continues to run `app.main:app`, with normal password, session, role, CSRF and administrator MFA checks. Do not start the preview launcher as the production service.

Verification before approval: 105 application tests passed; changed JavaScript parsed successfully; local HTML, static assets, candidate search/profile, intake, insights and security routes returned successful responses. Browser automation permission was unavailable; the user reviewed and approved the running local preview.

Deployment requires no schema migration, data import or resume relocation. Preserve the existing private environment and take a code rollback archive before updating files. Restart only the TalentAtlas web service and verify the prefixed HTTPS assets, protected routes, database totals and the original PHP application's availability.
