# Technical challenges and testing

Admit Compass uses Django and PostgreSQL (Neon) on Render. Staging and
production use separate databases. See [deployment instructions](../../DEPLOY.md).

## Technical highlights

| Challenge | Design decision | How to verify |
| --- | --- | --- |
| [Natural-language search](#1-natural-language-college-search) | The model separates requirements from preferences in English or Chinese. Django filters schools, ranks them by reported data and explains any relaxed limits. | Sign in at `/colleges/`. Try “cheap colleges in Texas”, then add a dollar limit. Compare the preference and filter chips. |
| [Grounded answers](#4-hybrid-rag-and-grounded-ai-chat) | Ask AI computes counts and extrema over the full authorized shortlist and checks generated figures against cited records. | Save two schools with different costs. In `/chat/`, ask “Which of my saved colleges has the lowest total cost?” Compare the answer with the cited records. |
| [Repeatable data imports](#7-external-data-integration) | Stable federal identifiers let us update 2,462 colleges and 67,992 fields of study while preserving saved choices. | Filter by major in `/colleges/`, open a school and inspect its programs. [Import tests](../../core/test_scorecard.py) check what happens on a second import. |

## Guide to the implementation

[AI and search](#part-1-ai-and-intelligent-search) · [Data and backend](#part-2-data-and-backend-engineering) · [Engineering and delivery](#part-3-software-engineering-and-delivery) · [Testing strategy](#part-4-testing-strategy)

| Challenge | Main files | Pull requests | Where to check |
| --- | --- | --- | --- |
| [1. Natural Language College Search](#1-natural-language-college-search) | [`search.py`](../../ai/search.py), [`ranking.py`](../../core/ranking.py) | [#39](https://github.com/animenzzz128/project-five-guys/pull/39), [#45](https://github.com/animenzzz128/project-five-guys/pull/45), [#46](https://github.com/animenzzz128/project-five-guys/pull/46), [#62](https://github.com/animenzzz128/project-five-guys/pull/62), [#94](https://github.com/animenzzz128/project-five-guys/pull/94), [#103](https://github.com/animenzzz128/project-five-guys/pull/103), [#106](https://github.com/animenzzz128/project-five-guys/pull/106), [#110](https://github.com/animenzzz128/project-five-guys/pull/110) | `/colleges/` · [Architecture](#12-search-architecture) · [Test steps](#110-how-to-test-it) |
| [2. Verified Web Retrieval](#2-verified-web-retrieval) | [`web_search.py`](../../ai/web_search.py) | [#72](https://github.com/animenzzz128/project-five-guys/pull/72), [#73](https://github.com/animenzzz128/project-five-guys/pull/73) | Try “public colleges in California with great food” |
| [3. AI Model Evaluation and Prompt Engineering](#3-ai-model-evaluation-and-prompt-engineering) | [`search_parse.jsonl`](../../ai/evals/search_parse.jsonl), [`registry.py`](../../ai/evals/registry.py) | [#75](https://github.com/animenzzz128/project-five-guys/pull/75), [#103](https://github.com/animenzzz128/project-five-guys/pull/103), [#106](https://github.com/animenzzz128/project-five-guys/pull/106), [#110](https://github.com/animenzzz128/project-five-guys/pull/110) | `python manage.py ai_eval search_parse` |
| [4. Hybrid RAG and Grounded AI Chat](#4-hybrid-rag-and-grounded-ai-chat) | [`rag.py`](../../ai/rag.py), [`hybrid.py`](../../ai/hybrid.py) | [#66](https://github.com/animenzzz128/project-five-guys/pull/66), [#78](https://github.com/animenzzz128/project-five-guys/pull/78) | `/chat/` · hosted embedding index unverified |
| [5. Vector-based College Similarity](#5-vector-based-college-similarity) | [`similarity.py`](../../core/similarity.py) | [#32](https://github.com/animenzzz128/project-five-guys/pull/32) | College details → **Find similar** |
| [6. AI Usage Limits and Concurrency Control](#6-ai-usage-limits-and-concurrency-control) | [`usage.py`](../../ai/usage.py) | [#60](https://github.com/animenzzz128/project-five-guys/pull/60), [#74](https://github.com/animenzzz128/project-five-guys/pull/74) | Remaining searches on `/colleges/` |
| [7. External Data Integration](#7-external-data-integration) | [`import_scorecard.py`](../../core/management/commands/import_scorecard.py) | [#24](https://github.com/animenzzz128/project-five-guys/pull/24), [#28](https://github.com/animenzzz128/project-five-guys/pull/28), [#52](https://github.com/animenzzz128/project-five-guys/pull/52) | College details → programs |
| [8. Experimental Admission Prediction](#8-experimental-admission-prediction) | [`student_admissions.py`](../../core/student_admissions.py) | [#98](https://github.com/animenzzz128/project-five-guys/pull/98) | `/admissions/` · historical sample only |
| [9. Database Performance Optimization](#9-database-performance-optimization) | [`compass.py`](../../core/compass.py) | [#89](https://github.com/animenzzz128/project-five-guys/pull/89) | College list query count fell from 70 to 5 |
| [10. Continuous Integration](#10-continuous-integration) | [`ci.yml`](../../.github/workflows/ci.yml) | [#30](https://github.com/animenzzz128/project-five-guys/pull/30) | PR checks |
| [11. Continuous Deployment](#11-continuous-deployment) | [`render.yaml`](../../render.yaml), [`DEPLOY.md`](../../DEPLOY.md) | [#30](https://github.com/animenzzz128/project-five-guys/pull/30) | Render deploy history |
| [12. End-to-End Testing and Accessibility](#12-end-to-end-testing-and-accessibility) | [`tests.py`](../../e2e/tests.py) | [#30](https://github.com/animenzzz128/project-five-guys/pull/30) | `e2e + accessibility` in CI |
| [13. Error Tracking and Health Monitoring](#13-error-tracking-and-health-monitoring) | [`sentry.py`](../../config/sentry.py), [`views.py`](../../core/views.py) | [#30](https://github.com/animenzzz128/project-five-guys/pull/30) | `/healthz` and Sentry if configured |

## Part 1. AI and Intelligent Search

### 1. Natural Language College Search

[Architecture](#12-search-architecture) · [Intent](#13-bilingual-intent-recognition) · [Constraints](#14-hard-constraints-vs-soft-preferences) · [Ranking](#15-hybrid-retrieval-and-weighted-ranking) · [Missing data](#16-missing-data-and-coverage-penalty) · [Relaxation](#17-adaptive-query-relaxation) · [Names](#18-school-name-resolution-and-ambiguity) · [Fallbacks](#19-failure-handling-and-fallback) · [Tests](#110-how-to-test-it)

#### 1.1 The Technical Challenge

A student asks for “private colleges in Pennsylvania or New Jersey under
$50k total cost, not too hard to get into.” A plausible interpretation can
still give a bad result. Using tuition alone understates the budget. Setting
an arbitrary minimum admission rate can hide schools the student would consider.

Our [search parser](../../ai/search.py) translates the sentence into editable
criteria. Django decides which colleges qualify, ranks them using reported
figures and explains each match. Students can remove individual filter chips without another model call.

#### 1.2 Search Architecture

```mermaid
flowchart TD
    A["Student query in English or Chinese"] --> B["Parse intent and validate JSON"]
    B -->|Search| C["Normalize catalog filters"]
    B -->|Parser unavailable| F["Try a school name or offer manual filters"]
    B -->|Vague or similar| G["Offer rewrites or link to Ask AI"]
    C --> D["Count matches and relax limits if needed"]
    D -->|Catalog only| H["Filter and rank catalog records"]
    D -->|Web evidence needed| E["Check school identity, citations and filters"]
    E -->|Verified schools| H
    E -->|No verified schools| I["Keep usable filters or show no matches"]
    H --> J["Show editable criteria, reasons and sources"]
```

The [search view](../../ai/views.py) saves the original sentence, interpretation,
filter parameters and notes in `SearchInterpretation`. The results URL carries the
filters and an `interp` ID. The [display code](../../ai/templatetags/ai_search.py)
checks ownership before showing a saved sentence. Reopening a result reuses
the stored interpretation and any [web results](#2-verified-web-retrieval).

#### 1.3 Bilingual Intent Recognition

For “想学计算机，学费便宜一点”, the parser should identify **computer science**
and a preference for lower tuition. The student supplied no dollar amount.
The [evaluation case](../../ai/evals/search_parse.jsonl) explicitly checks
that the parser leaves the price caps empty.

The prompt assigns each phrase a role before combining the fields. Eight
worked examples cover cases such as interpreting “高于” as a lower bound.
The [JSON schema](../../ai/schemas/search_parse.json) distinguishes a general
search, a name lookup, a similarity request and an out-of-scope question.
[Model evaluation](#3-ai-model-evaluation-and-prompt-engineering) explains
how we chose the model and revised the prompt.

`normalize()` converts regions to state codes, checks cities against the catalog
and resolves majors against federal bachelor's fields. The server looks up
school and program identifiers. It flags contradictory ranges and drops
unknown preferences. Three examples illustrate why this second step matters.

| Input | Server check |
| --- | --- |
| “Boston, MA” | A city match keeps the city filter alone. Adding Massachusetts as an alternative would include the entire state. If no college in the catalog matches the city, the app explains the wider state search. |
| “My SAT is 1350” | Unless the student gives explicit bounds, use a ±100 window around the score. Keep the range within 400–1600 and exclude schools missing SAT averages. |
| “Computer science” | Resolve the major against matching bachelor's fields. Flag unrecognized majors so the student knows which constraint was omitted. |

#### 1.4 Hard Constraints vs. Soft Preferences

Here is how the [opening example](../../ai/evals/search_parse.jsonl) maps
to the initial search.

| Student's words | Interpretation | Effect on results |
| --- | --- | --- |
| “Pennsylvania or New Jersey” | `state=PA` or `state=NJ` | Either state qualifies. |
| “private” | `ownership=2` | Keep private nonprofit colleges. |
| “under $50k total cost” | `max_cost=50000` | Require a reported cost of attendance of $50,000 or less. |
| “not too hard to get into” | `prefer=accessible` | Favor higher admission rates without setting a cutoff. |

[Trait filters](../../core/tags.py) use federal locale, classification,
religious affiliation and HBCU fields. A school must report the relevant
field to qualify. If the dataset lacks these fields entirely, the app
flags the unsupported trait and keeps the remaining filters.

The page shows solid chips for requirements and dashed chips for preferences.
“Cheap” changes the ranking. A dollar cap changes which schools qualify.
If the strict query returns no matches, the app [explains any change](#17-adaptive-query-relaxation).

#### 1.5 Hybrid Retrieval and Weighted Ranking

[Candidate selection](../../core/colleges.py) combines independent filters
with AND. Places form one set of alternatives, so “Boston or anywhere in
Maine” works without admitting all of Massachusetts. The major filter uses
every matching bachelor's field. Limiting the lookup to a few display names
would silently exclude eligible colleges.

The [ranking code](../../core/ranking.py) converts each preference into a
percentile among candidates that report that metric. Lower cost and higher
earnings can then contribute to the same score. Ties count half. Each
preference has a weight from 1 to 3. For web-assisted searches, the order of
verified web results can contribute another signal.

Each result shows how it met the filters and up to two reasons drawn from
the college's figures. The student can see why a school ranked highly
without relying on a model-generated explanation.

#### 1.6 Missing Data and Coverage Penalty

A missing cost cannot satisfy a budget cap. For preferences, discarding
every school with incomplete data would also lose useful results. We compute
a weighted mean over reported factors and discount it by the share of
requested weight the school reports.

```text
coverage = reported weight / total requested weight
score    = weighted mean percentile × (0.5 + 0.5 × coverage)
```

Suppose low cost and high earnings have equal weight.

| School | Cost percentile | Earnings percentile | Coverage | Final score |
| --- | ---: | ---: | ---: | ---: |
| A | 0.80 | Unknown | 50% | 0.80 × 0.75 = **0.60** |
| B | 0.60 | 0.80 | 100% | 0.70 × 1.00 = **0.70** |

B ranks first. Schools reporting none of the requested figures come last,
even behind a school with a measured score of zero. The
[ranking tests](../../core/test_ranking.py) cover this distinction, changes
in weights and the reasons displayed to students.

#### 1.7 Adaptive Query Relaxation

Suppose every private college in the two requested states exceeds the
$50,000 cap. If removing the cap produces matches, `relax()` keeps both
states and private ownership, changes the cap to a maximum-weight low-cost
preference and tells the student which limit changed. The admission-rate
preference still contributes to ranking. The [view tests](../../ai/test_views.py)
exercise this behavior with a $20,000 cap in Massachusetts.

The server counts matches after each step and stops at the first nonempty
result. It tries size, admission rate, SAT, price and outcomes in order,
then widens cities to states and states to regions. Trait tags come last.
A two-sided range drops as a pair because neither direction alone captures
the request. The server keeps school name, ownership, degree type and major.
If nothing works, it restores the original filters.

#### 1.8 School Name Resolution and Ambiguity

A substring search for “MIT” also matched Smith and Mitchell. The shared
[name matcher](../../ai/names.py) expands known aliases before ordinary
text matching. [Regression tests](../../ai/test_search_names.py) exercise
both direct search and the fallback when the model is unavailable.

| Input | How the interface handles it |
| --- | --- |
| MIT | Expand to Massachusetts Institute of Technology and retain other filters. |
| Miami | Offer the city and school-name interpretations with their match counts. |
| Portland | Offer alternate states when the city name is shared. |
| Standford | Explain a single spelling correction and let the student retry the original spelling. Multiple close names appear as suggestions. |

The [web lookup](#2-verified-web-retrieval) uses stricter identity checks.
A spelling suggestion is useful to a student, but accepting it automatically
could attach a source to the wrong school.

#### 1.9 Failure Handling and Fallback

The [OpenRouter client](../../ai/client.py) validates JSON and retries once
on invalid output. The [view](../../ai/views.py) handles each outcome separately.

| Condition | Student experience |
| --- | --- |
| Parser unavailable or output still invalid | Try a direct name match. Otherwise preserve the sentence, offer manual filters and suppress the unfiltered list. |
| Daily allowance exhausted | Show the reset time and keep manual filters available. See [usage limits](#6-ai-usage-limits-and-concurrency-control). |
| Vague request with no usable filters | Show a clarification question and up to three rewrites when the parser provides them. |
| “Colleges like X” | Offer a link to [Ask AI](#4-hybrid-rag-and-grounded-ai-chat) with the question filled in. |
| Web lookup fails | Keep usable catalog filters. A web-only request with no evidence shows no matches. |

#### 1.10 How to Test It

1. Sign in and open `/colleges/`. Paste the [opening query](#11-the-technical-challenge).
   Check the two states, ownership, total cost and admission preference.
2. Remove the price chip. The remaining criteria should stay in place.
   Compare the reasons on two college cards.
3. Try “MIT” and “Miami” to compare an alias with an ambiguous name.
   Then try “加州的公立大学，食堂要好吃” to inspect [web citations](#2-verified-web-retrieval).

Run the following tests from the project root with a configured test database.
They mock model responses and require no provider key.

```sh
python manage.py test ai.test_search ai.test_search_filters ai.test_views ai.test_search_names core.test_ranking ai.test_web_search ai.test_eval
```

These tests check how the app handles a given model response. The
[live evaluations](#3-ai-model-evaluation-and-prompt-engineering) separately
measure how often the model interprets a sentence as expected.

### 2. Verified Web Retrieval

“Public colleges in California with great food” mixes two catalog filters
with a subjective preference. We search the web for dining recommendations,
then match cited candidates to our catalog. The student sees a reason and
a link for each match. We verify the school and source URL. Students can
use the link to judge the underlying opinion.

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

Web results can affect membership and order. The college statistics on each
card still come from College Scorecard.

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

### 3. AI Model Evaluation and Prompt Engineering

#### Selecting a model and revising the prompt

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
new prompt.

The search parser uses `anthropic/claude-haiku-5.5` by default.
`OPENROUTER_SEARCH_MODEL` overrides that choice independently of the chat model.

#### Evaluating the search pipeline

The [42-case parser set](../../ai/evals/search_parse.jsonl) and the 88-prompt
comparison above have different inputs. The parser set checks selected fields
after normalization. It measures interpretation, while [ranking tests](../../core/test_ranking.py)
check the order of results independently.

The command `python manage.py ai_eval <task>` runs the real model and server
rules over `ai/evals/<task>.jsonl`. It compares the keys each case expects
(numbers within ±15%, lists as sets,
`_includes` / `_any` / `_excludes` / `_at_least` / `_at_most` / `absent`),
prints PASS/FAIL with what differed, and exits non-zero below `--min-score`
(default 0.8). Tasks register a runner in `ai/evals/registry.py`.

| Task | Cases | Covers | Latest score |
| --- | --- | --- | --- |
| `search_parse` | 42 | English and Chinese, hard limits, preferences, majors, locations, aliases, unsupported requests and ambiguous names | **41/42, 42/42, 41/42** on Dec 11, 2026. Both misses omitted the major for “art and design”. |
| [`web_search`](../../ai/evals/web_search.jsonl) | 6 | Dining, climate, sports, community, surfing, location filters and an impossible wish | **6/6** on Dec 1, 2026. |

Earlier versions used smaller sets. The old GPT-4o-mini prompt passed 17 of
20 cases. Later runs passed 28/28 three times, then 38/38 in two of three
runs as the set expanded. These scores describe different test sets.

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

**Run on demand.** Load the Scorecard snapshot and configure
`OPENROUTER_API_KEY` first. Both commands call paid providers. CI uses
[`fake_ai`](../../ai/testing.py) to test the [evaluation harness](../../ai/test_eval.py)
without making network requests.

```sh
python manage.py ai_eval search_parse
python manage.py ai_eval web_search
```

### 4. Hybrid RAG and Grounded AI Chat

Students use **Ask AI** at `/chat/` for questions about their saved colleges.
Retrieval-augmented generation (RAG) combines data selected for the question
with a generated response. For a question like “Which of my saved schools
costs the least?”, the server compares all authorized schools and cites the
record behind the answer.

**Request routing.** The route schema explicitly describes scope, operation, metric, knowledge topic, optional profile/preferences, and follow-up. User-selected preferences are saved only through a validated POST form; session state stores query descriptors, not stale copies of records.

**Retrieval:** the full authorized shortlist is used for count, extrema, ranking, budget, saved-preference and SAT/ACT comparisons. Named sub-scopes must resolve within that user's list. A bounded factual context never purports to cover all schools; oversized qualitative questions ask for a narrower scope. Structured search and the existing numeric pgvector similarity engine remain available. Program retrieval searches available catalog text and ranks lexical matches; missing catalog fields remain unknown. Current public questions may retrieve provider-cited web summaries. For named-school web retrieval, only public school names/domains and allowlisted public topics go to the web model, and the server checks official domain plus provider citation membership. General find-schools search reuses the existing verified web lookup and stored interpretation links. All chat calls use the chat quota, including the reused search parser.

**Grounding:** deterministic computations cite field-specific college records and a whole-scope summary. Generated numeric clauses are checked against the adjacent cited school/field; unsupported or uncited numbers trigger an unverified fallback. This is not full semantic entailment: a valid web citation does not independently verify the excerpt or every nonnumeric assertion. No admission probability is predicted. The numeric similarity vector is separate from public program text embeddings. Optional semantic retrieval uses the OpenRouter embeddings endpoint with openai/text-embedding-3-small (1536 dimensions) and pgvector cosine distance, restricted to the same school scope; reciprocal rank fusion combines it with lexical retrieval. Content hashes invalidate stale vectors. The index is built by an explicit maintenance command, never by a chat request. It does not include student data. Enable ASK_AI_SEMANTIC_RETRIEVAL=1 only after applying migrations and indexing. If the index is unavailable, keyword retrieval remains available.

**Evaluation:** unit tests use fake_ai; they never hit the network. On staging, use a dedicated eval account with 12+ saved colleges and real model credentials:
`python manage.py chat_eval --user <eval-user> --cases ai/evals/shortlist.jsonl --min-score 0.8`
The eval command derives expected extrema and counts from the account's current database records. Run the general chat eval separately. Live results are recorded below. Migration 0004_hybrid_chat merges the earlier 0003_chat and 0003_web_search branches.

**Time and allowance budget:** every model request in one question, retries included, shares a 60 s deadline (`ai.client.deadline`; gunicorn kills a request at 90 s, #65). The route call is tried once. Web search gets 20 s and, like official-site search and embeddings, runs only when 12 s and one call of allowance would still be left for the answer. The chat checks the student can afford the question before spending anything. An answer that fails the numeric check gets one retry with the reason; a second failure shows the sources with "could not verify".

**Live evaluation, 2026-12-03** (real model `openai/gpt-4o-mini` + `perplexity/sonar`; real College Scorecard import of 2,462 colleges; dedicated `eval-chat` account with 15 saved colleges, a made-up profile and preferences; run locally because the free Render plan has no shell):

| Set | First run | After fixes | Remaining failures |
|---|---|---|---|
| `ai/evals/chat.jsonl` (17 cases) | 39/45 checks = 87% | **42/43 = 98%** | "Does Bowdoin have good dorms?": the answer correctly says our data has no dorm information but cites no college, so the `schools` check fails |
| `ai/evals/shortlist.jsonl` (4 cases) | 18/20 = 90% | **18/20 = 90%** | "highest earnings / graduation rate" routed as `rank` instead of `max`; the server-computed answer is still correct (it lists the whole ranking with the top school first) |

What the first run found and how it was fixed: (1) numbers written without a citation were refused, now retried once with the reason; (2) the 1% money tolerance let a neighbouring school's figure pass (`$41,664` for `$41,373`), so only round numbers (`$38.5k`, `$41,000`) may differ from the source, by half their rounding unit; (3) plain figure questions sometimes asked for web search and a catalog quote check, so a question with a metric now skips both; (4) a made-up college was routed out of scope, now it is a `school_facts` question that says we don't have it. Latency over 21 questions: median 2.3 s, mean 3.4 s, max 8.4 s; 1 to 4 model calls per question.

For semantic retrieval staging setup, run `python manage.py build_program_embeddings --limit 100 --dry-run`, then `python manage.py build_program_embeddings --limit 100` with authorized provider credentials. Use `--school <UNITID>` for a bounded pilot. Repeated runs skip unchanged records. Hosted index coverage and live embedding quality remain unverified.

### 5. Vector-based College Similarity

**What it is.** `/colleges/<unitid>/similar/` lists up to ten schools most like
the one you picked, each with two or three plain reasons that show both
schools' real figures (for example, Harvard next to Yale shows "Similar size: 7,601 undergraduates (Yale
University: 6,758)"). Every college row and detail page links to it. No LLM is
involved.

#### Data coverage for similarity search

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
keep NULL.

#### Vector construction and retrieval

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
4. Callers can exclude specific colleges and apply additional constraints
   with `exclude_ids` and `filters`.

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

### 6. AI Usage Limits and Concurrency Control

Two simultaneous requests could both see one remaining call and both spend
it. [`check_and_record()`](../../ai/usage.py) runs inside a transaction.
On PostgreSQL, `select_for_update()` locks the student's row while the server
counts usage since 00:00 UTC and records the next call or raises
`AILimitReached`. The lock covers the quota decision and ends before the
provider request.

The default shared allowance is 30 calls per day (`AI_DAILY_LIMIT`).
`AI_DAILY_LIMIT_<TASK>` sets a separate allowance. Chat defaults to 60 because
one answer can involve multiple model calls. A missing key consumes no quota.
Once a call is sent, a provider failure still counts.

`AI_DAILY_LIMIT=0` shows "AI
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

## Part 2. Data and Backend Engineering

### 7. External Data Integration

**What it is.** The app's schools and fields of study come from the U.S.
Department of Education's College Scorecard, not from an LLM. A pinned snapshot
is committed in `core/data/scorecard_2026/` (2,462 bachelor's-granting
institutions and 67,992 federal fields of study), prepared by
`scripts/prepare_scorecard.py`. `python manage.py import_scorecard` loads it in
one transaction: institutions upserted by federal UNITID, fields of study keyed
by school + four-digit CIP code + credential level, then
`apply_catalog_links` (reviewed official catalog links, applied without network
requests and without overwriting links an editor changed), `import_programs`
(specific BA/BS degree records) and `build_profiles()` for [college similarity](#5-vector-based-college-similarity). Missing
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

### 8. Experimental Admission Prediction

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

### 9. Database Performance Optimization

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

## Part 3. Software Engineering and Delivery

### 10. Continuous Integration

**What it is.** `.github/workflows/ci.yml` runs on every pull request and on
every push to `main`, against a real PostgreSQL 16 service with the `vector`
extension (`pgvector/pgvector:pg16`), with `DEBUG=False` like production. The
`test` job runs `ruff check .`, `manage.py check --deploy --fail-level ERROR`,
`makemigrations --check --dry-run` and the unit and integration tests; the
`e2e + accessibility` job is described in [section 12](#12-end-to-end-testing-and-accessibility). `main` is protected: both
jobs must pass and a teammate must approve before a pull request can merge.
GitHub CodeQL scans every pull request, and Dependabot (`.github/dependabot.yml`)
opens weekly grouped update pull requests for pip and GitHub Actions, which go
through the same checks. `.github/workflows/catalog-scripts.yml` tests the
offline catalog collectors separately ([section 7](#7-external-data-integration)).

**See it.** Any pull request's **Checks** tab; a red check disables **Merge**.

### 11. Continuous Deployment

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

### 12. End-to-End Testing and Accessibility

**What it is.** `e2e/tests.py` starts a live Django server and drives headless
Chromium with Playwright (tag `e2e`, run in its own CI job). Browser flows: the
A/B page keeps a visitor's variant and counts a click once; two visitors count
two impressions; no horizontal scroll at phone width. Signed-in flows also exercise shortlist management and the experimental admission outlook. Accessibility: every
public page (home, login, sign-up, A/B page, `/colleges/`, a college, "Find
similar") is checked with axe-core; any **critical** or **serious** violation
fails the build. Known existing problems are listed by exact page, rule and
element in `KNOWN_ISSUES` with an issue each ([#29](https://github.com/animenzzz128/project-five-guys/issues/29)),
so the list can only shrink and anything new still fails.

**See it.** The `e2e + accessibility` check on any pull request; locally
`python -m playwright install chromium` then `DEBUG=True python manage.py test --tag e2e`.

### 13. Error Tracking and Health Monitoring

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

## Part 4. Testing Strategy

**Levels.** On December 11, `main` at `4b77595` passed 646 unit/integration tests
and 7 browser tests (653 total) in [CI run 48925971630](https://github.com/animenzzz128/project-five-guys/actions/runs/48925971630).
The catalog collector tests run separately when their workflow is triggered.

| Level | What it covers | Where |
| --- | --- | --- |
| Unit | Pure logic with no web request: search normalization and the LLM client, web-search resolution and citation checks, the evaluation harness, preference ranking and percentiles, similarity vectors and reasons, Sentry scrubbing, the search model setting, the new search fields, school-name matching (word order, shared names, typos) | `ai/tests.py`, `ai/test_search.py`, `ai/test_web_search.py`, `ai/test_eval.py`, `ai/test_search_model.py`, `ai/test_search_filters.py`, `ai/test_names.py`, `core/test_ranking.py`, `core/test_similarity.py`, `config/tests.py` |
| Integration (Django test client + database) | Views, forms, permissions and data rules end to end inside Django: sign-up/log-in, dashboard, A/B counting and `/stats`, filters, shortlist ownership and confirmation, imports and re-imports, the AI search view and its fallbacks, the city/SAT/degree/tuition/debt/retention filters, place-or-name readings, "Did you mean", the Ask AI handoff, one search per click, Ask AI, the admission outlook | `accounts/tests.py`, `abtest/tests.py`, `core/tests.py`, `core/test_colleges.py`, `core/test_shortlists.py`, `core/test_scorecard.py`, `core/test_catalog_links.py`, `core/test_ai_filters.py`, `core/test_more_filters.py`, `core/test_admissions.py`, `core/test_student_admissions.py`, `core/test_activity_admissions.py`, `ai/test_views.py`, `ai/test_web_display.py`, `ai/test_search_names.py`, `ai/test_search_once.py`, `ai/test_rag.py`, `ai/test_hybrid.py` |
| End to end (real browser) | Flows that need a browser and accessibility ([section 12](#12-end-to-end-testing-and-accessibility)) | `e2e/tests.py` |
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
  measured by the [on-demand evaluations](#3-ai-model-evaluation-and-prompt-engineering).
- **The deployment itself.** Render builds are checked by `/healthz` and a manual
  smoke test on staging before production is promoted.
- **Visual design** beyond axe and the phone-width check: reviewed by eye on
  staging.
- **Performance with the full dataset on Render.** Tracked with the data load in
  [#47](https://github.com/animenzzz128/project-five-guys/issues/47). The number
  of queries per page is tested ([section 9](#9-database-performance-optimization)); page time on Render is not, because it
  depends on network latency and free-tier cold starts.
