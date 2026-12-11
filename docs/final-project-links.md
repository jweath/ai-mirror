# Final-project detail links

The normal course project URLs keep `#project=<id>`. Previous/Next follows the full
configured project order; overview filters and browser Back retain their behavior.

The four-label **Final project submission** callout is instructor-only. It is
separate from the existing class-shared project profile and pins. The ordinary
board API never contains the final-delivery catalog. No catalog is included in
source, Git, HTML or static assets, and neither absent configuration nor an empty
field is described as missing student work.

## Deliberately disconnected deployment

This change supplies interface/authentication code and synthetic tests only.
It does **not** establish UGA approval of an AI workspace, personal Railway
hosting or a data-steward grant, and must not be used to move private course
records onto an unverified path. Slack sign-in is access control, not that approval.

Until the hosting/data path is verified, leave all three settings unset:

- `MIRROR_FINAL_DELIVERY_CATALOG_PATH`
- `MIRROR_FINAL_DELIVERY_OWNER_WORKSPACE_ID`
- `MIRROR_FINAL_DELIVERY_OWNER_USER_ID`

The callout reports “Not connected”; no private inventory is opened or imported.
The dedicated `/instructor/final-projects#project=<id>` route and its data API
fail closed. Anonymous users cannot query the API; students and other instructors
are denied. The existing verified Slack OIDC signature, issuer, audience, nonce,
state, team and per-request roster checks are reused. A separately configured
exact workspace/user pair is also required; the legacy bearer login does not
grant this new collection access.

## Record-free owner handoff

John can inspect his existing final-delivery catalog directly in the authorized
UGA application without pasting student records into this AI thread. In his
UGA-owned, instructor-only collection, use one row per project and four columns:
**Final commit**, **Presentation / README**, **Promo video**, **Reflection**.
Keep original URLs, exact versions and access exceptions distinct from missing
work; do not make a reflection public or infer a final commit from a repository
home page. A blank CSV header is provided in `docs/final-project-links-blank.csv`.
This can be opened in Excel within the approved UGA account and saved with only
John's existing instructor access; no account or sharing change is part of this
release. This gives an immediate human-operated review route without connecting
private data to this service.

After the institutional hosting/data/AI path and required steward approval are
verified, the operator can connect an existing private catalog on a separate
approved mount, outside the app/source tree. Bind the owner settings to the
verified Slack workspace ID and stable user ID, never an email address or token.
Use the read-only catalog shape below; these are synthetic values:

```json
{"schema_version":1,"projects":{"example-project":{
  "final_commit":"https://example.com/commit/abcdef",
  "presentation":"https://example.com/presentation",
  "promo_video":"https://example.com/promo",
  "reflection":"https://example.com/reflection"
}}}
```

Verify anonymous and another authenticated account are denied, the intended
owner sees the four original links, and responses are `Cache-Control: no-store`.
Each field also accepts a list of HTTPS links, so shared projects can retain
separate individual reflections without replacing one with another.
No write/import endpoint is introduced. Catalog changes use the approved source
workflow, not browser-local state or public JSON.
