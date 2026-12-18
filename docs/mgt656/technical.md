# Technical challenges and testing

Admit Compass uses Django and PostgreSQL (Neon) on Render. Staging and
production use separate databases. See [deployment instructions](../../DEPLOY.md).

## Technical highlights

| Challenge | Design decision | How to verify |
| --- | --- | --- |
| [Natural-language search](#search-walkthrough) | The model separates requirements from preferences in English or Chinese. Django filters schools, ranks them by reported data and explains any relaxed limits. | Sign in at `/colleges/`. Try “cheap colleges in Texas”, then add a dollar limit. Compare the preference and filter chips. |
| [Grounded answers](#12-hybrid-ask-ai-77) | Ask AI computes counts and extrema over the full authorized shortlist and checks generated figures against cited records. | Save two schools with different costs. In `/chat/`, ask “Which of my saved colleges has the lowest total cost?” Compare the answer with the cited records. |
| [Repeatable data imports](#5-importing-external-data-college-scorecard-and-the-program-catalog) | Stable federal identifiers let us update 2,462 colleges and 67,992 fields of study while preserving saved choices. | Filter by major in `/colleges/`, open a school and inspect its programs. [Import tests](../../core/test_scorecard.py) check what happens on a second import. |

## Guide to the implementation

Each section links the feature to its implementation and tests. See
[Testing strategy](#testing-strategy) for coverage, mocks and limits.

| Section | Main files | Pull requests | Where to check |
| --- | --- | --- | --- |
| [1. Continuous integration](#1-ci-every-pull-request-is-tested-and-linted) | [`ci.yml`](../../.github/workflows/ci.yml) | [#30](https://github.com/animenzzz128/project-five-guys/pull/30) | PR checks |
| [2. Staging and production](#2-cd-staging-follows-main-production-is-promoted-on-purpose) | [`render.yaml`](../../render.yaml), [`DEPLOY.md`](../../DEPLOY.md) | [#30](https://github.com/animenzzz128/project-five-guys/pull/30) | Render deploy history |
| [3. Browser and accessibility tests](#3-end-to-end-browser-tests-and-accessibility-checks-in-ci) | [`tests.py`](../../e2e/tests.py) | [#30](https://github.com/animenzzz128/project-five-guys/pull/30) | `e2e + accessibility` in CI |
| [4. Sentry and database health](#4-error-tracking-and-health-check) | [`sentry.py`](../../config/sentry.py), [`views.py`](../../core/views.py) | [#30](https://github.com/animenzzz128/project-five-guys/pull/30) | `/healthz` and Sentry if configured |
| [5. Scorecard and program imports](#5-importing-external-data-college-scorecard-and-the-program-catalog) | [`import_scorecard.py`](../../core/management/commands/import_scorecard.py) | [#24](https://github.com/animenzzz128/project-five-guys/pull/24), [#28](https://github.com/animenzzz128/project-five-guys/pull/28), [#52](https://github.com/animenzzz128/project-five-guys/pull/52) | College details → programs |
| [6. Similar colleges with pgvector](#6-find-similar-colleges-16-retrieval-over-our-own-data-with-pgvector) | [`similarity.py`](../../core/similarity.py) | [#32](https://github.com/animenzzz128/project-five-guys/pull/32) | College details → **Find similar** |
| [7. AI search and ranking](#7-one-sentence-college-search-38-structured-llm-output-drives-app-behavior) | [`search.py`](../../ai/search.py), [`ranking.py`](../../core/ranking.py) | [#39](https://github.com/animenzzz128/project-five-guys/pull/39), [#45](https://github.com/animenzzz128/project-five-guys/pull/45), [#46](https://github.com/animenzzz128/project-five-guys/pull/46), [#62](https://github.com/animenzzz128/project-five-guys/pull/62), [#94](https://github.com/animenzzz128/project-five-guys/pull/94), [#103](https://github.com/animenzzz128/project-five-guys/pull/103), [#106](https://github.com/animenzzz128/project-five-guys/pull/106), [#110](https://github.com/animenzzz128/project-five-guys/pull/110) | `/colleges/` → [worked example](#search-walkthrough) |
| [8. Per-user AI quotas](#8-per-user-daily-ai-usage-limits-49) | [`usage.py`](../../ai/usage.py) | [#60](https://github.com/animenzzz128/project-five-guys/pull/60), [#74](https://github.com/animenzzz128/project-five-guys/pull/74) | Remaining searches on `/colleges/` |
| [9. Cited web search](#9-wishes-no-filter-covers-68-web-search-verified-against-our-data) | [`web_search.py`](../../ai/web_search.py) | [#72](https://github.com/animenzzz128/project-five-guys/pull/72), [#73](https://github.com/animenzzz128/project-five-guys/pull/73) | Try “public colleges in California with great food” |
| [10. Live search evaluations](#10-an-evaluation-set-run-like-tests-44) | [`registry.py`](../../ai/evals/registry.py) | [#75](https://github.com/animenzzz128/project-five-guys/pull/75), [#103](https://github.com/animenzzz128/project-five-guys/pull/103), [#106](https://github.com/animenzzz128/project-five-guys/pull/106), [#110](https://github.com/animenzzz128/project-five-guys/pull/110) | `python manage.py ai_eval search_parse` |
| [11. Query performance](#11-measured-performance-one-cache-check-per-page-86) | [`compass.py`](../../core/compass.py) | [#89](https://github.com/animenzzz128/project-five-guys/pull/89) | College list query count fell from 70 to 5 |
| [12. Ask AI and hybrid retrieval](#12-hybrid-ask-ai-77) | [`rag.py`](../../ai/rag.py), [`hybrid.py`](../../ai/hybrid.py) | [#66](https://github.com/animenzzz128/project-five-guys/pull/66), [#78](https://github.com/animenzzz128/project-five-guys/pull/78) | `/chat/` · hosted embedding index unverified |
| [13. Experimental admission outlook](#13-admission-outlook-experimental) | [`student_admissions.py`](../../core/student_admissions.py) | [#98](https://github.com/animenzzz128/project-five-guys/pull/98) | `/admissions/` · historical sample only |

## 1. CI: every pull request is tested and linted

**What it is.** `.github/workflows/ci.yml` runs on every pull request and on
every push to `main`, against a real PostgreSQL 16 service with the `vector`
extension (`pgvector/pgvector:pg16`), with `DEBUG=False` like production. The
`test` job runs `ruff check .`, `manage.py check --deploy --fail-level ERROR`,
`makemigrations --check --dry-run` and the unit and integration tests; the
`e2e + accessibility` job is described in item 3. `main` is protected: both
jobs must pass and a teammate must approve before a pull request can merge.
GitHub CodeQL scans every pull request, and Dependabot (`.github/dependabot.yml`)
opens weekly grouped update pull requests for pip and GitHub Actions, which go
through the same checks. `.github/workflows/catalog-scripts.yml` tests the
offline catalog collectors separately (item 5).

**See it.** Any pull request's **Checks** tab; a red check disables **Merge**.

## 2. CD: staging follows `main`, production is promoted on purpose

**What it is.** `render.yaml` defines the staging service with
`autoDeployTrigger: checksPass`: after CI passes on `main`, Render builds and
deploys staging. `build.sh` installs dependencies, collects static files,
applies migrations and runs `seed` (idempotent: grader accounts and demo data).
Production (`noble-shape`) is a separate Render service with its own Neon
database branch and is deployed only by **Manual Deploy**, after the change has
been checked on staging; rollback is Render's **Rollback** to an earlier deploy
(the Sprint 1 baseline is release `v0.1.0`). Configuration and secrets are
environment variables only (`.env.example`, `DEPLOY.md`); gunicorn binds to
`$PORT` and logs go to stdout.

**See it.** Merge to `main` and watch staging redeploy once CI is green; the
promote and rollback steps are in `DEPLOY.md` → "Production".

## 3. End-to-end browser tests and accessibility checks in CI

**What it is.** `e2e/tests.py` starts a live Django server and drives headless
Chromium with Playwright (tag `e2e`, run in its own CI job). Browser flows: the
A/B page keeps a visitor's variant and counts a click once; two visitors count
two impressions; no horizontal scroll at phone width. Accessibility: every
public page (home, login, sign-up, A/B page, `/colleges/`, a college, "Find
similar") is checked with axe-core; any **critical** or **serious** violation
fails the build. Known existing problems are listed by exact page, rule and
element in `KNOWN_ISSUES` with an issue each ([#29](https://github.com/animenzzz128/project-five-guys/issues/29)),
so the list can only shrink and anything new still fails.

**See it.** The `e2e + accessibility` check on any pull request; locally
`python -m playwright install chromium` then `DEBUG=True python manage.py test --tag e2e`.

## 4. Error tracking and health check

**What it is.** `/healthz` (`core/views.py`) runs `SELECT 1` and returns
`{"status": "ok", "database": "postgresql"}`, or HTTP 503 when the database is
unreachable; Render uses it as the service health check, and it is exempt from
the HTTPS redirect because Render probes over plain HTTP. Sentry
(`config/settings.py`, `config/sentry.py`) is on only when `SENTRY_DSN` is set,
so laptops, CI and tests never send events; it is turned on per Render service
by setting `SENTRY_DSN` and `SENTRY_ENVIRONMENT` (`staging` / `production`). Every event, performance transaction and
breadcrumb goes through `scrub_event` / `scrub_breadcrumb`, which drop request
bodies, query strings, headers, cookies and frame variables and replace
anything that looks like an email with `[email]`.

**See it.** https://noble-shape-staging.onrender.com/healthz; errors appear in
the team's Sentry project tagged with the environment.

## 5. Importing external data: College Scorecard and the program catalog

**What it is.** The app's schools and fields of study come from the U.S.
Department of Education's College Scorecard, not from an LLM. A pinned snapshot
is committed in `core/data/scorecard_2026/` (2,462 bachelor's-granting
institutions and 67,992 federal fields of study), prepared by
`scripts/prepare_scorecard.py`. `python manage.py import_scorecard` loads it in
one transaction: institutions upserted by federal UNITID, fields of study keyed
by school + four-digit CIP code + credential level, then
`apply_catalog_links` (reviewed official catalog links, applied without network
requests and without overwriting links an editor changed), `import_programs`
(specific BA/BS degree records) and `build_profiles()` for item 6. Missing
federal values import as NULL, never 0. `scripts/collect_program_links.py` and
`scripts/scan_school_catalogs.py` discover official catalog links offline; their
output is reviewed and committed, never fetched at deploy time.
College detail pages list each school's programs and link to verified
catalog pages where available. The old `/programs/` URL redirects to college
search and passes the search term to the major filter.

**See it.** The [Sprint 4 staging check](sprints/sprint-4.md) recorded 2,462
schools and 826 matches at `/colleges/?major=computer%20science`. Open a
college to inspect the programs behind the match. The [re-import test](../../core/test_scorecard.py)
checks that catalog links, saved schools and specific degrees survive a refresh.

### Data notes: the inputs to "Find similar"

The nationwide import joins institutions by federal UNITID. The November 2026
institution snapshot contains 2,462 schools. These are the seven inputs for
issue #16 and their non-missing counts in that release.

| Institution field | Meaning | Schools reporting |
| --- | --- | ---: |
| `enrollment_undergrad` | Undergraduate enrollment | 2,441 |
| `cost_attendance` | Cost of attendance, dollars | 2,253 |
| `admission_rate` | Admissions fraction | 1,704 |
| `completion_rate_150` | Completion within 150% of normal time, fraction | 2,256 |
| `median_earnings_10yr` | Median earnings ten years after entry, dollars | 2,260 |
| `ownership` | Public, private nonprofit, or private for-profit | 2,462 |
| `region` | Federal Scorecard REGION category | 2,462 |

The preparation script copies REGION from the federal institution ZIP in the
[College Scorecard release](https://ed-public-download.scorecard.network/downloads/Most-Recent-Cohorts-Institution_11022026.zip).
Use region and ownership as categories. Region codes 1–8 identify geographic
regions, 0 identifies US service schools, and 9 identifies outlying areas.
Missing values import as SQL NULL. Exactly 1,550 institutions report all seven
fields in this release. Schools with partial data can still be compared on their
shared reported features. Numerical zero is a valid reported value.

After migrating, run `python manage.py import_scorecard` to populate the region
on existing institution rows. Old and demo records without a sourced region can
keep NULL. The recommendation implementation still needs to normalize numeric
features, persist vectors during import, handle missing features, and return up
to ten schools with reasons based on the data. The deployment owner coordinates
the vector extension on CI and both Neon environments.

## 6. Find similar colleges (#16): retrieval over our own data with pgvector

**What it is.** `/colleges/<unitid>/similar/` lists up to ten schools most like
the one you picked, each with two or three plain reasons that show both
schools' real figures (for example, Harvard next to Yale shows "Similar size: 7,601 undergraduates (Yale
University: 6,758)"). Every college row and detail page links to it. No LLM is
involved.

**How it works.**

1. `core/similarity.py: build_profiles()` runs at the end of `seed` and
   `import_scorecard` (and by hand as `python manage.py build_similarity`),
   never per request. Each school gets an 18-number vector stored in
   `core.SimilarityProfile.vector` (pgvector, migration `0006` runs
   `CREATE EXTENSION IF NOT EXISTS vector`): the five numeric inputs above as
   z-scores (undergraduate size on a log scale), then one-hot ownership and
   region scaled so a category mismatch costs exactly 1.0.
2. Missing values: a missing figure is written as 0 in the vector only so
   pgvector can index the row. The `present` bitmask records which of the seven
   inputs were really reported, and everything after retrieval uses only the
   inputs **both** schools report. A school with fewer than three numeric
   inputs gets no profile and its page explains there is not enough data
   (141 of 2,462 schools in the November 2026 snapshot).
3. `similar_institutions(unitid, k=10, exclude_ids=..., filters=Q(...))` asks
   Postgres for the 1,000 nearest vectors by L2 distance (`<->`), then re-ranks
   them exactly: the root-mean-square gap over the shared inputs, skipping
   pairs that share fewer than three numeric inputs. Reasons are the shared
   inputs with the smallest gaps (within half a standard deviation where
   possible). Demo rows and federal rows are normalized and compared separately.
   On SQLite (local dev) the same re-ranking runs over every profile. Because
   the pgvector distance still sees the placeholders for missing values, the
   pool is deliberately large: in 150 random lookups it matched an exhaustive
   scan 149 times (a pool of 200 matched only 128).
4. The function is the shared engine for the AI shortlist check-up, which
   passes `exclude_ids` and `filters`.

**How to see it.** Open any college, then **Find similar**. With the federal
snapshot loaded, Yale returns Harvard, Dartmouth, Boston College, Brown and
Duke; Williams returns Amherst, Bowdoin and Bates. A lookup takes about 10 ms
locally.

**Deployment.** CI uses the `pgvector/pgvector:pg16` service image. The staging
and production Neon databases need the `vector` extension, which migration
`0006` creates (Neon supports it for the database owner role).

**Tests** (`core/test_similarity.py`): known neighbour order in a small fixture,
a missing value that is left out rather than treated as zero, the source school
never listed, the too-little-data message, `k`/`exclude_ids`/`filters`, demo and
federal rows kept apart, idempotent rebuilds, links from rows and detail pages,
and seed building profiles.

## 7. One-sentence college search (#38): structured LLM output drives app behavior

### Search walkthrough

A valid JSON response can still misread a student's priorities. For example,
turning “cheap” into an arbitrary dollar cap can hide every suitable college.
We separate the decision about which schools qualify from the decision about
which ones to show first.

Try this [evaluation case](../../ai/evals/search_parse.jsonl) in **Colleges**
while signed in.

> “private colleges in Pennsylvania or New Jersey under $50k
> total cost, not too hard to get into”

| Student's words | Expected behavior | What can go wrong |
| --- | --- | --- |
| “Pennsylvania or New Jersey” | Accept either state, then apply the other requirements. | Requiring both states would exclude every school. |
| “private” and “under $50k total cost” | Filter for private nonprofit colleges with reported cost of attendance up to $50,000. | Tuition alone omits other expenses. A missing cost cannot satisfy the cap. |
| “not too hard to get into” | Rank higher admission rates first with the `accessible` preference. | Inventing an admission-rate threshold would discard candidates. |

**Missing data changes the ranking.** With equal weights for low cost and
high earnings, a school reporting only cost has 50% coverage. A cost
percentile of 0.80 gets a coverage multiplier of 0.5 + 0.5 × 0.50 = 0.75,
so the school scores 0.80 × 0.75 = 0.60. A fully reported school
averaging 0.70 ranks ahead. The [ranking tests](../../core/test_ranking.py)
also check that a missing cost never makes a school look free.

**When no school qualifies**, the server tries relaxing one group of
constraints at a time and tells the student what changed. In the
[Massachusetts test](../../ai/test_views.py), no school meets a $20,000 cap.
The app keeps Massachusetts and ranks by lower cost. If every attempt fails,
it restores the original filters. A requested major stays in place throughout.

**What the evaluation measures.** Three runs of the 42-case
[parser evaluation](#10-an-evaluation-set-run-like-tests-44) passed 41, 42
and 41 cases. These checks compare the interpreted parameters with expected
values. Ranking, fallback behavior and citation checks have separate tests.
For wishes outside the catalog, see [web search](#9-wishes-no-filter-covers-68-web-search-verified-against-our-data).

### Implementation

1. **Client and model selection.** The server calls OpenRouter through
   [`complete_json()`](../../ai/client.py) using `OPENROUTER_API_KEY`.
   It requests JSON at temperature 0, validates it with `jsonschema` and
   retries once on invalid output. Logs record task, model, latency and
   outcome without the key.
   The one-sentence search uses its own model, `anthropic/claude-haiku-5.5`
   (`ai/search.py: SEARCH_MODEL`, override with `OPENROUTER_SEARCH_MODEL`).
   We compared five models on the same 88 prompts, including stress cases
   ([PR #103](https://github.com/animenzzz128/project-five-guys/pull/103)).
   Each score below counts passes out of 88 for **one run**.

   | Model | Run 1 | Run 2 | Median latency | 95th percentile |
   | --- | ---: | ---: | ---: | ---: |
   | gpt-4o-mini | 48 | 48 | 1.3 s | 2.3 s |
   | gemini-2.5-flash-lite | 51 | 51 | 0.7 s | 1.3 s |
   | deepseek-v4.1-flash | 60 | 59 | 1.4 s | 4.0 s |
   | gpt-6-luna | 58 | 56 | 2.1 s | 3.3 s |
   | **claude-haiku-5.5** | **60** | **60** | **1.1 s** | **2.1 s** |

   Haiku matched the best pass count in both runs with no malformed replies.
   Strict schema enforcement did not improve any model's pass count. We
   rewrote the prompt to classify each phrase once, then apply field rules.
   Haiku passed 63, 62 and 63 of the same 88 cases in three runs with the
   new prompt. The [42-case evaluation](#10-an-evaluation-set-run-like-tests-44)
   covers a different set of prompts, so its scores are tracked separately.

2. **Intent** (`ai/schemas/search_parse.json`, prompt in `ai/search.py`):
   `intent` (search, similar, name_lookup, out_of_scope); `must` = hard
   requirements (places, public/private, four-year/two-year, explicit limits
   such as "under $40k");
   `prefer` = soft preferences from a fixed list of ten factors with weight 1-3
   ("cheap" → `low_cost`, "grads earn well" → `high_earnings`, "most of all" →
   weight 3); `majors` in plain English; `similar_to_name`; `unsupported`.
   The prompt (rewritten for #87) first has the model go through the sentence
   phrase by phrase and put each phrase in exactly one place (place, numbered
   limit, type/tag, major, preference, similar school, web-search wish, or
   filler such as "best"/"good"), then gives the rules per field (direction
   words such as under/高于, size words without a number are preferences,
   pre-med is not a major) and eight worked examples. The examples use
   different wording from the evaluation cases.
3. **Server-side rules** (`ai/search.py: normalize()`): regions become states
   through the fixed table in `ai/regions.py`; unknown states and states with
   no colleges in our data are dropped; numbers are clamped; a minimum above
   its maximum drops both with a note; a major is kept only if our federal
   program data has a bachelor's field by that name; "colleges like X" becomes
   `similar_to=<unitid>` only when the name resolves to one college (used by
   Ask AI; since #109 the search page itself sends "like X" to Ask AI); a short
   name in a name search ("MIT") becomes the full name from `ai/names.py:
   ALIASES`.
   Since #104: a city is kept only if a listed college is there (in the data's
   own spelling, with "Saint"/"St." treated alike), else the search covers its
   state with a note; a city's own state is not also listed as a state; the
   student's own SAT score becomes the range ±100 around it (`SAT_WINDOW`),
   kept within 400-1600; an ACT-sized number is not read as an SAT score. The
   LLM never supplies a UNITID or a CIP code. The result is saved as
   `ai.SearchInterpretation` and the student lands on
   `/colleges/?<params>&interp=<id>`; out-of-scope sentences don't search.
4. **Recall** (`core/colleges.py: _candidates()`): the must filters (#7's
   `q, state, ownership, tuition_max, size_min, size_max` plus `max_cost,
   min/max_admit, min_earnings, min_completion`, and since #104 `city`
   (`City, ST`, repeatable), `degree` (bachelor/associate, from
   `predominant_degree`), `sat_min/sat_max`, `max_tuition_oos`, `max_debt`,
   `min_retention`), `major` (schools offering any
   matching federal bachelor's field, `core/ranking.py: match_majors()`) and
   `similar_to` (#16's `similar_institutions`), combined with AND, except that
   cities and states together are one place list ("Boston or anywhere in
   Maine"). Fewer than half the schools report an SAT average, so the SAT chip
   says "(schools reporting SAT)". A school
   that doesn't report a figure never matches a filter on it.
5. **Ranking** (`core/ranking.py: rank()`, default whenever preferences exist,
   `sort=match`): for each factor a school scores its percentile among the
   candidates that report that figure; its match is the weighted mean over the
   factors it reports, times `0.5 + 0.5 × coverage`, so a missing figure is
   never treated as 0 and a school with little data can't win on the one
   figure it reports. Similarity to "X" joins as one more signal. Ties break by
   name. Each row shows its two strongest reasons built from our figures
   ("Cost $26,000 · lower than 100% of matches"). Re-ranking is left for later;
   it would take `rank()`'s output as input.
6. **When nothing matches.** After a sentence, `ai/search.py: relax()` counts
   the matches first (`core/colleges.py: count_matches()`); at 0 it loosens
   the hard requirements one group at a time (size → admission rate → SAT →
   price → outcomes → cities widened to their states → states widened to their
   region → tags) until something matches. A
   single loosened limit becomes the matching preference at full weight, so "under
   $40k" turns into "lower cost first" and the closest schools still lead.
   Two-sided ranges are dropped as a pair. Name, ownership, degree type and majors never relax. The search box lists
   what was loosened and why. On a plain filter search the page still offers
   the requirements whose removal alone would bring results back, with counts.
   Every result also lists how it meets each hard requirement ("✓ In CA",
   "✓ Cost $32,000 ≤ $40,000", `core/colleges.py: must_reasons()`), before the
   preference reasons.
   When the sentence is too vague to set anything, the LLM may return
   `clarify` (a question and up to three rewrites); they show as buttons that
   run that sentence.
   **Place or name (#109).** `ai/search.py: readings()` offers the other
   readings when one is likely: a city or state that is also part of college
   names ("miami" → "Colleges in Miami, FL (8) · Colleges named Miami (9)"),
   unless written as a place ("in Miami"); a city name other states share
   ("Portland, OR" → "Portland, ME (2)"); a name search that is also a city or
   state ("Georgetown" → "Colleges in Georgetown, KY"). They are saved with the
   interpretation and shown as links, the current one marked. "Colleges like X"
   sets no filter on the search page: it shows a link that opens Ask AI with
   the sentence filled in. A name search with no result asks the shared
   matcher for close names (`core/colleges.py: _name_suggestions()`): with
   exactly one, the page searches for it and says "Showing results for
   Stanford University. Search instead for Standford" (`?exact=1` keeps what
   was typed); with several, it lists them as "Did you mean". A sentence that
   ends with nothing to filter by (out of scope, "like X", too vague, or the
   model unavailable) lands on `/colleges/?list=none`, which shows no colleges
   instead of all of them; the sidebar's filters drop `list=none`.
7. **Display.** Chips labelled **AI understood:** — solid for requirements,
   dashed "Prefers: …" for preferences; each removes only itself. The search
   box shows the sentence and **Can't filter by**. `{% ai_interpretation %}`
   (`ai/templatetags/ai_search.py`) reads `interp` only when it belongs to the
   viewer, so a shared link never shows someone else's sentence.

**School names (#109).** Ask AI and the search resolve a typed name with one
matcher, `ai/names.py: match_school()` (moved from `ai/rag.py`, which still
re-exports it). In order: a short name from `ALIASES` or the exact name; for a
name that spells out a generic word ("Miami University"), the colleges whose
name starts with it, so word order counts; then the colleges whose names
contain every distinctive word. It never picks for the student when the name
is shared: if another college's name starts with what was typed ("Miami",
"Washington"), the candidates are listed instead. When nothing matches,
misspelled words are corrected against the words college names use
(`difflib`, character-level, no model call) and the results come back as
suggestions only (`Match.fuzzy`).

**Searchable traits (tags).** `must.tags` lets the LLM name fixed traits —
city, suburb, town, rural, liberal arts, religious, not religious, HBCU — and
`core/tags.py` maps each to one query over a federal field (LOCALE, CCBASIC,
RELAFFIL, HBCU from the same Scorecard institution release, file
`traits.csv.gz`). The LLM never decides which school qualifies. A school that
does not report the field never matches. Until the traits are imported, a tag
shows under **Can't filter by** ("not loaded in our data yet") instead of
emptying the list. For wishes such as beach access,
[web search](#9-wishes-no-filter-covers-68-web-search-verified-against-our-data)
can suggest colleges with citations.

**Failure handling.** If parsing fails, [the view](../../ai/views.py)
expands known aliases and tries a direct name match. For example, “MIT”
resolves to Massachusetts Institute of Technology when the model is offline.
Expanding the alias first prevents substring matches such as Smith and Mitchell.
If no name matches, the app keeps the sentence, shows no results and offers
manual filters. When the daily allowance runs out, it shows a quota message
and keeps the filters available. See [fallback tests](../../ai/test_search_names.py).

**How to see it.** Log in, open **Colleges**, type a sentence or click an
example. To reproduce the full search locally, run
`python manage.py import_scorecard` to load the federal snapshot.

**Tests** (`ai/tests.py`, `ai/test_search.py`, `ai/test_views.py`,
`core/test_ranking.py`, `core/test_ai_filters.py`, `core/test_more_filters.py`,
`ai/test_search_filters.py`, `ai/test_names.py`, `ai/test_search_names.py`). The LLM is always mocked:
`ai.testing.fake_ai([...])` replaces the single network call with scripted
replies (dicts, raw strings or exceptions), so CI never calls OpenRouter and
needs no key. Covered: the client (success, missing key, timeout, non-2xx,
retry, invalid twice, key never logged); normalization (must/prefer split,
regions, invalid states, clamping, min > max, majors found / not found,
`similar_to_name` found / not found / ambiguous); ranking (factor direction,
missing data, weights, coverage, ties, reasons); the view (acceptance
sentence, "cheap" ranks instead of excluding, majors, out-of-scope, empty and
too-long input, both fallbacks, the limit, logged-out redirect, another user's
`interp`, chip removal, pagination of ranked results, relax suggestions). Not
tested automatically: the real model's choices; that is what the evaluation
set (item 10) is for.

## 8. Per-user daily AI usage limits (#49)

**What it is.** Every LLM request goes through `ai.client.complete_json`, which
calls `ai.usage.check_and_record(user, task)` right before the request leaves
the server. That function locks the user's row, counts the user's `AIUsage`
rows since 00:00 UTC, and either records one more row or raises
`AILimitReached`. All tasks share `AI_DAILY_LIMIT` (default 30); a task can get
its own limit with `AI_DAILY_LIMIT_<TASK>` and is then counted on its own. Chat has its
own default (60 a day, `AI_DAILY_LIMIT_CHAT`) because one question makes two or
three calls. A request that fails before reaching the model (no API key, empty
or too-long input) records nothing; one that is sent counts even if OpenRouter
then fails, so retrying cannot bypass the limit. `AI_DAILY_LIMIT=0` shows "AI
search is turned off". `python manage.py prune_ai_usage` deletes rows older
than 30 days. `/colleges/` shows how many AI searches are left, and
once they are used up it says when they reset while the plain filters keep
working. Staff see every request under **AI usage** in the Django admin.

**Why.** It keeps the OpenRouter bill bounded and one runaway user (or script)
from using everyone's capacity, and it gives the rest of the AI features (resume
import, chat) the same guard for free.

**Tests.** `ai/test_usage.py`: under, at and past the limit, per-user counts,
the UTC daily reset, shared vs per-task limits, a missing key using nothing,
and the messages on `/colleges/`.

## 9. Wishes no filter covers (#68): web search, verified against our data

**What it is.** Item 7 can only express what our data has columns for. A
sentence such as "public colleges in California with great food" used to set
CA + public and list "great food" under *Can't filter by*; "colleges with the
best dining food" listed every college. Now each such wish is looked up on the
web and turned into a short list of colleges **from our own data**, each with a
one-line reason and a link to its source.

**How it works.**
1. `search_parse` also returns an English `search_phrase` per unsupported wish
   ("食堂要好吃" → "great campus dining food").
2. `ai/web_search.py` builds a question from the phrases and the parsed
   state / public-private filters (never the student's raw sentence: a probe
   showed the model searching the literal word "Wish" and returning Disney
   cruise ships) and sends it to `perplexity/sonar`, a web-search model, through
   the same OpenRouter client (`complete_json_cited`, which also returns the
   URLs the model actually retrieved, its `url_citation` annotations).
3. The server keeps a college only if **(a)** it resolves to exactly one row in
   our list, by website domain against `school_url`, else by exact normalized
   name, never fuzzily (so "Los Angeles" cannot turn UCLA into Cal State LA);
   **(b)** its source URL is one the model retrieved; **(c)** it still meets
   state and ownership filters in our data. The results page then applies
   the remaining catalog filters. We keep up to 10 unique colleges.
4. The reply is cached per (phrases, filters) for 7 days (`WebSearchCache`);
   results and a status (found / none / unavailable / limit) are stored on the
   student's `SearchInterpretation`, so reopening a link never calls the model.
5. `/colleges/` limits the list to those colleges (`web=<interp>`, only for its
   owner) with a **Web source** badge, the reason and a `nofollow` link; a
   "Web: …" chip removes the limit. With nothing else to filter by, an empty web
   result shows an honest message instead of every college. If the web model
   fails, the other filters still apply.

The web only decides *which* colleges and gives a reason and a link; every
figure on the page still comes from College Scorecard.

**Design decisions (from prototypes).** Exact name matching resolved 6 of 15
names the model returned; domain-first matching resolved 51 of 52. We measured
an embedding cache for paraphrased wishes and rejected it for now: "the worst
campus dining food" scored 0.867 against "the best…", higher than every true
paraphrase, so no threshold works ([#71](https://github.com/animenzzz128/project-five-guys/issues/71)).
Cost ≈ $0.0055 per web call, 2–6 s.

**Where.** `ai/web_search.py`, `ai/schemas/web_search.json`, `ai/client.py`
(`complete_json_cited`), `ai/models.py` (`WebSearchCache`, `web_status`,
`web_results`), `ai/views.py`, `core/colleges.py`, `core/templates/core/colleges.html`,
`ai/templates/ai/search_box.html`. Tests: `ai/test_web_search.py` (resolution,
citations, filters, cache, failures), `ai/test_web_display.py` (page, chip,
ordering, another user).

## 10. An evaluation set run like tests (#44)

**What it is.** Unit tests mock the model, so they can't say whether the model
understands students. `python manage.py ai_eval <task>` runs a task's real
pipeline (real model plus our server rules) over `ai/evals/<task>.jsonl`,
compares only the keys each case expects (numbers within ±15%, lists as sets,
`_includes` / `_any` / `_excludes` / `_at_least` / `_at_most` / `absent`),
prints PASS/FAIL with what differed, and exits non-zero below `--min-score`
(default 0.8). Tasks register a runner in `ai/evals/registry.py`.

| Task | Cases | Covers | Latest score |
| --- | --- | --- | --- |
| `search_parse` | 42 | Chinese input, vague words, preferences vs. requirements, majors, explicit limits, "colleges like X" (known / unknown), name lookup, out of scope, unsupported wishes, regions; since #87 also regional nicknames, "best colleges in <state>", 高于, size words next to a school type, pre-med, two majors in one phrase; since #104 cities and metro areas, a city plus a state, the student's own SAT, four-year / community college, out-of-state tuition, debt, retention; since #109 short names (MIT, ucla), a name that is also a city (Georgetown), a city with its state named (Portland, Maine) | **1.00** (42/42) in 1 of 3 runs and 0.98 (41/42) in two, 2026-12-11, claude-haiku-5.5; the one miss each time was "art and design" getting no major. #104: 38/38 in 2 of 3 runs. Before #104: 28/28 in 3 of 3 runs on the first 28 (gpt-4o-mini with the old prompt: 17/20 on the first 20) |
| `web_search` | 6 | dining, weather + football, LGBTQ+ friendly, surfing (Chinese), filters respected, a wish nothing fits | **1.00** (6/6), 2026-12-01 |

**What it found.** The first `search_parse` run scored 0.70. It caught: "West
Coast" mapped to the Mountain West region; "small" / "big" / "学生人数不要太多"
becoming hard size limits; "earn over $80,000" not becoming a minimum; the
model nesting `majors` inside `must` and inventing a preference factor called
`unsupported`, each of which failed the whole sentence. We fixed the prompt
(West Coast → pacific, size words are preferences, earnings wording) and made
the server tolerant (nested majors are merged; unknown factors are dropped
instead of rejecting the reply). Still failing sometimes: "small" / "big" read
as hard limits, and "hard to get into" becoming an admission-rate cap; the same
sentence can pass on one run and fail on the next even at temperature 0, which
is why this is a score, not a unit test.

**How to run.** Needs `OPENROUTER_API_KEY` and the Scorecard data loaded;
about 35 s and $0.01 for `search_parse`, $0.04 for `web_search`. CI never runs
it; `ai/test_eval.py` tests the harness, the comparison rules and that every
case only expects keys the runner reports, with `fake_ai`.

## 11. Measured performance: one cache check per page (#86)

**The problem.** `/colleges/` felt slow on staging. Counting queries showed why:
each college card shows "reach / target / likely", which calls
`compass.benchmarks()`, and that function ran a `COUNT` + `MAX(updated_at)`
query every time to see whether its cached percentiles were stale. One page ran
70 queries, 66 of them this same check; on staging (Render in Oregon, Neon in
us-east-2) each is a round trip of about 60 ms.

**The fix.** A small middleware, `core.compass.BenchmarksOncePerRequest`
(registered in `config/settings.py`), marks each request with a `ContextVar`.
`benchmarks()` checks the data stamp on its first call in a request and reuses
the cached values for every later card. Outside a request (shell, management
commands such as `import_scorecard`, tests) it still checks on every call, so
fresh data is never hidden; the next request after an import sees it.

**Measured.** With Django's query capture on the full Scorecard data, second
page load:

| Page | Before | After |
| --- | --- | --- |
| `/colleges/` | 70 queries (66 checks) | 5 queries (1 check) |
| `/` | 29 queries (25 checks) | 5 queries (1 check) |

**Tests.** `core/test_compass.py` → `BenchmarksPerRequestTests`: with 30 schools
on the page, `/colleges/` and `/` each run exactly one check; after a new school
is added, the next request's benchmarks include it. A change that brings back
one check per card fails CI.

**See it.** `python manage.py test core.test_compass`; or open `/colleges/` with
`DEBUG=True` and count queries.

## Testing strategy

**Levels.** On December 11, `main` at `4b77595` passed 646 unit/integration tests
and 7 browser tests (653 total) in [CI run 48925971630](https://github.com/animenzzz128/project-five-guys/actions/runs/48925971630).
The catalog collector tests run separately when their workflow is triggered.

| Level | What it covers | Where |
| --- | --- | --- |
| Unit | Pure logic with no web request: search normalization and the LLM client, web-search resolution and citation checks, the evaluation harness, preference ranking and percentiles, similarity vectors and reasons, Sentry scrubbing, the search model setting, the new search fields, school-name matching (word order, shared names, typos) | `ai/tests.py`, `ai/test_search.py`, `ai/test_web_search.py`, `ai/test_eval.py`, `ai/test_search_model.py`, `ai/test_search_filters.py`, `ai/test_names.py`, `core/test_ranking.py`, `core/test_similarity.py`, `config/tests.py` |
| Integration (Django test client + database) | Views, forms, permissions and data rules end to end inside Django: sign-up/log-in, dashboard, A/B counting and `/stats`, filters, shortlist ownership and confirmation, imports and re-imports, the AI search view and its fallbacks, the city/SAT/degree/tuition/debt/retention filters, place-or-name readings, "Did you mean", the Ask AI handoff, one search per click, Ask AI, the admission outlook | `accounts/tests.py`, `abtest/tests.py`, `core/tests.py`, `core/test_colleges.py`, `core/test_shortlists.py`, `core/test_scorecard.py`, `core/test_catalog_links.py`, `core/test_ai_filters.py`, `core/test_more_filters.py`, `core/test_admissions.py`, `core/test_student_admissions.py`, `core/test_activity_admissions.py`, `ai/test_views.py`, `ai/test_web_display.py`, `ai/test_search_names.py`, `ai/test_search_once.py`, `ai/test_rag.py`, `ai/test_hybrid.py` |
| End to end (real browser) | Flows that need a browser and accessibility (item 3) | `e2e/tests.py` |
| Offline script tests | Catalog collectors on small inline HTML samples, network calls mocked | `script_tests/` (own workflow) |

CI runs the integration tests against PostgreSQL with pgvector, the same engine
as production; locally they can also run on SQLite.

**What we mock.**
- **The LLM.** Tests never call OpenRouter. `ai.testing.fake_ai([...])` replaces
  the client's single network function with scripted replies (dicts, raw text or
  exceptions); client tests patch `requests.post` to simulate timeouts, HTTP
  errors, errors inside a 200 response and malformed replies. A view test also
  clears `OPENROUTER_API_KEY` and asserts no request is made, so a developer's
  local key can never be used by the suite.
- **Sentry.** Off in tests (no DSN); `config/tests.py` captures what the SDK
  would send through an in-memory transport and checks each channel.
- **External websites.** Catalog collectors are tested on inline HTML samples with
  their network calls mocked; the
  Scorecard data is a committed snapshot, so no test downloads anything.

**What we don't test automatically, and why.**
- **The real model's judgement** (whether a sentence is understood well, whether
  the web finds good colleges). It is non-deterministic and costs money; it is
  measured by the [on-demand evaluations](#10-an-evaluation-set-run-like-tests-44).
- **The deployment itself.** Render builds are checked by `/healthz` and a manual
  smoke test on staging before production is promoted.
- **Visual design** beyond axe and the phone-width check: reviewed by eye on
  staging.
- **Performance with the full dataset on Render.** Tracked with the data load in
  [#47](https://github.com/animenzzz128/project-five-guys/issues/47). The number
  of queries per page is tested (item 11); page time on Render is not, because it
  depends on network latency and free-tier cold starts.


## 12. Hybrid Ask AI (#77)

The existing signed-in **Ask AI** navigation tab (/chat/) remains the only AI chat UI. There is no new proactive shortlist advisor. The route schema explicitly describes scope, operation, metric, knowledge topic, optional profile/preferences, and follow-up. User-selected preferences are saved only through a validated POST form; session state stores query descriptors, not stale copies of records.

**Retrieval:** the full authorized shortlist is used for count, extrema, ranking, budget, saved-preference and SAT/ACT comparisons. Named sub-scopes must resolve within that user's list. A bounded factual context never purports to cover all schools; oversized qualitative questions ask for a narrower scope. Structured search and the existing numeric pgvector similarity engine remain available. Program retrieval searches available catalog text and ranks lexical matches; missing catalog fields remain unknown. Current public questions may retrieve provider-cited web summaries. For named-school web retrieval, only public school names/domains and allowlisted public topics go to the web model, and the server checks official domain plus provider citation membership. General find-schools search reuses the existing verified web lookup and stored interpretation links. All chat calls use the chat quota, including the reused search parser.

**Grounding:** deterministic computations cite field-specific college records and a whole-scope summary. Generated numeric clauses are checked against the adjacent cited school/field; unsupported or uncited numbers trigger an unverified fallback. This is not full semantic entailment: a valid web citation does not independently verify the excerpt or every nonnumeric assertion. No admission probability is predicted. The numeric similarity vector is separate from public program text embeddings. Optional semantic retrieval uses the OpenRouter embeddings endpoint with openai/text-embedding-3-small (1536 dimensions) and pgvector cosine distance, restricted to the same school scope; reciprocal rank fusion combines it with lexical retrieval. Content hashes invalidate stale vectors. The index is built by an explicit maintenance command, never by a chat request. It does not include student data. Enable ASK_AI_SEMANTIC_RETRIEVAL=1 only after applying migrations and indexing. If the index is unavailable, keyword retrieval remains available.

**Evaluation:** unit tests use fake_ai; they never hit the network. On staging, use a dedicated eval account with 12+ saved colleges and real model credentials:
`python manage.py chat_eval --user <eval-user> --cases ai/evals/shortlist.jsonl --min-score 0.8`
The eval command derives expected extrema and counts from the account's current database records. Run the general chat eval separately. Live results are recorded below. Migration 0004_hybrid_chat merges the earlier 0003_chat and 0003_web_search branches.

**Time and allowance budget:** every model request in one question, retries included, shares a 60 s deadline (`ai.client.deadline`; gunicorn kills a request at 90 s, #65). The route call is tried once. Web search gets 20 s and, like official-site search and embeddings, runs only when 12 s and one call of allowance would still be left for the answer. The chat checks the student can afford the question before spending anything. An answer that fails the numeric check gets one retry with the reason; a second failure shows the sources with "could not verify".

**Live evaluation, 2026-12-03** (real model `openai/gpt-4o-mini` + `perplexity/sonar`; same code as this PR; real College Scorecard import of 2,462 colleges; dedicated `eval-chat` account with 15 saved colleges, a made-up profile and preferences; run locally because the free Render plan has no shell):

| Set | First run | After fixes | Remaining failures |
|---|---|---|---|
| `ai/evals/chat.jsonl` (17 cases) | 39/45 checks = 87% | **42/43 = 98%** | "Does Bowdoin have good dorms?": the answer correctly says our data has no dorm information but cites no college, so the `schools` check fails |
| `ai/evals/shortlist.jsonl` (4 cases) | 18/20 = 90% | **18/20 = 90%** | "highest earnings / graduation rate" routed as `rank` instead of `max`; the server-computed answer is still correct (it lists the whole ranking with the top school first) |

What the first run found and how it was fixed: (1) numbers written without a citation were refused, now retried once with the reason; (2) the 1% money tolerance let a neighbouring school's figure pass (`$41,664` for `$41,373`), so only round numbers (`$38.5k`, `$41,000`) may differ from the source, by half their rounding unit; (3) plain figure questions sometimes asked for web search and a catalog quote check, so a question with a metric now skips both; (4) a made-up college was routed out of scope, now it is a `school_facts` question that says we don't have it. Latency over 21 questions: median 2.3 s, mean 3.4 s, max 8.4 s; 1 to 4 model calls per question.

Related #10 (separate shortlist-page Q&A) and #12 (site-wide preference/search integration) remain separate.

For semantic retrieval staging setup, run `python manage.py build_program_embeddings --limit 100 --dry-run`, then `python manage.py build_program_embeddings --limit 100` with authorized provider credentials. Use `--school <UNITID>` for a bounded pilot. Repeated runs skip unchanged records. The actual staging index has not been built in this PR; no coverage or live embedding quality score is claimed.

## 13. Admission outlook (experimental)

**What it is.** From the signed-in student's own profile: a 2019 SAT/GPA model
for Yale, USC and Brown, and an activity-role extension for Yale and Brown. Each
result uses the labels **Estimated admission probability** and **Estimated
range**, with plain factor explanations and an adjacent warning that the model
is experimental and not validated as the student's current admission
probability. The range describes variation between refitted historical-sample
models, not a validated interval for a personal admission chance. #101 and #105
stay open for the missing validation and broader activity/honor evidence. Code in
`core/admissions.py`, `core/student_admissions.py`, `core/activity_admissions.py`
and `core/admission_views.py`; models are built by the scripts in `scripts/`.
Method, coefficients, validation and limits: `docs/admissions-model.md`,
`docs/admissions-sat1600.md`, `docs/admissions-activities.md`.
[PR #98](https://github.com/animenzzz128/project-five-guys/pull/98).

**See it.** `/admissions/`, or a college page → **Admission outlook**.
Tests: `core/test_admissions.py`, `core/test_student_admissions.py`,
`core/test_activity_admissions.py`, plus browser flows in `e2e/tests.py`.
