# 1. Migrate the flat backend into a layered `app/` package via shims

Date: 2026-06-19 · Status: Accepted

## Context

The backend grew into two monoliths — `main.py` (~3.5k lines: FastAPI app + ~37 routes +
payments + bot wiring) and `db_com.py` (~3.8k lines: ORM + data access + media delivery +
provider orchestration) — plus a flat set of sibling modules. This is hard to read, test in
isolation, and reason about, and it's the first thing a reviewer sees. A full rewrite is too
risky: the modules import each other widely and have load-bearing import-time side effects
(a valid bot token before import, an engine built at import, env read before import in tests).

## Decision

Refactor **incrementally, leaf-first**, into a layered package:
`app/{core,schemas,db,bot,providers,repositories,services,payments,api,tasks}`. Each slice
moves one concern into `app/`, and the **old module re-exports the moved names** so every
existing call site keeps working unchanged. Each slice must end green on an import smoke test +
`pytest`, and an AST **import-graph guard** test fails if a leaf (`app/core/*`,
`app/bot/instance`, `app/providers/_internal/*`) imports a domain package — keeping the graph
acyclic. The plan and slice order live in [docs/REFACTOR-PLAN.md](../REFACTOR-PLAN.md), derived
from a multi-agent analysis + adversarial review.

## Consequences

- **+** Reviewable history: one concern per commit, suite green throughout; no big-bang risk.
- **+** New code in `app/` is strictly typed (mypy-clean) and unit-testable in isolation.
- **+** Behaviour is preserved by construction (shims re-export, not reimplement).
- **−** A transitional period with two locations (shim + real home) until the final cleanup
  slice removes the shims. Mitigated by re-exporting (never copying) and identity assertions.
- **−** Re-exported-but-internally-unused names need an explicit `# noqa: F401` so the linter
  doesn't strip them (e.g. `UserStates`, the `migrate_db.py` consumers).
