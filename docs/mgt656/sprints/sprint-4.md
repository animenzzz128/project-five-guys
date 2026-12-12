# Sprint 4 — reliable search and grounded answers

**Team:** noble-shape · **Deadline:** December 11, 2026, 11:59 pm ET
**Evidence checked:** December 11, 2026, approximately 10:20 pm ET.

## Goal and shipped work

Make college discovery dependable, answer questions from traceable data, and
connect students' profiles to an explicitly experimental admission outlook.
The following PRs are merged; an open branch is not counted as shipped.

| Outcome | Merged PRs and issue evidence |
| --- | --- |
| Grounded Ask AI with shortlist-wide calculations, citation checks and optional hybrid retrieval | [#66](https://github.com/animenzzz128/project-five-guys/pull/66), [#78](https://github.com/animenzzz128/project-five-guys/pull/78); closed [#77](https://github.com/animenzzz128/project-five-guys/issues/77) |
| Search explanations, malformed-reply recovery, revised model/prompt and six additional filters | [#62](https://github.com/animenzzz128/project-five-guys/pull/62), [#94](https://github.com/animenzzz128/project-five-guys/pull/94), [#103](https://github.com/animenzzz128/project-five-guys/pull/103), [#106](https://github.com/animenzzz128/project-five-guys/pull/106); closed [#93](https://github.com/animenzzz128/project-five-guys/issues/93), [#104](https://github.com/animenzzz128/project-five-guys/issues/104) |
| Search guidance, duplicate-submit prevention, fewer list-page queries and friendlier expired-login handling | [#84](https://github.com/animenzzz128/project-five-guys/pull/84), [#107](https://github.com/animenzzz128/project-five-guys/pull/107), [#89](https://github.com/animenzzz128/project-five-guys/pull/89), [#91](https://github.com/animenzzz128/project-five-guys/pull/91); closed [#85](https://github.com/animenzzz128/project-five-guys/issues/85), [#86](https://github.com/animenzzz128/project-five-guys/issues/86), [#95](https://github.com/animenzzz128/project-five-guys/issues/95) |
| Student-facing experimental admission probability, range and factor explanations from historical SAT/GPA cases; limited activity extension | [#98](https://github.com/animenzzz128/project-five-guys/pull/98); closed [#99](https://github.com/animenzzz128/project-five-guys/issues/99), [#100](https://github.com/animenzzz128/project-five-guys/issues/100), [#102](https://github.com/animenzzz128/project-five-guys/issues/102). Current personal-probability validation is still open. |

## Staging observations and technical depth

Public `/healthz`, `/login/`, `/colleges/` and `/fd986fa` returned 200;
health reported PostgreSQL. The list showed **2,462 colleges**, and the
computer-science filter **826**. Production health/login/colleges and A/B stats
also returned 200; its A/B counts were zero. We did not write production test
visits, reset the experiment or verify a new production promotion.

This audit did not repeat signed-in deployed search/chat/admission flows or
read Render's deployed commit. These remain release checks, not implied by a
healthy public page. [technical.md](../technical.md) links import, structured
AI, quota, eval and browser-test evidence. The recorded 42-case search eval
scores (41/42, 42/42, 41/42) belong to still-open #110, not a new main-branch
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

**Carry forward:** #110/#109 school-name handling; #97/#108 vague-question
handoff; #101/#105 probability validation and broader nonacademic evidence.
#81/#87/#88 need acceptance reconciliation rather than automatic closure.
Earlier #10/#11/#12/#15/#18/#47/#50/#71 remain open; related features do not
satisfy every original criterion. Keep unfinished issues on the Project and
roll them into the next work period. #96 was closed unmerged after the handoff
design changed. Maintenance #33/#114/#36 is merged; #35 remains open and #92
was superseded by #115. Final handoff work (#117) adds the retrospective and
verification checklist; review/merge the required documents to main and
preserve production A/B data during the announced course window.
