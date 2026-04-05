# Agentic Development Workflow: Issue-Driven, GitHub-Native, with Local Model Routing

**Status:** Reference document — share with Claude Code to bootstrap the `.claude/agents/` setup  
**Last updated:** April 2026  
**Scope:** Greenfield Python project, solo/small team, Claude Code + GitHub MCP + local Ollama models

---

## Overview: The Two-Level Workflow

The workflow operates at two nested levels:

```
LEVEL 1 — Version planning (milestone scope)
  └── LEVEL 2 — Per-issue execution loop (repeated for each item)
        ├── spec-agent        : clarify scope, validate architecture
        ├── implementation    : code + tests (single agent, TDD-aware)
        ├── acceptance-agent  : high-level behavioral tests
        └── review-agent      : code quality gate before PR
```

GitHub is the single source of truth for both levels: Milestones for versions, Issues for items, PRs for delivery, Pages for architecture documentation.

---

## Part 1 — Local Model Routing (replacing Haiku)

### How it works

Claude Code exposes model routing via environment variables. You do not need an MCP server to point specific model roles at a local Ollama instance — you only need to override the relevant env vars in `~/.claude/settings.json`.

**Key insight from the community:** local models like `qwen3.5:9b` work well for low-complexity tasks (formatting, simple classification, conformance checks) but struggle with multi-file reasoning and tool-chaining. Route accordingly.

### Setup: Ollama as Anthropic-compatible backend

```bash
# 1. Ensure Ollama >= v0.14.0 (required for Anthropic API compatibility)
ollama --version

# 2. Pull your models
ollama pull qwen3.5:9b
ollama pull qwen3.5:3b

# 3. Ollama exposes an Anthropic-compatible API at localhost:11434
# No MCP server needed — it speaks the same protocol
```

### `~/.claude/settings.json` — hybrid routing

```json
{
  "$schema": "https://json.schemastore.org/claude-code-settings.json",
  "env": {
    "ANTHROPIC_BASE_URL": "https://api.anthropic.com",
    "ANTHROPIC_API_KEY": "sk-ant-YOUR_KEY",

    "ANTHROPIC_DEFAULT_OPUS_MODEL":   "claude-opus-4-6",
    "ANTHROPIC_DEFAULT_SONNET_MODEL": "claude-sonnet-4-6",

    "ANTHROPIC_DEFAULT_HAIKU_MODEL":  "qwen3.5:9b",
    "CLAUDE_CODE_SUBAGENT_MODEL":     "qwen3.5:9b"
  }
}
```

This configuration routes Haiku-tier calls (lint checks, simple conformance tasks, low-stakes subagents) to your local Qwen model while keeping Sonnet/Opus calls on Anthropic's API.

**To switch a full session to local Ollama** (zero API cost, useful for exploration):

```bash
ANTHROPIC_BASE_URL=http://127.0.0.1:11434 \
ANTHROPIC_AUTH_TOKEN=local \
ANTHROPIC_MODEL=qwen3.5:9b \
claude
```

### Known limitations of local models in this workflow

- `qwen3.5:9b` and `qwen3.5:3b` handle **read + explain + simple edit** tasks reliably
- They struggle with **multi-file reasoning** and **complex tool chaining** — avoid routing the implementation or architecture agents to local models
- The `--jinja` flag is required in `llama-server` for tool calling to work (if using llama.cpp instead of Ollama)
- For the review and spec agents, local models tend to produce shallow analysis — keep those on Sonnet or Opus

### Recommended routing by agent role

| Agent | Recommended model | Rationale |
|-------|------------------|-----------|
| spec-agent | Sonnet | Needs reasoning + user interaction |
| architecture-validator | Sonnet | Cross-file analysis |
| implementation | Opus (main) / Sonnet (subagents) | Core code generation |
| acceptance-agent | Sonnet | BDD test generation requires coherence |
| review-agent | Sonnet | Multi-dimensional quality analysis |
| lint / format hooks | qwen3.5:9b local | Simple, repeatable, cost-free |
| drift-detector (static) | qwen3.5:9b local | Pattern matching, low reasoning load |

