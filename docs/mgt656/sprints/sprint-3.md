# Sprint 3 — compare colleges and strengthen AI search

**Team** noble-shape · **App** Admit Compass · **Deadline** December 2, 2026

## Goal

Make the core discovery flow usable on staging: search real college data, save a private shortlist, and compare schools side by side. Improve one-sentence AI search and start grounded Q&A about schools and shortlists.

## What shipped

- **Core features.** The redesign and side-by-side comparison shipped in [PR #61](https://github.com/animenzzz128/project-five-guys/pull/61), closing [story #9](https://github.com/animenzzz128/project-five-guys/issues/9). Browse, shortlist, Find Similar, and the program catalog still use the pinned College Scorecard snapshot of 2,462 schools and 67,992 federal fields of study. Search gained campus-setting, liberal-arts, religious-affiliation, and HBCU filters in [PR #63](https://github.com/animenzzz128/project-five-guys/pull/63).
- **AI feature.** One-sentence search at `/colleges/` uses server-side OpenRouter calls and validated structured output. [PRs #72](https://github.com/animenzzz128/project-five-guys/pull/72) and [#73](https://github.com/animenzzz128/project-five-guys/pull/73) added web search for requests outside the built-in filters and linked web-sourced results. Academic profiles and optional résumé-assisted entry merged in [#58](https://github.com/animenzzz128/project-five-guys/pull/58) and [#59](https://github.com/animenzzz128/project-five-guys/pull/59).
- **Staging check.** On December 2, [login](https://noble-shape-staging.onrender.com/login/), [college search](https://noble-shape-staging.onrender.com/colleges/), and the [program catalog](https://noble-shape-staging.onrender.com/programs/) returned HTTP 200. The [health check](https://noble-shape-staging.onrender.com/healthz) reported PostgreSQL healthy. This was a public-page smoke check. The signed-in OpenRouter flow was not exercised in this check. Staging follows `main` after CI passes, and production is promoted manually.

## Technical challenge progress

Implementation paths, verification steps, and the test strategy are in [Technical challenge and testing](../technical.md). This sprint focused on three AI items:

| Item | Progress and evidence |
| --- | --- |
| Structured LLM output and grounded search | Merged. Validated output drives actual college filters. The web fallback checks returned source references and reconciles school matches with our database. The normal filters remain available when AI is unavailable. [PR #72](https://github.com/animenzzz128/project-five-guys/pull/72) · [PR #73](https://github.com/animenzzz128/project-five-guys/pull/73) |
| Per-user AI limits | Merged. The server enforces a daily quota and returns a user-facing limit notice. Follow-up work added separate chat quota configuration and cleanup for old usage records. [Closed issue #49](https://github.com/animenzzz128/project-five-guys/issues/49) · [PR #60](https://github.com/animenzzz128/project-five-guys/pull/60) · [PR #74](https://github.com/animenzzz128/project-five-guys/pull/74) |
| Evaluation run like tests | Merged. The management command scores fixtures and fails below the configured threshold. Automated tests mock provider calls. The separate real-model chat evaluation is still pending. [Closed issue #44](https://github.com/animenzzz128/project-five-guys/issues/44) · [PR #75](https://github.com/animenzzz128/project-five-guys/pull/75) |

The existing pgvector **Find Similar** feature remains available. Public program text embeddings and keyword/vector rank fusion are in draft [PR #78](https://github.com/animenzzz128/project-five-guys/pull/78). Its remote commit passed PostgreSQL + pgvector CI. A separate local SQLite run passed 188 AI tests, checked shortlist calculations with 13 schools, and found three eligible catalog records in an embedding dry run. Actual embeddings and real-model scores are pending.

## How we worked and what carries forward

Reviewing the AI answers against retrieved records caught a gap that green CI missed: a valid citation ID could accompany an unsupported number. We requested a regression test and runtime validation in [#66](https://github.com/animenzzz128/project-five-guys/pull/66). We also requested a fix in [#62](https://github.com/animenzzz128/project-five-guys/pull/62) after checking that a school matching one requested major could be shown as offering all of them.

[Shortlist Q&A #10](https://github.com/animenzzz128/project-five-guys/issues/10) stays open. Finish and review #66 before integrating #78, reconcile migrations on the updated branch, and run separate real-model and English retrieval checks in an isolated environment. #62 can advance independently once its match explanations are corrected.
