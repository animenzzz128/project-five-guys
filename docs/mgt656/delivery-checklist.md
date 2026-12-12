# Course delivery checklist

**Audit:** December 11, 2026 (ET), against the supplied MGT 656 requirements.
**Baseline:** `main` at `4d46633`; this checklist describes observed evidence,
not a claim that every branch or feature is already deployed.

## Mandatory requirements

| Requirement | Evidence and current status |
| --- | --- |
| Allowed framework | Django in `requirements.txt`; `config/settings.py`, app models/views/templates. Implemented. |
| PostgreSQL; separate staging/production databases | Both public `/healthz` responses reported PostgreSQL. `DEPLOY.md` records staging/neondb and production/noble_prod. Current independence still needs dashboard verification or different `release_check` database fingerprints. |
| Standard user accounts | Django auth, `accounts/views.py`, role checks and `accounts/tests.py`; grader accounts in `seed`. Implemented/tested; current deployed grader passwords have not been retested in this audit. |
| Server-side OpenRouter AI | `ai/client.py`, `ai/search.py`, `ai/chat_views.py`; structured validation, timeouts, fallback and quota tests. Implemented. A configured key alone does not prove credits or current live answers. |
| Automated tests with external services mocked | `.github/workflows/ci.yml`, `ai/testing.py`, `script_tests/`, `e2e/tests.py`. PostgreSQL CI and browser/accessibility checks pass on reviewed heads. Tests do not intentionally call live providers. |
| Public staging and production | Both `/healthz`, `/login/` and `/colleges/` returned 200 in this audit. This does not establish which commit Render has deployed. |
| Environment configuration and database URL | `config/settings.py`, `.env.example`, `render.yaml`; production rejects missing required configuration. No grader passwords belong in Git. |
| stdout logs, `$PORT`, no lasting local uploads | This audit corrects the application log handler to stdout. `render.yaml` binds `$PORT`; `accounts/resume_import.py` bounds and processes uploads in memory, then the student confirms database changes. |
| Schema migrations | App `migrations/` directories and `build.sh`; CI checks for missing migrations. `release_check` detects unapplied migrations without applying them. |
| Repeatable seed and reset recovery | `core/management/commands/seed.py`, tests in `core/tests.py`; `build.sh` runs seed after migrate/import. Creates two fake grader accounts and labelled demo data; it preserves existing demo-list edits. See reset steps in `DEPLOY.md`. |
| Mobile/desktop interface | Responsive templates/static files; Playwright tests include narrow viewports and axe critical/serious checks. Current production visual and authenticated walkthrough still needs recording. |
| A/B test | `abtest/models.py`, `views.py`, `templates/abtest/page.html`, `tests.py`, browser tests. `/fd986fa`, sticky 50/50 server assignment, unique visitor counts, POST clicks, timestamped rows and live CTR winner. Production stats returned 200 and zero visits/clicks at audit time. No reset was performed. |

## Three technical challenges to demonstrate first

The course asks for depth, not every item in its example list.

1. **External-data import.** College Scorecard institutions/programs, UNITID
   joins, provenance, missing-value handling and repeatable updates. Files:
   `core/management/commands/import_scorecard.py`, `core/test_scorecard.py`,
   `core/test_catalog_links.py`; PRs #24/#28/#52. Staging currently shows 2,462
   colleges and 826 for the computer-science filter. Demonstrate a source link
   and a missing value, and show that re-import tests preserve shortlists.
2. **Structured AI with failure handling.** Validated LLM output drives real
   search filters; unavailable/invalid replies retain a usable fallback.
   Files: `ai/client.py`, `ai/search.py`, `ai/test_search.py`, `ai/test_views.py`;
   PRs #39/#45/#46/#94/#103/#106. Saved eval fixtures and per-user quotas add
   depth. Before claiming current deployment verification, sign in and record
   one successful search, one grounded answer and the missing-key/limit test
   evidence. Real-provider evaluations are explicit manual runs, outside CI.
3. **Browser quality checks.** `e2e/tests.py` and `.github/workflows/ci.yml`
   exercise auth, shortlist flows, A/B counting, admission access and
   accessibility. Show a completed `e2e + accessibility` check and the deployed
   mobile journey. The suite has seven browser tests; no claim of exhaustive
   visual testing is made.

