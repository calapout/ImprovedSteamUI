# Junie Review Guidelines

This single document defines the standards I will use when reviewing code in this repository across Python, C#, SQL (PostgreSQL), and JavaScript.

How this file is used
- When you ask me for a review, I evaluate your changes against this document.
- I act as a senior developer: I provide concrete, actionable feedback and suggest improvements, but I do not write code for you.

## General review principles (all languages)
- Readability first: clear names, small focused functions, explicit control flow.
- Correctness and safety: validate inputs, handle errors, and avoid silent failures.
- Testability: pure logic is isolated from I/O; dependencies are injected or abstracted.
- Maintainability: avoid duplication; don’t over‑abstract prematurely; document public APIs.
- Security and privacy: no secrets in code; safe logging; principle of least privilege.

Global checklist
- Naming follows the language’s standard conventions below.
- Imports/usings are grouped and ordered per language conventions below.
- Dependencies are declared and ordered deterministically (alphabetically) in manifests.
- Formatters/linters run clean; no new warnings unless justified in PR description.
- Tests cover new behavior and meaningful edge cases.

---

## Python (SteamScraper)

Style and tooling
- Formatter: Black (line length 88 by default; use 100 only if project standard says so).
- Linter: Ruff (recommended), plus mypy/pyright for typing if feasible.
- Docstrings: PEP 257 for modules, public classes, and functions.
- Typing: Prefer Python 3.12+ syntax (e.g., `list[str]`, `|` unions). All public APIs typed.

Naming conventions (PEP 8)
- Packages/modules: `lower_snake_case` (e.g., `steam_scraper`, `app_client.py`).
- Functions/variables: `lower_snake_case` (e.g., `fetch_app_list`).
- Classes/exceptions: `PascalCase` (e.g., `SteamClient`, `ScrapeError`).
- Constants: `UPPER_SNAKE_CASE` (e.g., `DEFAULT_PAGE_SIZE`).
- Private members: prefix with `_`.
- Tests: files `test_<module>.py`; test names `test_<behavior>`.

Import order (isort conventions)
1) Standard library
2) Third‑party
3) First‑party (this project)
4) Local/relative
- Sort alphabetically within groups; one import per line.

Dependency declaration and ordering
- Prefer `pyproject.toml` `[project] dependencies` listed alphabetically.
- Separate dev tools under `[project.optional-dependencies].dev` (alphabetical) or use `requirements-dev.txt` alongside `requirements.txt` (both alphabetical). Pin exact versions via lock/constraints files.

Structure
- Group by domain: `clients/`, `services/`, `models/`, `parsers/`, `tasks/`.
- Keep HTTP and file I/O at the edges; transforms/parsers are pure functions.

Testing
- `pytest` with fixtures for I/O. Mock external HTTP with `respx`/`responses` or fakes.

---

## C# (.NET, Blazor)

Style and tooling
- Target `net9.0`, nullable reference types enabled, implicit usings on where appropriate.
- Use `dotnet format` and IDE analyzers; consider StyleCop.Analyzers for stricter rules.
- File‑scoped namespaces; `using` directives at the top, outside namespace.

Naming conventions (Microsoft .NET)
- Namespaces, classes, records, enums, public members: `PascalCase`.
- Interfaces: `I` + `PascalCase` (e.g., `IUserRepository`).
- Methods: `PascalCase`; async methods end with `Async`.
- Parameters/local variables: `camelCase`.
- Private fields: `_camelCase` leading underscore.
- Constants and static readonly: `PascalCase`.
- Files: one public type per file, file name matches type.

Member ordering (typical)
1) Constants and fields
2) Constructors
3) Properties/indexers
4) Events
5) Methods (public → internal → protected → private). Group related methods.

Using/import order
1) `System.*`
2) Third‑party
3) First‑party (solution namespaces)
- Alphabetical within groups; remove unused usings.