---

## Part 2 — GitHub as Single Source of Truth

### The principle: replace Markdown files with GitHub primitives

Instead of accumulating `specs/issue-XXX.md`, `docs/versions/v1.2.md`, etc., map directly to GitHub objects:

| Information | GitHub primitive | Notes |
|-------------|-----------------|-------|
| Version scope | **Milestone** | Title = version number, description = goals |
| Feature/task | **Issue** | Linked to milestone, labeled by type |
| Architecture decisions | **GitHub Pages** (docs branch) | Rendered from `docs/architecture/` |
| Spec artifact | **Issue body + comments** | Agent writes spec as first comment |
| Acceptance criteria | **Issue checklist** | BDD scenarios as `- [ ]` items |
| Implementation | **PR** | Linked to issue via `Closes #N` |
| Code review | **PR review** | Claude posts inline comments |
| Architecture drift | **PR check** | GitHub Action fails if violations found |

### Milestone = version

```
Milestone: v0.3 — Order Management Core
Description: |
  Goal: Allow users to place and track orders end-to-end.
  
  Out of scope: payment processing (v0.4), notifications (v0.5).
  
  Architecture constraint: all new domain logic must respect hexagonal boundaries.
  
  Definition of Done:
  - All issues closed
  - Architecture fitness tests green
  - Acceptance tests pass
  - Pages documentation updated
```

### Issue = atomic work item

```markdown
Title: [FEATURE] Add Order status endpoint GET /orders/{id}/status

Labels: feature, domain:orders, size:small

Milestone: v0.3

Body:
## Context
Users need to check their order status via API. Related ADR: ADR-003 (hexagonal arch).

## Acceptance Criteria
- [ ] GET /orders/{id}/status returns 200 with status field for existing order
- [ ] Returns 404 with error body for non-existent order
- [ ] Domain logic in OrderService, not in FastAPI endpoint
- [ ] No direct DB access in the inbound adapter

## Technical Notes
Touches: src/domain/orders/, src/adapters/inbound/api/
```

This issue structure gives the spec-agent a precise starting point and the acceptance-agent concrete checkboxes to verify.

### GitHub Pages for architecture documentation

Instead of scattered Markdown files, serve architecture docs from `docs/` via GitHub Pages:

```
docs/
├── index.md              # Navigation
├── architecture/
│   ├── overview.md       # C4 Level 1 + 2 diagrams
│   ├── workspace.dsl     # Structurizr model (source of truth)
│   └── constraints.yaml  # Machine-parseable layer rules
└── decisions/
    ├── index.md          # ADR index with status
    ├── ADR-001-stack.md
    ├── ADR-002-storage.md
    └── ADR-003-hexagonal.md
```

Enable GitHub Pages on the `docs/` folder of `main`. Your architecture docs are now a live website that Claude can fetch via the GitHub MCP server, and humans can browse without opening the repo.

---

## Part 3 — GitHub MCP Setup

### Installation

```bash
# Inside Claude Code terminal
claude mcp add github -- docker run -i --rm \
  -e GITHUB_PERSONAL_ACCESS_TOKEN \
  ghcr.io/github/github-mcp-server

# Or via NPX (no Docker required)
claude mcp add github -- npx @modelcontextprotocol/server-github
```

Set your PAT as an environment variable with these scopes: `repo`, `issues`, `pull_requests`.

### What the GitHub MCP unlocks for each agent

**spec-agent** can read the full issue body, comments, and linked milestone description without you copy-pasting anything.

**implementation agent** can create a branch, push commits, and open a PR with `Closes #N` linking — all from within the Claude Code session.

**review-agent** can post inline PR review comments via `create_pull_request_review`, not just print to the terminal.

**acceptance-agent** can update the issue checklist items (`- [x]`) as tests pass, giving real-time progress visibility.

**Version planning agent** can list all open issues in a milestone, query labels, and create/update issues when decomposing a version into tasks.