Additional work is documented in [technical.md](technical.md): quotas, measured
query reduction, numeric pgvector similarity and optional semantic program
retrieval. The optional program embedding index still needs a recorded hosted
build before it can be presented as deployed semantic RAG. Sentry activation
also needs service configuration evidence. These are not prerequisites for
demonstrating the three items above.

## Required documents and team process

| Item | Status / next action |
| --- | --- |
| `team.yaml`, `technical.md`, Sprint 1–3 reports | Already on main. |
| Sprint 4 report | Updated in [PR #111](https://github.com/animenzzz128/project-five-guys/pull/111). It must be reviewed and merged to main for grading; an open PR is not submission. |
| `retrospective.md` | Added with this audit; review and merge before December 18. It does not invent team feedback or the future A/B result. |
| One linked GitHub Project and Iteration field | [Project #4](https://github.com/users/animenzzz128/projects/4) is linked and publicly visible, with Sprint 1–4 assignments and completed items in Done. |
| Iteration dates and automatic workflows | Not verified: the current API credential lacks Projects scope and the browser is signed out. Project owner should check dates against Nov 11/18, Dec 2/11 and enable built-in Auto-add plus Item closed → Done. Historical reports describe the four iterations; that is not a fresh settings check. |
| Precise user stories | `user story` issues contain student goals and acceptance criteria. Keep unfinished work open and roll it forward; do not equate a related PR with all criteria met. |
| PRs, review, issue closure and agent contribution | Use `Closes #…`, teammate review and an agent-work paragraph. #114/#36 are merged after review; #110/#115 received review fixes. New audit work is tracked by #117. |
| Merge blocked on failure | CI exists, but enforcement was not independently verified: the connector cannot read branch protection and the fallback returned 404. Repository owner must confirm required `test`, `e2e + accessibility`, and teammate approval. No protection was disabled. |

Existing backlog such as sharing (#11), site-wide preferences (#12), essay
planning/examples (#15/#18), semantic caching (#71) and expanded validated
admission models (#101/#105) is **not an extra mandatory course feature list**.
Do not silently close these stories to make the board look finished.

## Final handoff: run, observe, submit

1. After review/merge, note the commit deployed to staging. In a protected shell
   with that environment's existing variables, run:

   ```sh
   python manage.py release_check
   ```

   It emits JSON and exits nonzero for missing migrations, inactive/misconfigured
   grader accounts, missing data/key, DEBUG on or the wrong database engine.
   It only reads; it never logs passwords, calls an LLM, creates A/B impressions,
   or resets data. Different database fingerprints help check isolation; this
   does not replace reviewing the Render/Neon configuration. On Render free
   services without a shell, run from a trusted local checkout with the correct
   environment injected securely; never paste credentials in an issue or chat.
2. Verify seeded student and admin login in **both** environments: student can
   save/remove/compare and ask AI; admin can manage data; student cannot open
   admin-only tools. Record URL, commit, time and outcome privately, then attach
   sanitized evidence. Key presence and public 200s alone do not pass this step.
3. Confirm staging auto-deploys after green main checks and production remains
   manual. Promote the reviewed commit deliberately after staging acceptance,
   outside the announced A/B run. This audit does not promote production.
4. Before the course bot window, inspect `/fd986fa/stats` without visiting the
   landing page. At this audit the counts are zero. Never blindly clear later
   counts: they may be bot visits. During/after the window preserve experiment
   data and keep the page and live `preferred` result available.
5. Submit through the **private course submission field**: repository, staging
   and production URLs; `/login/`; `student@example.com` and `admin@example.com`
   with their actual environment passwords and roles. Both accounts use fake
   data and need no email confirmation or 2FA. Never put passwords in this file.
   This audit has not accessed or submitted the course form.

**Remaining external evidence:** current Render commit and auto-deploy settings,
independent Neon targets, both grader logins/live AI, Project automation and
branch protection, private submission, and the future A/B result. These require
the relevant signed-in owner or service access; they are not marked complete.
