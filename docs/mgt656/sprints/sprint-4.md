# Sprint 4 — reliable search and grounded answers

**Team:** noble-shape · **Deadline:** December 11, 2026, 11:59 pm ET
**Evidence checked:** December 11, 2026, approximately 10:20 pm ET; updated
about 10:45 pm ET after #110 merged.

## Goal and shipped work

Make college discovery dependable, answer questions from traceable data, and
connect students' profiles to an explicitly experimental admission outlook.
The following PRs are merged; an open branch is not counted as shipped.

| Outcome | Merged PRs and issue evidence |
| --- | --- |
| Grounded Ask AI with shortlist-wide calculations, citation checks and optional hybrid retrieval | [#66](https://github.com/animenzzz128/project-five-guys/pull/66), [#78](https://github.com/animenzzz128/project-five-guys/pull/78); closed [#77](https://github.com/animenzzz128/project-five-guys/issues/77) |
| Search explanations, malformed-reply recovery, revised model/prompt and six additional filters | [#62](https://github.com/animenzzz128/project-five-guys/pull/62), [#94](https://github.com/animenzzz128/project-five-guys/pull/94), [#103](https://github.com/animenzzz128/project-five-guys/pull/103), [#106](https://github.com/animenzzz128/project-five-guys/pull/106); closed [#93](https://github.com/animenzzz128/project-five-guys/issues/93), [#104](https://github.com/animenzzz128/project-five-guys/issues/104) |
| Search guidance, duplicate-submit prevention, fewer list-page queries and friendlier expired-login handling | [#84](https://github.com/animenzzz128/project-five-guys/pull/84), [#107](https://github.com/animenzzz128/project-five-guys/pull/107), [#89](https://github.com/animenzzz128/project-five-guys/pull/89), [#91](https://github.com/animenzzz128/project-five-guys/pull/91); closed [#85](https://github.com/animenzzz128/project-five-guys/issues/85), [#86](https://github.com/animenzzz128/project-five-guys/issues/86), [#95](https://github.com/animenzzz128/project-five-guys/issues/95) |
| One school-name matcher shared with Ask AI (short names such as MIT, word order, typo correction), "Colleges in Miami / Colleges named Miami" readings and same-named cities, "colleges like X" handed to Ask AI, and no list of every college when a sentence sets no filter | [#110](https://github.com/animenzzz128/project-five-guys/pull/110); closed [#109](https://github.com/animenzzz128/project-five-guys/issues/109) |
| Student-facing experimental admission probability, range and factor explanations from historical SAT/GPA cases; limited activity extension | [#98](https://github.com/animenzzz128/project-five-guys/pull/98); closed [#99](https://github.com/animenzzz128/project-five-guys/issues/99), [#100](https://github.com/animenzzz128/project-five-guys/issues/100), [#102](https://github.com/animenzzz128/project-five-guys/issues/102). Current personal-probability validation is still open. |

## Staging observations and technical depth

Public `/healthz`, `/login/`, `/colleges/` and `/fd986fa` returned 200;
health reported PostgreSQL. The list showed **2,462 colleges**, and the
computer-science filter **826**. Production health/login/colleges and A/B stats
also returned 200; its A/B counts were zero. We did not write production test
visits or reset the experiment. The author's 10:40 pm ET check, reproduced
during review, found that staging showed #110's alias behavior (`MIT` returned
1 college), while production still returned 10. Production's `/admissions/`
page was publicly reachable. These observations do not identify either
deployed commit or verify signed-in estimates. The author reported requesting
a production promotion before the deadline; completion was not verified.

This audit did not repeat signed-in deployed search/chat/admission flows or
read Render's deployed commit. These remain release checks, not implied by a
healthy public page. [technical.md](../technical.md) links import, structured
AI, quota, eval and browser-test evidence. The recorded 42-case search eval
scores (41/42, 42/42, 41/42) were recorded on #110 before it merged, not in a new main-branch
provider run. Hosted program text embeddings still need indexing evidence.

## Working with agents and the next backlog

An agent initially patched search errors with additional server rules. We
instead compared five models and revised the prompt in #103; the recorded
benchmark improved without those special-case rules. Manual testing still
caught problems that general tests missed: review of #110 reproduced `MIT`
matching Smith/Mitchell in the direct search. The correction adds regression
coverage for both the sidebar and unavailable-AI fallback. Stacked PRs delayed
staging feedback; next time we should reserve review time and merge smaller
vertical slices.

**Carry forward:** #97/#108 vague-question
handoff; #101/#105 probability validation and broader nonacademic evidence.
#81 is closed now that its sub-issues #82 and #83 are done. #87 is closed with
each item checked off or moved (vague-word guidance to #97/#108); #88 stays open.
#10 is closed as delivered in Ask AI, and #47 as loaded on both environments
(its stale-row test is noted as not done). #11, #15, #18 and #71 are closed as
not planned, and #12 too after its preferences part shipped in Ask AI (#78);
each has a comment saying why. #50 stays open. Keep unfinished issues on the Project and
roll them into the next work period. #96 was closed unmerged after the handoff
design changed. Maintenance #33/#114/#36/#35/#115 is merged (#35: Django 6.1.4,
CI green on `main`); #115 superseded the closed, unmerged #92. Final handoff work (#117) adds the retrospective and
verification checklist; review/merge the required documents to main and
preserve production A/B data during the announced course window.
