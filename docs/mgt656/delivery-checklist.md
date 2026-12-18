# Course delivery checklist

**Team:** noble-shape<br>
**Application:** Admit Compass<br>
**Last updated:** December 18, 2026

This checklist summarizes our implementation, supporting evidence,
and remaining deployment verification steps for the final submission.

## Mandatory requirements

| Requirement | Evidence and current status |
| --- | --- |
| Allowed framework | Django in `requirements.txt`, `config/settings.py`, app models, views and templates. |
| PostgreSQL with separate staging and production databases | Both environments use PostgreSQL. `DEPLOY.md` documents separate Neon database targets. Confirm the active configuration in the deployment dashboard. |
| Standard user accounts | Django authentication, role checks and tests in `accounts/views.py` and `accounts/tests.py`. The seed command creates the grader accounts. |
| Server-side OpenRouter AI | `ai/client.py`, `ai/search.py` and `ai/chat_views.py` handle structured responses, timeouts, fallback and quotas. Live answers still need verification. |
| Automated tests with external services mocked | `.github/workflows/ci.yml`, `ai/testing.py`, `script_tests/` and `e2e/tests.py` cover PostgreSQL, browser flows and accessibility. |
| Public staging and production | Both environments are deployed on Render. Verify availability and grader access before submission. |
| Environment configuration and database URL | `config/settings.py`, `.env.example` and `render.yaml` document the required variables. Keep secrets out of Git. |
| stdout logs, `$PORT`, no lasting local uploads | Application logs are directed to stdout. Gunicorn binds to `$PORT`. Resume uploads are processed in memory, with confirmed changes stored in the database. |
| Schema migrations | CI checks for missing migrations. `build.sh` applies migrations and `release_check` detects pending ones. |
| Repeatable seed and reset recovery | `core/management/commands/seed.py` creates two grader accounts and labelled demo data while preserving demo-list edits. See `core/tests.py` and the reset steps in `DEPLOY.md`. |
| Mobile and desktop interface | Responsive templates and styles, Playwright tests on narrow viewports, and axe checks for critical and serious accessibility issues. |
| A/B test | `abtest/models.py`, `abtest/views.py` and `abtest/tests.py` cover stable 50/50 assignment at `/fd986fa`, unique impressions and clicks, timestamps and the live click-through rate comparison. |

## Technical challenges

Our three primary technical challenges are external-data integration,
structured AI with failure handling, and automated browser and
accessibility testing. Supporting implementation details and testing
strategies are documented in [technical.md](technical.md).

1. **External-data import.** We join College Scorecard institutions and
   programs by UNITID, track sources and handle missing values. Tests cover
   repeat imports that preserve shortlists. The Sprint 4 staging check found
   2,462 colleges and 826 matches for computer science.
   See `core/management/commands/import_scorecard.py`, `core/test_scorecard.py`,
   `core/test_catalog_links.py` and PRs #24, #28 and #52.
2. **Structured AI with failure handling.** Validated model output drives
   search filters. Users can still search when the model is unavailable or
   returns invalid output. We use saved evaluation cases and per-user quotas,
   and run live model evaluations separately from CI.
   See `ai/client.py`, `ai/search.py`, `ai/test_search.py`, `ai/test_views.py`
   and PRs #39, #45, #46, #94, #103 and #106.
3. **Browser quality checks.** Seven Playwright tests cover authentication,
   shortlist flows, A/B counting, admission access, mobile layout and
   accessibility. See `e2e/tests.py` and `.github/workflows/ci.yml`.

## Required documents and team process

| Item | Status and evidence |
| --- | --- |
| Team information | [team.yaml](team.yaml) |
| Technical documentation | [technical.md](technical.md) |
| Sprint reports | [Sprint 1](sprints/sprint-1.md), [Sprint 2](sprints/sprint-2.md), [Sprint 3](sprints/sprint-3.md), [Sprint 4](sprints/sprint-4.md). All four reports are on main. |
| Final retrospective | [retrospective.md](retrospective.md), included in PR #119. |
| Project management | [GitHub Project #4](https://github.com/users/animenzzz128/projects/4) tracks sprint assignments, user stories, and completed work. |
| Backlog management | User stories include acceptance criteria. Unfinished enhancements remain tracked as open issues. |
| Pull requests and review | Feature branches, linked issues, teammate reviews, and documented agent contributions. Examples include #66, #103, and #110. |
| Automated checks | GitHub Actions runs linting, PostgreSQL tests, browser tests, and accessibility checks. Confirm required checks and review rules in repository settings. |

Remaining work includes broader search evaluation (#88),
improved handling of vague questions (#97, #108), admission
model validation (#101, #105), and shortlist and seed edge
cases (#50). These items remain documented for future development.

## Final deployment and submission checklist

- [ ] Confirm all required documentation and reviewed changes
      are merged into main.
- [ ] Verify staging and production availability and confirm
      that each environment uses its own PostgreSQL database.
- [ ] Run `python manage.py release_check` in each configured
      environment to verify migrations, grader accounts, sample
      data, AI configuration, and A/B routing.
- [ ] Test student and administrator login in both environments.
- [ ] Verify college search, shortlist management, comparison,
      and AI responses through the deployed application.
- [ ] Confirm that production `/fd986fa/stats` returns valid JSON
      with a live `preferred` value. Preserve all experiment data.
- [ ] Confirm the intended production version is deployed,
      respecting the announced A/B testing window.
- [ ] Submit the repository, staging and production URLs, grader
      login details, and relevant notes through the private
      course submission form.

Grader passwords and API keys must remain outside the repository.
