# Retrospective — Admit Compass

**Team:** noble-shape · **Written:** December 11, 2026, before final submission.
This reflects the work recorded in our issues, reviews and sprint reports;
the final production walkthrough and course A/B outcome are not yet claimed.

## What worked

We built a connected student journey: discover colleges in federal data, save
a private shortlist, compare schools, and ask questions with traceable sources.
Keeping school identifiers and data provenance in the model made imports
repeatable without losing saved choices. Separate databases, migrations and
an idempotent seed command gave the deployment process a repeatable foundation.
PostgreSQL CI, browser tests and accessibility checks made reviews more useful
than checking screenshots alone.

## What we would change

We allowed too many dependent PRs to accumulate, so completed branch work was
not always available on staging. Next time we would merge smaller vertical
slices, reserve review time during each sprint, and record the deployed commit
alongside acceptance results. Some early stories stayed open even after related
features shipped elsewhere; their exact criteria still need reconciliation.
We would define the model's evidence requirements before promising admission
probabilities: public school statistics and self-reported historical cases
support different claims, and an experimental estimate is not a calibrated
current personal chance. Unvalidated features remain explicit backlog items.

## How our use of AI agents changed

We moved from asking agents to implement a feature to supplying acceptance
criteria, counterexamples and a verification plan. Review caught a seeded
password in the original proposal ([#4](https://github.com/animenzzz128/project-five-guys/pull/4)),
unsupported numbers beside otherwise valid AI citations
([#66](https://github.com/animenzzz128/project-five-guys/pull/66)), and a direct
MIT search that also matched Smith and Mitchell
([#110](https://github.com/animenzzz128/project-five-guys/pull/110)). Each needed
a targeted correction and regression coverage, not just a green general test
suite. The useful division became: agents produce and test candidates; we
set product claims, inspect evidence and decide what is ready to ship. For the
final handoff we now distinguish code merged, deployment observed, and checks
still requiring the service owner.
