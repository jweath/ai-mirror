# Instructor final-project detail links

Normal project URLs keep `#project=<id>`. Previous/Next follows the configured
project order and preserves overview filters and browser Back behavior.

The instructor-only **Final project submission** callout displays literal final
commit, presentation/README, promo-video and reflection links from evidence the
existing course service already holds: registered owners' final handoff posts and
current private instructor pins. The extraction is deterministic. It invokes no
AI model, fetches no submitted work, and creates no separate submission catalog.

Each captured post must belong to an enrolled project owner and the configured
project channel. Explicit final or artifact labels distinguish handoffs from
progress, tutorials, drafts, Field Guides and Build Journals. Exact commit URLs
are retained; a repository or branch URL is not converted into a supposed final
commit. Multiple clips/reflections remain separate. Newer owner revisions are
used without changing the original post or instructor note. Empty fields mean
no verified link was identified in saved evidence, not missing student work.

Slack file-share records retain only their original file landing permalink and
MIME type. No file body, download URL, filename, sharing change or wider OAuth
scope is introduced. The existing registered-channel collection supplies this
metadata through its ordinary read-only Slack calls.

## Access

The data API and dedicated `/instructor/final-projects` route both enforce the
existing signed Slack OIDC session plus an exact owner workspace/user pair:

- `MIRROR_FINAL_DELIVERY_OWNER_WORKSPACE_ID`
- `MIRROR_FINAL_DELIVERY_OWNER_USER_ID`

The pair must match the current course and instructor on every request. Anonymous
users, students, another instructor and the legacy administrator bearer session
cannot access this projection. Responses are `Cache-Control: no-store`.
Final-submission URLs are not added to the ordinary board API, static files, Git
or the public course build. Grade records and official grades are unchanged.

This is a view of already held course evidence under existing access, not a
finding about institutional licensing or approval. The README is not evidence of
an institutional approval. No new AI processing of student work is part of it.

## Optional external catalog

The separate `MIRROR_FINAL_DELIVERY_CATALOG_PATH` remains optional and unset for
the saved-feed workflow. Connecting an external private catalog requires its
approved hosting/data path to be established first; no local-file import or
manual index reconstruction is required for the existing feed.

The optional version-1 catalog accepts four named HTTPS link fields (string or
list of strings) per configured project ID: `final_commit`, `presentation`,
`promo_video`, `reflection`. Its file must live outside the app/source tree.
Neither that catalog nor private source URLs belong in this repository.
