# Architecture Decision Records

Short, dated records of non-obvious engineering decisions and their trade-offs. Format:
[Michael Nygard's ADR template](https://github.com/joelparkerhenderson/architecture-decision-record).

| # | Decision | Status |
|---|---|---|
| [0001](0001-layered-backend-package.md) | Migrate the flat backend into a layered `app/` package via shims | Accepted |
| [0002](0002-settings-behaviour-preserving-defaults.md) | Centralise config in pydantic-settings with behaviour-preserving defaults | Accepted |
| [0003](0003-storyprovider-abstraction.md) | A `StoryProvider` interface + network-free `MockStoryProvider` | Accepted |
