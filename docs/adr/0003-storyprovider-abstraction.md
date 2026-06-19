# 3. A `StoryProvider` interface + network-free `MockStoryProvider`

Date: 2026-06-19 · Status: Accepted

## Context

Stories are fetched from four interchangeable scrapers (`conn_to_story`, `storynavigationapi`,
`insta_viewer`, `instagram_direct`) tried in a fixed fallback order. The order and the
normalization were tangled into `db_com`/`main`, each provider returned a slightly different
loose dict, and nothing could run end-to-end without hitting Instagram, a proxy, Playwright and
Redis — making the app impossible to demo or E2E-test safely, and coupling services to scraper
quirks. (The scraping itself is also a ToS grey area, a liability for a public portfolio.)

## Decision

Define a `StoryProvider` Protocol (`app/providers/base.py`) returning a normalized
`StoryResult`, and a `ProviderChain` that reproduces today's behaviour: try providers in order,
skip unavailable ones, swallow a single provider's failure, return the first non-empty result.
Ship a `MockStoryProvider` backed by in-memory fixtures with **zero network/Playwright/Redis**,
selected when `settings().testing` (or an explicit `STORY_PROVIDER=mock`). The real scrapers
become thin adapters behind this interface.

## Consequences

- **+** Dependency inversion: services depend on the interface, not on scraper internals.
- **+** The app runs **end-to-end offline** (demo mode + deterministic E2E) via the mock —
  which also sidesteps the Instagram-ToS concern for a public demo.
- **+** Fallback semantics are unit-tested in isolation (no live providers needed).
- **−** Adapters must map each scraper's loose return shape onto `StoryResult`; the mapping is
  introduced with the scraper-move slice and validated against real responses.
- **−** One more indirection layer; justified by testability and the offline-demo capability.
