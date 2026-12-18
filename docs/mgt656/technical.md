# Technical challenges and testing

Admit Compass uses Django and PostgreSQL (Neon) on Render. Staging and
production use separate databases. See [deployment instructions](../../DEPLOY.md).

## Technical highlights

| Challenge | Design decision | How to verify |
| --- | --- | --- |
| [Natural-language search](#1-natural-language-college-search) | The model separates requirements from preferences in English or Chinese. Django filters schools, ranks them by reported data and explains any relaxed limits. | Sign in at `/colleges/`. Try “cheap colleges in Texas”, then add a dollar limit. Compare the preference and filter chips. |
| [Grounded answers](#3-hybrid-rag--verified-web-retrieval) | Ask AI computes counts and extrema over the full authorized shortlist and checks generated figures against cited records. | Save two schools with different costs. In `/chat/`, ask “Which of my saved colleges has the lowest total cost?” Compare the answer with the cited records. |
| [Repeatable data imports](#5-external-data-integration) | Stable federal identifiers let us update 2,462 colleges and 67,992 fields of study while preserving saved choices. | Filter by major in `/colleges/`, open a school and inspect its programs. [Import tests](../../core/test_scorecard.py) check what happens on a second import. |

| Guide | Topics |
| --- | --- |
| [Part 1. AI and search](#part-1-ai-and-intelligent-search) | [College search](#1-natural-language-college-search) · [Model evaluation](#2-ai-model-evaluation--prompt-engineering) · [Ask AI and web retrieval](#3-hybrid-rag--verified-web-retrieval) · [Similarity](#4-vector-based-college-similarity) |
| [Part 2. Data and backend](#part-2-data-and-backend-engineering) | [Imports](#5-external-data-integration) · [Admission estimates](#6-experimental-admission-prediction) · [Performance](#7-database-performance-optimization) |
| [Part 3. Engineering and delivery](#part-3-software-engineering-and-delivery) | [CI/CD](#8-continuous-integration-and-deployment) · [Browser tests](#9-end-to-end-testing-and-accessibility) · [Monitoring](#10-error-tracking-and-health-monitoring) |
| [Part 4. Testing strategy](#part-4-testing-strategy) | Coverage by level, mocked services, and manual checks |

## Part 1. AI and Intelligent Search

### 1. Natural Language College Search

**Technical challenge**

We translate English and Chinese queries into structured search criteria using an LLM, separating hard constraints from weighted preferences. Our database handles filtering and ranking using percentiles and a coverage penalty for missing data. When no colleges match, the system progressively relaxes constraints and explains each adjustment. School-name disambiguation, spelling correction, and non-AI fallbacks improve reliability.

**Implementation:** [`ai/search.py`](../../ai/search.py), [`core/colleges.py`](../../core/colleges.py), [`core/ranking.py`](../../core/ranking.py), [`ai/names.py`](../../ai/names.py)

**PRs:** [#39](https://github.com/animenzzz128/project-five-guys/pull/39), [#45](https://github.com/animenzzz128/project-five-guys/pull/45), [#46](https://github.com/animenzzz128/project-five-guys/pull/46), [#62](https://github.com/animenzzz128/project-five-guys/pull/62), [#94](https://github.com/animenzzz128/project-five-guys/pull/94), [#106](https://github.com/animenzzz128/project-five-guys/pull/106), [#110](https://github.com/animenzzz128/project-five-guys/pull/110)

**How to verify:** Sign in, open `/colleges/`, and search for “Affordable private colleges in California with high graduate earnings.” Inspect the interpreted filters, preference chips, and ranking explanations.

### 2. AI Model Evaluation & Prompt Engineering

**Technical challenge**

We compared five LLMs across 88 evaluation cases, measuring interpretation accuracy, response reliability, and latency. We selected Claude Haiku 5.5 and redesigned the prompt to classify each phrase before extracting search parameters. Our separate 42-case parser evaluation achieved 41/42, 42/42, and 41/42 across three runs. Automated regression tests complement these live evaluations using mocked model responses.

**Implementation:** [`ai/search.py`](../../ai/search.py), [`ai/client.py`](../../ai/client.py), [`ai/evals/registry.py`](../../ai/evals/registry.py), [`ai/evals/search_parse.jsonl`](../../ai/evals/search_parse.jsonl)

**PRs:** [#75](https://github.com/animenzzz128/project-five-guys/pull/75), [#94](https://github.com/animenzzz128/project-five-guys/pull/94), [#103](https://github.com/animenzzz128/project-five-guys/pull/103), [#106](https://github.com/animenzzz128/project-five-guys/pull/106), [#110](https://github.com/animenzzz128/project-five-guys/pull/110)

**How to verify:** Review the benchmark results in [#103](https://github.com/animenzzz128/project-five-guys/pull/103) or run `python manage.py ai_eval search_parse` with the Scorecard dataset and a configured OpenRouter API key. The command makes paid model calls.

### 3. Hybrid RAG & Verified Web Retrieval

**Technical challenge**

Ask AI combines structured database queries, keyword retrieval, and cited web search to answer college-related questions. The server checks numerical claims against source records. For preferences outside the catalog, such as campus dining, it verifies school identities, retrieved URLs, and applicable filters. Per-user quotas, transactional locking, and timeouts control API costs and concurrent usage.

**Implementation:** [`ai/rag.py`](../../ai/rag.py), [`ai/hybrid.py`](../../ai/hybrid.py), [`ai/web_search.py`](../../ai/web_search.py), [`ai/usage.py`](../../ai/usage.py), [`ai/chat_views.py`](../../ai/chat_views.py)

**PRs:** [#60](https://github.com/animenzzz128/project-five-guys/pull/60), [#66](https://github.com/animenzzz128/project-five-guys/pull/66), [#72](https://github.com/animenzzz128/project-five-guys/pull/72), [#73](https://github.com/animenzzz128/project-five-guys/pull/73), [#74](https://github.com/animenzzz128/project-five-guys/pull/74), [#78](https://github.com/animenzzz128/project-five-guys/pull/78)

**How to verify:** Save two colleges, then ask “Which of my shortlisted colleges has the lowest total cost?” in `/chat/` and inspect the cited records. Search for “California public colleges with great dining food” in `/colleges/` to inspect web sources.

### 4. Vector-Based College Similarity

**Technical challenge**

We represent each college as an 18-dimensional vector combining standardized numerical features and categorical attributes. PostgreSQL and pgvector retrieve up to 1,000 candidates. We rerank them using only features both colleges report. In 150 sampled lookups, the results matched exhaustive search 149 times.

**Implementation:** [`core/similarity.py`](../../core/similarity.py), [`core/models.py`](../../core/models.py), [`core/test_similarity.py`](../../core/test_similarity.py)

**PRs:** [#32](https://github.com/animenzzz128/project-five-guys/pull/32)

**How to verify:** Open a college's detail page, select **Find similar**, and compare the figures shown for the original school and each recommendation.

## Part 2. Data and Backend Engineering

### 5. External Data Integration

**Technical challenge**

We import 2,462 colleges and 67,992 fields of study from College Scorecard. Stable federal identifiers let us refresh records in one transaction while preserving saved schools and reviewed catalog links. Missing values remain null so they cannot be mistaken for zero.

**Implementation:** [`core/management/commands/import_scorecard.py`](../../core/management/commands/import_scorecard.py), [`core/management/commands/apply_catalog_links.py`](../../core/management/commands/apply_catalog_links.py), [`core/test_scorecard.py`](../../core/test_scorecard.py)

**PRs:** [#24](https://github.com/animenzzz128/project-five-guys/pull/24), [#28](https://github.com/animenzzz128/project-five-guys/pull/28), [#52](https://github.com/animenzzz128/project-five-guys/pull/52)

**How to verify:** Filter by computer science in `/colleges/` and open a college to inspect its programs. The [Sprint 4 check](sprints/sprint-4.md) found 826 matches. Run `python manage.py test core.test_scorecard` to verify repeat imports.

### 6. Experimental Admission Prediction

**Technical challenge**

We use self-reported 2019 SAT and GPA data to model historical outcomes for Yale, USC, and Brown. Repeated fits show how sensitive estimates are to the sample. A separate experiment explores activity roles for Yale and Brown. These estimates have not been validated as current individual admission probabilities.

**Implementation:** [`core/student_admissions.py`](../../core/student_admissions.py), [`core/activity_admissions.py`](../../core/activity_admissions.py), [`core/admission_views.py`](../../core/admission_views.py)

**PRs:** [#98](https://github.com/animenzzz128/project-five-guys/pull/98)

**How to verify:** Sign in with a profile containing SAT and GPA, open `/admissions/`, and inspect the estimated range, contributing factors, and [model limitations](../admissions-sat1600.md).

### 7. Database Performance Optimization

**Technical challenge**

Each college card used to query the database to check whether cached benchmarks were stale. Middleware now performs that check once per request. On a repeat page load with the full dataset, query counts fell from 70 to 5 on `/colleges/` and from 29 to 5 on the home page.

**Implementation:** [`core/compass.py`](../../core/compass.py), [`config/settings.py`](../../config/settings.py), [`core/test_compass.py`](../../core/test_compass.py)

**PRs:** [#89](https://github.com/animenzzz128/project-five-guys/pull/89)

**How to verify:** Run `python manage.py test core.test_compass.BenchmarksPerRequestTests` to confirm one check per page and verify that the next request picks up new data.

## Part 3. Software Engineering and Delivery

### 8. Continuous Integration and Deployment

**Technical challenge**

GitHub Actions runs linting, migration checks, and Django tests against PostgreSQL with pgvector. After checks pass on `main`, Render deploys staging automatically. The build runs migrations and seeds demo accounts. Production uses a separate Neon database and requires manual promotion after staging verification.

**Implementation:** [`.github/workflows/ci.yml`](../../.github/workflows/ci.yml), [`render.yaml`](../../render.yaml), [`build.sh`](../../build.sh)

**PRs:** [#30](https://github.com/animenzzz128/project-five-guys/pull/30), [#32](https://github.com/animenzzz128/project-five-guys/pull/32), [#52](https://github.com/animenzzz128/project-five-guys/pull/52)

**How to verify:** Inspect the `test` job in a pull request's **Checks** tab. Compare the staging trigger in `render.yaml` with the [production and rollback steps](../../DEPLOY.md#production-sprint-2).

### 9. End-to-End Testing and Accessibility

**Technical challenge**

Playwright runs seven browser tests covering A/B assignment and counting, mobile layout, signed-in workflows, and admission estimates. Axe scans public pages for accessibility issues. Any new serious or critical violation fails the CI job.

**Implementation:** [`e2e/tests.py`](../../e2e/tests.py), [`.github/workflows/ci.yml`](../../.github/workflows/ci.yml)

**PRs:** [#30](https://github.com/animenzzz128/project-five-guys/pull/30), [#98](https://github.com/animenzzz128/project-five-guys/pull/98)

**How to verify:** Open the `e2e + accessibility` job in a pull request's **Checks** tab to see the browser test results.

### 10. Error Tracking and Health Monitoring

**Technical challenge**

Render probes `/healthz` to check database connectivity. Django returns HTTP 503 when the database query fails. When Sentry is enabled, our filters remove request bodies, query strings, cookies, headers, and stack-frame variables and redact email addresses before events leave the app.

**Implementation:** [`core/views.py`](../../core/views.py), [`config/sentry.py`](../../config/sentry.py), [`config/settings.py`](../../config/settings.py), [`config/tests.py`](../../config/tests.py)

**PRs:** [#30](https://github.com/animenzzz128/project-five-guys/pull/30)

**How to verify:** Open [staging health](https://noble-shape-staging.onrender.com/healthz) and check for `"status": "ok"`. Review the privacy tests in `config/tests.py` to see which fields are removed.

## Part 4. Testing Strategy

**Levels.** On December 11, `main` at `4b77595` passed 646 unit/integration tests
and 7 browser tests (653 total) in [CI run 48925971630](https://github.com/animenzzz128/project-five-guys/actions/runs/48925971630).
The catalog collector tests run separately when their workflow is triggered.

| Level | What it covers | Where |
| --- | --- | --- |
| Unit | Pure logic with no web request: search normalization and the LLM client, web-search resolution and citation checks, the evaluation harness, preference ranking and percentiles, similarity vectors and reasons, Sentry scrubbing, the search model setting, the new search fields, school-name matching (word order, shared names, typos) | `ai/tests.py`, `ai/test_search.py`, `ai/test_web_search.py`, `ai/test_eval.py`, `ai/test_search_model.py`, `ai/test_search_filters.py`, `ai/test_names.py`, `core/test_ranking.py`, `core/test_similarity.py`, `config/tests.py` |
| Integration (Django test client + database) | Views, forms, permissions and data rules end to end inside Django: sign-up/log-in, dashboard, A/B counting and `/stats`, filters, shortlist ownership and confirmation, imports and re-imports, the AI search view and its fallbacks, the city/SAT/degree/tuition/debt/retention filters, place-or-name readings, "Did you mean", the Ask AI handoff, one search per click, Ask AI, the admission outlook | `accounts/tests.py`, `abtest/tests.py`, `core/tests.py`, `core/test_colleges.py`, `core/test_shortlists.py`, `core/test_scorecard.py`, `core/test_catalog_links.py`, `core/test_ai_filters.py`, `core/test_more_filters.py`, `core/test_admissions.py`, `core/test_student_admissions.py`, `core/test_activity_admissions.py`, `ai/test_views.py`, `ai/test_web_display.py`, `ai/test_search_names.py`, `ai/test_search_once.py`, `ai/test_rag.py`, `ai/test_hybrid.py` |
| End to end (real browser) | Flows that need a browser and accessibility ([section 9](#9-end-to-end-testing-and-accessibility)) | `e2e/tests.py` |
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
  measured by the [on-demand evaluations](#2-ai-model-evaluation--prompt-engineering).
- **The deployment itself.** Render builds are checked by `/healthz` and a manual
  smoke test on staging before production is promoted.
- **Visual design** beyond axe and the phone-width check: reviewed by eye on
  staging.
- **Performance with the full dataset on Render.** Tracked with the data load in
  [#47](https://github.com/animenzzz128/project-five-guys/issues/47). The number
  of queries per page is tested ([section 7](#7-database-performance-optimization)); page time on Render is not, because it
  depends on network latency and free-tier cold starts.