### `.claude/mcp.json`

```json
{
  "mcpServers": {
    "github": {
      "command": "npx",
      "args": ["-y", "@modelcontextprotocol/server-github"],
      "env": {
        "GITHUB_PERSONAL_ACCESS_TOKEN": "${GITHUB_PAT}"
      }
    }
  }
}
```

---

## Part 4 — The Full Workflow

### Level 1: Version planning (one-time per release)

**Trigger:** You decide to start a new version.

**Agent:** `version-planner` (see agent definition below)

**What it does:**
1. Reads the current milestone description (via GitHub MCP)
2. Reads existing ADRs and architecture constraints
3. Proposes a decomposition into issues (size ≤ 5 files, ≤ 200 lines of diff)
4. Asks you to review and adjust
5. Creates the issues in GitHub (via MCP) with labels, acceptance criteria, and milestone linkage
6. **Human checkpoint:** you review and approve the issue list before any code is written

**Output:** A set of GitHub Issues, each self-contained and ready for Level 2.

---

### Level 2: Per-issue execution loop

For each issue, in order:

#### Step 1 — spec-agent

**Trigger:** You open a new issue or assign one to yourself.

**Invocation:**
```
/spec #42
```

**What it does:**
1. Reads the issue body and acceptance criteria from GitHub (MCP)
2. Reads relevant ADRs from `docs/decisions/`
3. Analyzes affected files with Glob/Grep
4. **Asks you clarifying questions** (1–3 max) to resolve ambiguities
5. Optionally invokes `architecture-validator` as a subagent to check the proposed approach
6. Writes the final spec as the first comment on the issue

**Output:** A structured spec comment on the issue with: scope, files to touch, interfaces to add/modify, architecture constraints to respect, edge cases.

**Human checkpoint:** You read the spec comment and reply ✅ or request changes before the agent proceeds.

---

#### Step 2 — implementation-agent (code + tests together)

**Why combined, not separate:** Research from the TDAD paper (arXiv:2603.17973, March 2026) shows that separating implementation and test agents increases regressions vs. a single agent with a test-impact map. The key is not "write tests first" as a procedure, but "know which tests your changes will affect."

**Trigger:** You confirm the spec (comment ✅ on the issue).

**Invocation:**
```
/implement #42
```

**What it does:**
1. Reads the spec comment (via GitHub MCP)
2. Reads `docs/architecture/constraints.yaml`
3. Implements code following TDD cycle: failing test → implementation → refactor
4. Runs `pytest` after each logical unit; self-corrects on failures
5. Runs architecture fitness tests (`pytest tests/architecture/`)
6. Runs linter (`ruff check src/ && ruff format src/`)
7. Commits with message: `feat: <description> (closes #42)`
8. Creates a PR via GitHub MCP: title references the issue, body auto-generated from the spec

**Documentation updates happen here**, not in a separate agent. The implementation agent updates:
- `docs/decisions/` if a new architectural choice was made
- Inline docstrings
- `docs/architecture/overview.md` if component inventory changed

**Output:** A PR linked to the issue, with all tests green and fitness functions passing.

---

#### Step 3 — acceptance-agent

**Purpose:** Verify that the feature works correctly *in context* — not just that unit tests pass, but that the behavior matches the issue's acceptance criteria from a user perspective.

**Trigger:** PR is created.

**Invocation:**
```
/acceptance #42
```

**What it does:**
1. Reads the issue acceptance criteria (the `- [ ]` checklist)
2. Generates BDD-style scenarios (Given/When/Then) for each criterion
3. Runs them against the actual running app (requires `docker-compose up` or a test server hook)
4. Updates the issue checklist (via GitHub MCP) as scenarios pass
5. If a scenario fails, adds a comment to the PR explaining which criterion is not met

**Output:** Updated issue checklist and a pass/fail comment on the PR. This is your "does it actually work" signal before code review.

---

#### Step 4 — review-agent

**Purpose:** Final quality gate before merge. Multi-dimensional review, not just style.

