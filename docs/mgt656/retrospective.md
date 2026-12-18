# Retrospective — Admit Compass

**Team:** noble-shape

## What worked

Dividing responsibilities across the team allowed us to develop
authentication, college search, AI features, admission estimates,
and deployment in parallel. As these components came together,
we were able to build a connected experience where students could
discover colleges, save a shortlist, compare options, and ask
questions grounded in real data.

One decision that paid off was keeping the AI responsible for
interpreting user intent while letting our database handle filtering,
ranking, and numerical calculations. This made search results easier
to verify and allowed the application to remain useful when an AI
request failed.

## What we would change

We underestimated how much time integration and review would take.
Several pull requests depended on one another, which delayed testing
on staging even when individual features were complete. Next time,
we would merge smaller changes more frequently and reserve time
within each sprint for integration and user testing.

We would also define the limits of our data earlier. Building the
admission outlook taught us how difficult it is to translate historical,
self-reported data into meaningful individual predictions. Establishing
what our data could reliably support before designing the feature
would have helped us set more realistic expectations.

## How our use of AI agents changed

Early in the project, we often asked our coding agents to fix
individual failures. For our natural-language college search,
this led to a growing collection of special-case rules. We eventually
stepped back, compared five language models, redesigned the prompt,
and evaluated the results systematically
([#103](https://github.com/animenzzz128/project-five-guys/pull/103)).
Across three runs of our final 42-case search evaluation, the system
passed 41, 42, and 41 cases respectively.

Manual review remained essential. For example, testing revealed that
searching for "MIT" also returned Smith and Mitchell, despite the
existing automated tests passing
([#110](https://github.com/animenzzz128/project-five-guys/pull/110)).
We corrected the matching logic and added regression tests.

By the end of the project, we spent more time defining acceptance
criteria, designing counterexamples, and evaluating trade-offs before
asking an agent to implement a change. We became much more comfortable
questioning its proposed solutions and rejecting unnecessary complexity.