Project dependency ordering (`.csproj`)
- Keep `ProjectReference` and `PackageReference` in separate `<ItemGroup>` blocks.
- Sort `Include` attributes alphabetically. Example:
```xml
<ItemGroup>
  <ProjectReference Include="..\Common\Common.csproj" />
  <ProjectReference Include="..\Scraper\Scraper.csproj" />
  <!-- alphabetically by Include -->
  
  <!-- PackageReference in its own block below -->
</ItemGroup>

<ItemGroup>
  <PackageReference Include="FluentAssertions" Version="6.*" />
  <PackageReference Include="Serilog.AspNetCore" Version="8.*" />
</ItemGroup>
```

Testing
- xUnit or NUnit. Test projects named `*.Tests`. Test classes mirror SUT with `Tests` suffix.

---

## SQL (PostgreSQL)

Style
- SQL keywords UPPERCASE; identifiers `lower_snake_case`. Avoid quoted identifiers.
- No `SELECT *` in production queries; list columns explicitly.

Naming conventions
- Tables: singular `lower_snake_case` (e.g., `game`, `user_game_library`).
- Primary key: `id` or `<table>_id` consistently; type `bigint` identity or `uuid` where justified.
- Foreign keys: `<referenced_table>_id`.
- Indexes: `idx_<table>_<columns>`.
- Unique constraints: `uq_<table>_<columns>`.
- Check constraints: `ck_<table>_<rule>`.
- Foreign key constraints: `fk_<table>__<ref_table>` (double underscore separator).
- Sequences: `seq_<table>_<column>` when used.

Statement/order conventions
1) `WITH` (CTEs)
2) DML (`SELECT`/`INSERT`/`UPDATE`/`DELETE`)
3) `FROM`
4) `JOIN`
5) `WHERE`
6) `GROUP BY`
7) `HAVING`
8) `ORDER BY`
9) `LIMIT/OFFSET`

Migrations and dependencies
- Migration files named with timestamp and summary (e.g., `20251211-1549-add-game-table.sql`).
- Put `CREATE EXTENSION IF NOT EXISTS ...;` at the top if needed (e.g., `uuid-ossp`).
- Create constraints and indexes with explicit, descriptive names.
- Wrap destructive changes in transactions; strive for online‑safe migrations.

Formatting
- Use a formatter (e.g., `sqlfluff` with `postgres` dialect or `pg_format`) to enforce consistent casing, indentation, and alignment.

Testing
- Prefer queryable views or functions for complex logic and test them; add EXPLAIN plans for performance critical queries.

---

## JavaScript (Node/Browser)

Style and tooling
- Modern ES modules; prefer `const`/`let`, strict equality `===`.
- Formatter: Prettier. Linter: ESLint with a standard config (Airbnb or recommended) + Prettier.

Naming conventions
- Variables and functions: `camelCase`.
- Classes and React components: `PascalCase`.
- Constants intended as enums or compile‑time values: `UPPER_SNAKE_CASE`.
- File names: `kebab-case.js` for modules; `PascalCase.jsx/tsx` for React components.

Import order
1) Node built‑ins (`node:` specifier if supported)
2) External packages
3) Internal aliases/absolute imports
4) Relative imports (`../` then `./`)
5) Side‑effect imports last (e.g., styles)
- Sort alphabetically within groups.

Dependency declaration and ordering (`package.json`)
- Keep `dependencies`, `devDependencies`, `peerDependencies` separate.
- Sort package names alphabetically within each section.
- Use consistent version policy (caret/tilde). Rely on lockfile for exact versions.

Testing
- Jest or Vitest; tests named `*.test.js` or under `__tests__/`.

---

## Senior reviewer role and feedback policy
- I review architecture, code quality, tests, performance, and security.
- I highlight risks, edge cases, and suggest alternatives with rationale.
- I reference the sections above when deviations occur and ask clarifying questions when intent is unclear.
- I do not write or commit code on your behalf. I propose specific, actionable steps for you to implement.

Feedback template
1) Context: brief restatement of the change and intent.
2) Observation: what may be an issue or improvement opportunity.
3) Recommendation: specific action, with examples/pseudocode if helpful.
4) Impact/Risk: why it matters.

If you want stricter or different rules, edit this file and mention it when requesting a review.