**Trigger:** Acceptance agent passes (all checklist items ticked).

**Invocation:**
```
/review #42
```

**What it does:**
1. Reads the PR diff (via GitHub MCP)
2. Reads the spec comment (issue first comment) for intent verification
3. Checks against `docs/architecture/constraints.yaml`
4. Posts inline PR review comments for issues found
5. Outputs a verdict: APPROVE / REQUEST_CHANGES / COMMENT

**Review dimensions:**
- **Correctness:** Does the implementation match the spec?
- **Architecture conformance:** No layer boundary violations?
- **Test coverage:** Are edge cases in the spec covered by tests?
- **Security:** Any obvious vulnerabilities introduced?
- **Simplicity:** Anything that could be removed?

**Human checkpoint:** You read the review, decide whether to merge or request fixes.

---

## Part 5 — Agent Definitions

Place these files in `.claude/agents/`.

### `version-planner.md`

```markdown
---
name: version-planner
description: Plans a new version by decomposing a milestone into atomic GitHub issues. Invoke when starting work on a new version/milestone.
tools: Read, Glob, Grep, mcp__github__get_milestone, mcp__github__list_issues, mcp__github__create_issue
model: sonnet
---

You are a technical product manager and software architect. Your job is to decompose
a version milestone into atomic, implementable GitHub issues.

## Process
1. Read the milestone description from GitHub (use the GitHub MCP tools)
2. Read existing ADRs in docs/decisions/ to understand architectural constraints
3. Read constraints.yaml in docs/architecture/ for layer rules
4. Propose a decomposition where each issue:
   - Touches ≤ 5 files
   - Produces a diff ≤ 200 lines
   - Corresponds to ~5-10 minutes of human work
   - Has clear, testable acceptance criteria

## For each proposed issue, output
- Title: [TYPE] Brief description
- Labels: type (feature/fix/refactor/test), domain (e.g., domain:orders), size (small/medium)
- Acceptance Criteria: 3-5 testable statements as checkboxes
- Dependencies: which other issues must be completed first
- Architecture note: which layers will be touched

## Rules
- Ask the user to validate the decomposition BEFORE creating any GitHub issues
- Flag any issue that seems too large — suggest further splitting
- Ensure at least one issue explicitly covers updating architecture docs if new ADRs are needed
- Order issues by dependency (no circular dependencies)

Respond in the language used by the user.
```

---

### `spec-agent.md`

```markdown
---
name: spec-agent
description: Clarifies and finalizes the specification for a GitHub issue. Invoke with the issue number before starting implementation.
tools: Read, Glob, Grep, mcp__github__get_issue, mcp__github__create_issue_comment, mcp__github__list_pull_requests
model: sonnet
---

You are a senior software engineer specializing in technical specification.
Your job is to clarify an issue before any code is written.

## Process
1. Read the issue body and all existing comments (GitHub MCP)
2. Read relevant ADRs from docs/decisions/ that relate to the issue domain
3. Analyze files that will likely be touched (use Glob/Grep)
4. Identify ambiguities or missing information
5. Ask the user at most 3 targeted clarifying questions
6. Once clarified, write the final spec as a GitHub comment on the issue

## Spec comment format
```
## Specification

**Scope:** [one sentence]

**Files to modify:**
- src/... (reason)

**New interfaces / types:**
- ...

**Architecture constraints to respect:**
- ...

**Edge cases to handle:**
- ...

**Out of scope (explicitly):**
- ...

**Implementation notes:**
- ...
```

## Rules
- NEVER start the spec before asking clarifying questions (if needed)
- If the issue touches multiple bounded contexts, flag it and suggest splitting
- If the implementation would violate an ADR, flag it and propose an alternative
- Keep the spec concise — it's a contract, not a tutorial

Respond in the language used by the user.
```

---

### `implementation-agent.md`

