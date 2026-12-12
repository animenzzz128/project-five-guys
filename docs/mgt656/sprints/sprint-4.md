# Sprint 4 — make AI search reliable and grounded, and finish the product

**Team** noble-shape · **App** Admit Compass · **Deadline** December 11, 2026

## Goal

Make the one-sentence search dependable on real sentences, fixing what a wider test set and hands-on testing found. Finish grounded Ask AI, add an admission-outlook experiment built on students' own profiles, and fix the slow college list and the login CSRF error seen on staging.

## What shipped

**[TODO before merge: confirm with `gh pr view` that every pull request below is merged; move anything not merged out of this section and say so.]**

| Area | Pull requests | Closes |
| --- | --- | --- |
| **Grounded Ask AI.** `/chat/` answers only from our data with a citation for every figure, using structured, keyword, pgvector and verified web retrieval, and full calculations over the student's own shortlist. | [#66](https://github.com/animenzzz128/project-five-guys/pull/66), [#78](https://github.com/animenzzz128/project-five-guys/pull/78) | [#77](https://github.com/animenzzz128/project-five-guys/issues/77) |
| **Search results explain themselves.** No-result searches loosen one group of limits at a time; every result shows how it meets each requirement. | [#62](https://github.com/animenzzz128/project-five-guys/pull/62) | — |
| **Reliable one-sentence search.** No more "AI unavailable" from a malformed reply; claude-haiku-5.5 with a rewritten prompt; six new filters (city, SAT, four-year/two-year, out-of-state tuition, debt, retention); one school-name matcher shared with Ask AI, place-or-name readings ("Colleges in Miami · Colleges named Miami"), typo correction, "colleges like X" handed to Ask AI, and no list of every college when a sentence sets nothing. | [#94](https://github.com/animenzzz128/project-five-guys/pull/94), [#103](https://github.com/animenzzz128/project-five-guys/pull/103), [#106](https://github.com/animenzzz128/project-five-guys/pull/106), [#110](https://github.com/animenzzz128/project-five-guys/pull/110) | [#93](https://github.com/animenzzz128/project-five-guys/issues/93), [#104](https://github.com/animenzzz128/project-five-guys/issues/104), [#109](https://github.com/animenzzz128/project-five-guys/issues/109) |
| **Search guidance.** Condition chips show what the search can filter on; one click sends one search. | [#84](https://github.com/animenzzz128/project-five-guys/pull/84), [#107](https://github.com/animenzzz128/project-five-guys/pull/107) | [#81](https://github.com/animenzzz128/project-five-guys/issues/81), [#82](https://github.com/animenzzz128/project-five-guys/issues/82), [#83](https://github.com/animenzzz128/project-five-guys/issues/83), [#95](https://github.com/animenzzz128/project-five-guys/issues/95) |
| **Staging fixes.** `/colleges/` went from 70 queries to 5 per page; an expired login or sign-up form returns to a fresh page instead of a raw 403. | [#89](https://github.com/animenzzz128/project-five-guys/pull/89), [#91](https://github.com/animenzzz128/project-five-guys/pull/91) | [#86](https://github.com/animenzzz128/project-five-guys/issues/86), [#85](https://github.com/animenzzz128/project-five-guys/issues/85) |
| **Admission outlook (experimental).** From the student's own profile: a 2019 SAT/GPA model for Yale, USC and Brown, and an activity-role extension for Yale and Brown, each with a range and plain factor explanations, labelled as historical estimates, not validated personal probabilities. | [#98](https://github.com/animenzzz128/project-five-guys/pull/98) | [#99](https://github.com/animenzzz128/project-five-guys/issues/99), [#100](https://github.com/animenzzz128/project-five-guys/issues/100), [#102](https://github.com/animenzzz128/project-five-guys/issues/102) |

**[TODO before merge: #81 and #87 have no "Closes" line; close #81 by hand once #84 is merged, and close #87 with a note on where each of its items went.]**

## What works on staging now

**[TODO before merge: after the last merge deploys to staging, check https://noble-shape-staging.onrender.com and record real results only.]**

- Public pages: **[TODO: status codes for `/healthz`, `/login/`, `/colleges/`, `/fd986fa`.]**
- Data: **[TODO: number of colleges on `/colleges/` and the `major=computer science` count.]**
- Signed in as the seed student: **[TODO: one-sentence search (e.g. "miami", "Standford", "colleges in Portland"), Ask AI, and an admission estimate; say which were tried.]**
- Production is promoted by hand from staging; **[TODO: whether production was promoted before the deadline.]**

## Technical challenge progress

Paths, checks and the test strategy are in [Technical challenge and testing](../technical.md).

| Item | Evidence this sprint |
| --- | --- |
| Structured LLM output that drives the app | Five models compared on 88 search sentences, with and without strict schema output: claude-haiku-5.5 passed 60 (gpt-4o-mini: 48) with no malformed replies; the rewritten prompt raised it to 62–63. Strict output did not help and is not used. [#103](https://github.com/animenzzz128/project-five-guys/pull/103) |
| Evaluation set run like tests | The search set grew from 20 to 42 cases (regional nicknames, cities, SAT, short and misspelled names). **[TODO before merge: final 3-run score after the last merge; last run on #110 was 41, 42, 41 of 42.]** |
| Retrieval over our own data with pgvector | Program text embeddings with keyword/vector rank fusion in Ask AI. [#78](https://github.com/animenzzz128/project-five-guys/pull/78) |

## Working with our agents

The agent first fixed the search problems in [#87](https://github.com/animenzzz128/project-five-guys/issues/87) with server-side rules that patched the model's mistakes after the fact. We asked whether the model or the prompt was the real problem instead. The agent then benchmarked five models against the eval set and rewrote the prompt, keeping it only because it scored higher with no case getting worse. With haiku and the new prompt, every sentence the rules were written for passed on its own, so the rules were never merged. Many bugs this sprint came from clicking through the app by hand (a double-click sending four paid searches, "miami" read only as a city); each became an issue and its own pull request.

What we would change: our pull requests were stacked and waited days for review, so `main` and staging fell behind the work. **[TODO before merge: add one line from each teammate if they want.]**

## Backlog changes

- **New this sprint:** [#88](https://github.com/animenzzz128/project-five-guys/issues/88) wider eval set, [#97](https://github.com/animenzzz128/project-five-guys/issues/97) Ask AI answers vague questions and "colleges like X", [#108](https://github.com/animenzzz128/project-five-guys/issues/108) send vague search sentences to Ask AI (after #97). Kept open on purpose by #98: [#101](https://github.com/animenzzz128/project-five-guys/issues/101) validated personal probabilities and [#105](https://github.com/animenzzz128/project-five-guys/issues/105) honors evidence.
- **Dropped:** [#96](https://github.com/animenzzz128/project-five-guys/pull/96) was closed unmerged when we decided the search should send "colleges like X" to Ask AI.
- **Earlier stories:** **[TODO before merge: record the decision on #10, #11, #12, #15, #18, #47, #50 and #71.]**
- **Maintenance:** dependency updates [#33](https://github.com/animenzzz128/project-five-guys/pull/33), [#35](https://github.com/animenzzz128/project-five-guys/pull/35), [#36](https://github.com/animenzzz128/project-five-guys/pull/36), [#92](https://github.com/animenzzz128/project-five-guys/pull/92) are open.
- **Before the final submission:** clear our own A/B impressions and clicks on production before the bot run, keep production unchanged during the announced window, and write the retrospective.