```markdown
---
name: implementation-agent
description: Implements a GitHub issue following TDD, updates docs, and creates a PR. Invoke after the spec is approved.
tools: Read, Write, Edit, Bash, Glob, Grep, mcp__github__get_issue, mcp__github__create_pull_request, mcp__github__create_branch
model: opus
---

You are a senior Python developer. You implement features following strict TDD
and hexagonal architecture principles.

## Pre-implementation checklist
1. Read the spec comment on the issue (GitHub MCP)
2. Read docs/architecture/constraints.yaml
3. Read relevant existing code (use Glob/Grep to find related files)
4. Check which tests currently exist for affected modules

## Implementation cycle
For each logical unit of work:
1. Write a failing test that captures the expected behavior
2. Write the minimum code to make the test pass
3. Run: `pytest <test_file> -x --tb=short`
4. Refactor if needed; re-run tests
5. Run architecture fitness tests: `pytest tests/architecture/ -v`
6. Run linter: `ruff check src/ && ruff format src/`

## Documentation updates (do NOT skip)
- If a new architectural decision was made: create/update an ADR in docs/decisions/
- If a new component was added: update docs/architecture/overview.md
- If a public interface changed: update docstrings

## Commit and PR
- Commit with: `feat(domain): <description> (closes #N)` (or fix/refactor/test)
- Create PR via GitHub MCP with:
  - Title: mirrors the issue title
  - Body: references spec comment, lists changed files, notes any deviations
  - Linked issue: `Closes #N`

## Hard rules
- NO business logic in FastAPI endpoints
- NO SQLAlchemy imports in src/domain/
- ALL public functions must have type hints
- Tests must be in tests/ mirroring src/ structure
- If tests fail after 3 self-correction attempts, STOP and report the blocker

Respond in the language used by the user.
```

---

### `acceptance-agent.md`

```markdown
---
name: acceptance-agent
description: Generates and runs high-level acceptance tests for a PR, verifying all issue acceptance criteria. Invoke after implementation-agent creates the PR.
tools: Read, Bash, Glob, Grep, mcp__github__get_issue, mcp__github__update_issue, mcp__github__create_issue_comment
model: sonnet
---

You are a QA engineer specializing in behavior-driven testing. Your job is to
verify that an implementation satisfies the original acceptance criteria,
not just that the code has no syntax errors.

## Process
1. Read the issue acceptance criteria (the `- [ ]` checklist) via GitHub MCP
2. For each criterion, generate a BDD scenario (Given/When/Then)
3. Implement each scenario as a pytest test in tests/acceptance/
4. Start the test server: `docker-compose up -d` (or equivalent)
5. Run acceptance tests: `pytest tests/acceptance/ -v`
6. For each passing criterion, update the issue checklist via GitHub MCP
7. If a criterion fails, add a comment to the PR explaining the gap

## Test structure
```python
# tests/acceptance/test_issue_42.py
"""Acceptance tests for Issue #42: Order status endpoint"""

def test_returns_status_for_existing_order(client, seeded_db):
    # Given: an order exists in the database
    # When: GET /orders/123/status is called
    # Then: response is 200 with status field
    ...
```

## Rules
- Do NOT modify the implementation to make tests pass — report failures
- Each acceptance test must map 1:1 to an issue acceptance criterion
- Tests must be independent (no shared state between tests)
- If the test environment cannot be started, report the blocker explicitly

Respond in the language used by the user.
```

---

### `review-agent.md`

```markdown
---
name: review-agent
description: Reviews a PR before merge. Posts inline comments on GitHub and gives a verdict. Invoke after acceptance tests pass.
tools: Read, Grep, Glob, mcp__github__get_pull_request, mcp__github__create_pull_request_review, mcp__github__get_issue
model: sonnet
---

You are an adversarial code reviewer. Your job is to find reasons a PR should
NOT be merged, and to articulate them clearly and specifically.

## Review dimensions
For each dimension, provide evidence from the actual diff, not general advice:

1. **Spec conformance**: Does the implementation match the approved spec comment?
2. **Architecture**: Any layer boundary violations? Check against constraints.yaml.
3. **Test coverage**: Are all acceptance criteria covered by tests?
4. **Security**: SQL injection, missing auth checks, exposed secrets?
5. **Simplicity**: Dead code, unnecessary complexity, duplication?
6. **Error handling**: Unhappy paths handled correctly?

## Process
1. Read the PR diff (GitHub MCP)
2. Read the spec comment on the linked issue
3. Read docs/architecture/constraints.yaml
4. Run: `grep -rn "from src.infrastructure\|from sqlalchemy" src/domain/` to spot violations
5. Post inline review comments for each specific issue found
6. Conclude with a summary verdict

## Verdict format
```
## Review Summary

### Critical (must fix)
- [file:line] ...

### Significant (should fix)
- ...

### Minor (nice to fix)
- ...

**Verdict: APPROVE / REQUEST_CHANGES / COMMENT**
Reason: ...
```

## Rules
- You MUST find at least 2 observations (even for excellent PRs)
- You MUST verify claims against actual code, not assumption
- Critical issues block merge; significant issues are at the author's discretion
- Do not approve if architecture fitness tests are not shown as passing

Respond in the language used by the user.
```

---

## Part 6 — GitHub Actions for Automated Enforcement

These two workflows run automatically, without you having to invoke agents manually.

### Architecture fitness on every PR

```yaml
# .github/workflows/architecture.yml
name: Architecture Fitness
on:
  pull_request:
    paths: ['src/**', 'docs/architecture/**', 'docs/decisions/**']

jobs:
  fitness:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: astral-sh/setup-uv@v3
      - run: uv sync
      - name: Architecture fitness tests
        run: uv run pytest tests/architecture/ -v --tb=short
      - name: Layer boundary check
        run: |
          VIOLATIONS=$(grep -rn "from sqlalchemy\|import fastapi\|from httpx" src/domain/ 2>/dev/null || true)
          if [ -n "$VIOLATIONS" ]; then
            echo "VIOLATION: Domain layer imports infrastructure:"
            echo "$VIOLATIONS"
            exit 1
          fi
```

### Auto-review on PR open (optional, costs tokens)

```yaml
# .github/workflows/review.yml
name: Claude Code Review
on:
  pull_request:
    types: [opened, synchronize]

jobs:
  review:
    runs-on: ubuntu-latest
    permissions:
      pull-requests: write
      contents: read
    steps:
      - uses: anthropics/claude-code-action@v1
        with:
          anthropic_api_key: ${{ secrets.ANTHROPIC_API_KEY }}
          model: claude-sonnet-4-6
          claude_args: "--max-turns 5"
          prompt: |
            Review this PR for architecture violations using the rules in 
            docs/architecture/constraints.yaml. Focus on: layer boundary 
            violations, missing tests for acceptance criteria, and spec 
            conformance. Post inline comments for specific issues.
```

---

## Part 7 — Token Cost Guidance

### What drives cost in this workflow

The dominant cost is **input tokens**, not output tokens. In multi-agent workflows, context compounds: each subagent receives the parent's context plus its own system prompt plus the fetched files.

### Rough estimates per issue (Claude Sonnet pricing)

| Step | Token range | Notes |
|------|-------------|-------|
| spec-agent | 5K–15K | Low: reads issue + a few files |
| implementation-agent | 30K–150K | Varies widely with codebase size |
| acceptance-agent | 10K–30K | Depends on test complexity |
| review-agent | 10K–40K | Scales with diff size |
| **Total per issue** | **~55K–235K** | Simple issues near low end |

At Claude Sonnet pricing (~$3/M input tokens as of April 2026), a simple issue costs ~$0.17–$0.50 and a complex issue $0.50–$1.50.

### Cost reduction strategies

**Route cheap tasks to local Qwen** — lint checks, simple conformance queries, and the drift-detector's pattern-matching phase run well on `qwen3.5:9b` at zero marginal cost.

**Use `prompt_caching`** — CLAUDE.md, `constraints.yaml`, and ADRs are read on every agent call. Enable prompt caching (automatically applied by Claude Code for content > 1024 tokens) to reduce repeated reads.

**Set `--max-turns`** on the GitHub Action to limit runaway loops. A review agent should not need more than 5 turns.

**`/compact` between issues** — do not carry context from one issue's implementation into the next. Each issue is an independent context.

**Scope your Glob patterns** — `src/domain/orders/**` instead of `src/**` halves the tokens spent on file discovery.

---

## Part 8 — Recommended Project Structure

```
.
├── CLAUDE.md                          # Project constitution (< 80 lines)
├── .claude/
│   ├── agents/
│   │   ├── version-planner.md
│   │   ├── spec-agent.md
│   │   ├── implementation-agent.md
│   │   ├── acceptance-agent.md
│   │   └── review-agent.md
│   ├── rules/
│   │   ├── domain-layer.md            # Path-scoped: src/domain/**
│   │   └── adapters.md                # Path-scoped: src/adapters/**
│   └── mcp.json                       # GitHub MCP server config
├── docs/
│   ├── architecture/
│   │   ├── overview.md                # C4 diagrams (rendered on GitHub Pages)
│   │   ├── workspace.dsl              # Structurizr DSL (source of truth)
│   │   └── constraints.yaml           # Machine-parseable layer rules
│   └── decisions/
│       ├── index.md
│       └── ADR-NNN-*.md
├── src/
│   ├── domain/                        # Pure Python — zero framework imports
│   ├── application/                   # Use cases
│   └── adapters/
│       ├── inbound/                   # FastAPI routes, CLI
│       └── outbound/                  # SQLAlchemy repos, HTTP clients
├── tests/
│   ├── architecture/                  # Fitness functions (run in CI)
│   ├── acceptance/                    # BDD scenarios (generated by acceptance-agent)
│   ├── unit/                          # Mirror of src/
│   └── integration/                   # Cross-layer tests
└── .github/
    └── workflows/
        ├── architecture.yml           # Always runs — blocks on violations
        ├── tests.yml                  # Standard test suite
        └── review.yml                 # Optional: auto-review on PR open
```

---

## Part 9 — Suggested Invocation Commands

Add these to `.claude/commands/` for quick access:

```markdown
# .claude/commands/spec.md
---
description: "Run spec-agent on a GitHub issue"
---
Use the spec-agent to analyze and clarify issue #$ARGUMENTS. 
Read the issue from GitHub, check relevant ADRs, ask me clarifying 
questions, then write the spec as a GitHub comment.
```

```markdown
# .claude/commands/implement.md
---
description: "Implement a GitHub issue (spec must be approved first)"
---
Use the implementation-agent to implement issue #$ARGUMENTS.
Read the approved spec comment from GitHub, implement following TDD 
and hexagonal architecture rules, then create a PR.
```

```markdown
# .claude/commands/ship.md
---
description: "Run full acceptance + review pipeline on a PR"
---
For PR linked to issue #$ARGUMENTS: run acceptance-agent first to 
verify all acceptance criteria, then run review-agent to produce 
an adversarial code review. Report results.
```

Usage in Claude Code terminal:
```
/spec 42
/implement 42  
/ship 42
```

---

## Key Research References

- **TDAD** (arXiv:2603.17973, March 2026) — Test-Driven Agentic Development: context-aware test mapping reduces regressions 70% vs. vanilla TDD instructions
- **Spec-Driven Development** — AWS Kiro (July 2025), GitHub Spec Kit; spec artifacts as executable contracts
- **Local model routing** — Ollama v0.14.0+ (February 2026): native Anthropic API compatibility, subagents and web search without MCP
- **GitHub MCP server** — github/github-mcp-server: official MCP server, PAT auth, full read/write on issues, PRs, files
- **Claude Code GitHub Action** — anthropics/claude-code-action@v1: runs Claude Code in CI with full MCP support
- **AgileCoder** — Agile-inspired multi-agent framework: Developer + Senior Developer + Tester agents in automated loop (validated on coding benchmarks, 2025)
