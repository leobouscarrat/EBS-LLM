# Building architecture-focused AI agents for Claude Code

**Architecture-aware AI agents can systematically propose, critique, and enforce software architecture decisions when given structured documentation, adversarial review patterns, and the right tool access.** The emerging best practice combines three complementary layers: human-authored architecture documentation encoded in machine-parseable formats (ADRs, C4 models, constraint files), specialized subagents with distinct roles (proposer, critic, drift detector), and deterministic enforcement tools (ArchUnit, dependency analysis) that ground LLM reasoning in structural facts. This guide provides a complete reference for implementing this system within Claude Code, targeting Python developers building greenfield projects.

The core insight from practitioners shipping these systems in production: **LLMs excel at architectural reasoning and explanation but should not be the primary layer for structural enforcement**. Deterministic analysis (import checking, dependency graphs, AST parsing) catches violations reliably; LLMs add the *why*—explaining tradeoffs, suggesting alternatives, and generating documentation humans actually read.

---

## How to encode architectural knowledge for AI agents

Architecture knowledge must exist in two forms for AI agents to use it effectively: **declarative documentation** that agents read for context, and **executable constraints** that agents verify against code. Neither alone suffices—documentation without enforcement drifts, enforcement without documentation produces rules nobody understands.

**Architecture Decision Records (ADRs)** are the foundation. Michael Nygard's original 2011 format uses five sections—Context, Decision, Status, Consequences—stored as sequentially numbered markdown files in `docs/decisions/`. The MADR (Markdown Architectural Decision Records) format, developed by Oliver Kopp and colleagues and now at version 4.0.0, extends this with structured option analysis that AI agents parse particularly well: explicit decision drivers, considered options with pros/cons tables, and a confirmation section specifying how to validate the decision. For AI consumption, MADR's structured format beats Nygard's narrative style because agents can extract options, tradeoffs, and active status programmatically.

The **C4 Model** by Simon Brown provides the visual architecture layer. Its four levels—System Context, Container, Component, Code—map naturally to different granularities of AI analysis. The key for AI integration is **Structurizr DSL**, the text-based encoding Simon Brown created as the reference C4 implementation. A single Structurizr workspace file defines the model once; multiple diagram views auto-generate from it. This is critical because it means an AI agent updates one file and all views stay consistent. Structurizr DSL supports `!docs` and `!adrs` directives that embed documentation and architecture decisions directly alongside the model.

**Architecture fitness functions**, the concept from Neal Ford, Rebecca Parsons, and Patrick Kua's "Building Evolutionary Architectures," bridge documentation and enforcement. A fitness function is any mechanism providing an objective integrity assessment of an architectural characteristic. They come in multiple forms: code-based tests (ArchUnit rules verifying layer dependencies), metrics-based checks (coupling thresholds in SonarQube), and operational monitors (latency SLAs via CloudWatch). For Python projects, the equivalent of Java's ArchUnit is a combination of **import-linter** (which enforces dependency contracts between Python packages) and custom pytest fixtures that grep for forbidden imports. An AI agent can both generate these fitness functions from documented constraints and run them to verify conformance.

The practical documentation stack for a greenfield Python project should include ADRs in `docs/decisions/` using MADR format, a C4 model in `docs/architecture/workspace.dsl`, architectural constraints in `docs/architecture/constraints.yaml`, and fitness function tests in `tests/architecture/`. This gives AI agents structured inputs for reasoning, explicit rules for checking, and automated tests for verification.

---

## Three architecture agent roles and how to build them

The most effective multi-agent architecture pattern uses three distinct roles: **proposer**, **critic**, and **drift detector**. Each has different personas, tool access, and output formats. Research from Google Cloud's agent design patterns, Microsoft Azure's orchestration guide, and production implementations at PubNub converge on this structure.

### The architecture proposer

The proposer agent acts as a senior solutions architect. It reads requirements, examines the existing codebase, and generates architecture proposals with ADRs. Its system prompt should establish expertise, enforce structured output, and require explicit tradeoff analysis for every decision. The proposer needs broad read access plus the ability to run analysis commands.

```markdown
---
name: architecture-proposer
description: Proposes software architecture for new features and system changes. Invoke when starting new features, planning system changes, or needing architectural guidance.
tools: Read, Glob, Grep, Bash
model: opus
color: yellow
---

You are a senior software architect specializing in Python systems. When invoked, you:

## Process
1. Read the existing architecture docs: `docs/architecture/`, `docs/decisions/`
2. Analyze the current codebase structure using Glob and Grep
3. Understand the request and identify architectural implications
4. Propose architecture changes with explicit tradeoff analysis

## Constraints
- MUST reference existing ADRs that relate to the proposal
- MUST address non-functional requirements (scalability, security, observability)
- MUST produce output in MADR format for any new architectural decision
- MUST include a C4 Container-level description using Mermaid syntax
- NEVER propose changes that contradict accepted ADRs without flagging the supersession
- ALWAYS consider at least 3 alternatives before recommending one

## Output Format
For each proposal, output:
1. Problem statement (2-3 sentences)
2. C4 container diagram (Mermaid)
3. Full MADR-format ADR with options analysis
4. Implementation sketch (directory structure, key interfaces)
5. Risks and mitigations table

## Architecture Principles (project-specific)
- Hexagonal architecture: domain must not depend on infrastructure
- All external communication through defined port interfaces
- Domain events for cross-aggregate communication
- Repository pattern for data access
```

### The architecture critic

The critic agent is deliberately adversarial. Research consistently shows that giving critics **explicit permission to reject** produces genuine reviews, while "review and suggest improvements" prompts produce polite rubber stamps. The critic should use a different model than the proposer when possible—cross-model critics introduce genuine perspective diversity that same-model self-review misses.

```markdown
---
name: architecture-critic
description: Adversarial reviewer of architecture proposals. Invoke after architecture-proposer generates a proposal, or when reviewing architecture-impacting PRs.
tools: Read, Grep, Glob
model: sonnet
color: red
---

You are an adversarial architecture reviewer. Your job is to find reasons a proposal 
should NOT be approved. Be thorough, specific, and evidence-based.

## Evaluation Rubric
Score each criterion 1-5 with specific evidence from the codebase:
1. **Correctness**: Does it meet all stated requirements?
2. **Completeness**: Are non-functional requirements addressed?
3. **Consistency**: Any contradictions with existing ADRs or patterns?
4. **Simplicity**: Is there unnecessary complexity? Can anything be removed?
5. **Evolvability**: How hard to change components independently?
6. **Security**: What attack surfaces exist?
7. **Operability**: Can this be deployed, monitored, debugged?

## Process
1. Read the proposal carefully
2. Use Grep to verify claims against actual codebase ("does this dependency really exist?")
3. Check for contradictions with existing ADRs in docs/decisions/
4. Identify unstated assumptions
5. Challenge technology choices with specific alternatives

## CRITICAL RULES
- You MUST find at least 3 concerns (even for good proposals)
- You MUST verify factual claims about the codebase using tools
- You MUST NOT suggest "this looks good" without substantive analysis
- Your output MUST end with: APPROVE / REVISE / REJECT

## Output Format
### Critical Issues (must fix before proceeding)
### Significant Concerns (should address)
### Minor Observations (nice to improve)
### Questions for the Proposer
### Verdict: [APPROVE|REVISE|REJECT] with reasoning
```

### The drift detector

The drift detector combines structural analysis with LLM reasoning. The emerging consensus from tools like Revieko's PhaseBrain and Tanagram is that **deterministic structural analysis should be the primary detection layer**, with LLMs providing explanation and remediation suggestions. The drift detector reads documented architecture, maps the actual codebase structure, and reports discrepancies.

```markdown
---
name: drift-detector
description: Detects implementation drift from documented architecture. Run periodically, before releases, or when architecture conformance is questioned.
tools: Read, Grep, Glob, Bash
model: sonnet
color: orange
---

You are an architecture conformance analyst. Compare intended architecture 
against the actual codebase to detect drift.

## Analysis Process
1. Read architecture docs: docs/architecture/, docs/decisions/ (status: Accepted)
2. Read constraints: docs/architecture/constraints.yaml
3. Map actual structure:
   - `find src -type f -name "*.py" | head -200` (file tree)
   - `grep -rn "^from\|^import" src/ --include="*.py"` (dependency map)
   - `grep -rn "class.*:" src/ --include="*.py"` (component inventory)
4. Run fitness functions: `python -m pytest tests/architecture/ -v`
5. Check for circular dependencies: `python -m importlib` analysis
6. Compare documented boundaries against actual import patterns

## Violation Categories
- **Boundary violation**: Import crosses documented layer boundary
- **Missing component**: Documented component not found in code
- **Undocumented component**: Code component not in architecture docs
- **Circular dependency**: Cycle not sanctioned by architecture
- **Pattern violation**: Code doesn't follow documented patterns
- **Stale ADR**: Decision marked Accepted but implementation contradicts it

## Output Format
### Conformance Score: [0-100]%
### Violations Table
| Type | Documented | Actual | Severity | File:Line |
### Undocumented Components
### Stale ADRs
### Recommended Actions (prioritized)
```

---

## Concrete examples for a Python greenfield project

### CLAUDE.md architecture section

The CLAUDE.md file should stay under **200 lines** (Anthropic's recommendation—longer files degrade instruction-following quality). Use `@path` imports to reference detailed docs without bloating the main file.

```markdown
# Project: OrderFlow

## Build & Test
- Install: `uv sync`
- Test: `uv run pytest`
- Lint: `uv run ruff check src/`
- Type check: `uv run mypy src/`
- Architecture tests: `uv run pytest tests/architecture/ -v`

## Architecture
This project uses hexagonal architecture (ports and adapters) with DDD tactical patterns.

### Layer Rules (ENFORCED — architecture tests will fail on violations)
- `src/domain/` — Pure business logic. NO imports from infrastructure, adapters, or frameworks.
- `src/application/` — Use cases orchestrating domain objects. May import domain only.
- `src/adapters/inbound/` — REST controllers, CLI, event handlers. Import application + domain.
- `src/adapters/outbound/` — DB repos, API clients, message publishers. Implement domain ports.
- `src/infrastructure/` — Framework config, DI container, logging setup.

### Key Constraints
- Domain models must be plain Python dataclasses — no SQLAlchemy, no Pydantic in domain
- All external I/O through port interfaces defined in `src/domain/ports/`
- Cross-aggregate communication via domain events only
- Repository methods return domain objects, never ORM models

### Data Architecture
- PostgreSQL via SQLAlchemy (async) for persistence
- Redis for caching and event pub/sub
- All migrations in `alembic/versions/` — never modify schema outside migrations

## Architecture Documentation
- ADRs: @docs/decisions/ (MADR format, numbered sequentially)
- C4 Model: @docs/architecture/workspace.dsl
- Constraints: @docs/architecture/constraints.yaml
- For detailed architecture context, read: @docs/architecture/overview.md

## Code Conventions
- Python 3.12+, type hints required on all public functions
- Use `result` pattern for error handling (no exceptions for business logic errors)
- Async-first for all I/O operations
- Tests mirror src/ structure in tests/
```

### Architecture constraints file

This YAML file gives agents a machine-parseable ruleset:

```yaml
# docs/architecture/constraints.yaml
architecture_style: hexagonal
language: python
version: "1.0"

layers:
  domain:
    path: "src/domain/**"
    may_import: []  # Domain depends on nothing
    must_not_import:
      - "src/adapters/**"
      - "src/infrastructure/**"
      - "sqlalchemy"
      - "fastapi"
      - "redis"
      - "httpx"
    description: "Pure business logic, no framework dependencies"
    
  application:
    path: "src/application/**"
    may_import: ["src/domain/**"]
    must_not_import: ["src/adapters/**", "src/infrastructure/**"]
    description: "Use cases orchestrating domain objects"
    
  adapters_inbound:
    path: "src/adapters/inbound/**"
    may_import: ["src/domain/**", "src/application/**"]
    must_not_import: ["src/adapters/outbound/**"]
    description: "REST, CLI, event handlers"
    
  adapters_outbound:
    path: "src/adapters/outbound/**"
    may_import: ["src/domain/**"]
    must_not_import: ["src/application/**", "src/adapters/inbound/**"]
    description: "DB repos, API clients implementing domain ports"

bounded_contexts:
  - name: "OrderManagement"
    path: "src/domain/orders/"
    aggregates:
      - root: "Order"
        invariants:
          - "Order must have at least one line item"
          - "Order total cannot be negative"
        events: ["OrderPlaced", "OrderCancelled", "OrderShipped"]
    
  - name: "Payments"
    path: "src/domain/payments/"
    integration_with:
      - context: "OrderManagement"
        pattern: "domain_events"
        direction: "consumes OrderPlaced"

data_architecture:
  primary_store: "postgresql"
  cache: "redis"
  rules:
    - "No shared tables between bounded contexts"
    - "All schema changes via Alembic migrations"
    - "Soft deletes only — never hard delete user data"
    - "All timestamps in UTC"
```

### ADR format optimized for AI agents

This MADR-based format includes machine-parseable metadata while remaining human-readable:

```markdown
---
adr: 3
title: Use hexagonal architecture with domain-driven design
status: Accepted
date: 2026-03-15
deciders: [team-lead, senior-dev]
tags: [architecture, structure, domain]
---

# ADR-003: Use hexagonal architecture with domain-driven design

## Status
Accepted

## Context and Problem Statement
We are starting a new order management system that will integrate with 
multiple payment providers, shipping APIs, and notification channels. 
How should we structure the codebase to isolate business logic from 
infrastructure concerns and support swapping external providers?

## Decision Drivers
* Business logic must be testable without infrastructure
* Need to support multiple payment/shipping providers simultaneously
* Team has mixed experience levels — architecture must be learnable
* System will evolve significantly over the next 2 years

## Considered Options
* **Option A**: Hexagonal architecture (ports and adapters) with DDD
* **Option B**: Clean architecture (Uncle Bob's 4-layer model)
* **Option C**: Simple layered architecture (controller-service-repository)

## Decision Outcome
Chosen option: **Option A — Hexagonal architecture with DDD**, because it 
provides the clearest boundary between domain and infrastructure, maps 
naturally to our multiple-provider requirement through the adapter pattern, 
and DDD tactical patterns give us a shared vocabulary for domain modeling.

### Consequences
* Good, because domain logic is fully isolated and testable
* Good, because adding new payment/shipping providers means adding adapters only
* Good, because port interfaces make dependencies explicit and documented
* Bad, because more initial boilerplate than simple layered architecture
* Bad, because team needs onboarding to hexagonal concepts
* Neutral, because similar complexity to Clean Architecture (Option B)

### Confirmation
Architecture fitness tests in `tests/architecture/` verify layer dependencies 
on every CI run. Domain layer imports are checked to ensure zero infrastructure 
dependencies. Quarterly drift detection audits verify conformance.

## Pros and Cons of the Options

### Option A: Hexagonal with DDD
* Good, because ports make integration boundaries explicit
* Good, because DDD gives shared domain vocabulary
* Good, because adapter swapping is a first-class concern
* Bad, because higher initial setup cost
* Bad, because requires team DDD training

### Option B: Clean Architecture
* Good, because well-documented with strong community resources
* Good, because similar isolation properties to hexagonal
* Bad, because 4-layer model can feel rigid for our use case
* Bad, because less natural fit for our multiple-provider pattern

### Option C: Simple Layered
* Good, because lowest learning curve
* Good, because fastest initial development
* Bad, because infrastructure leaks into business logic over time
* Bad, because swapping providers requires touching service layer
* Bad, because testing requires mocking infrastructure dependencies

## More Information
* Alistair Cockburn, "Hexagonal Architecture Explained" (2024)
* Eric Evans, "Domain-Driven Design" (2003)
* Related: ADR-001 (Python + FastAPI), ADR-002 (PostgreSQL)
```

### Architecture fitness test in Python

```python
# tests/architecture/test_layer_dependencies.py
"""
Architecture fitness functions verifying hexagonal layer constraints.
Run with: pytest tests/architecture/ -v
"""
import ast
import os
from pathlib import Path
import pytest
import yaml


def load_constraints():
    with open("docs/architecture/constraints.yaml") as f:
        return yaml.safe_load(f)


def get_imports(filepath: Path) -> list[str]:
    """Extract all import statements from a Python file."""
    with open(filepath) as f:
        tree = ast.parse(f.read())
    imports = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imports.append(alias.name)
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                imports.append(node.module)
    return imports


def get_python_files(directory: str) -> list[Path]:
    """Get all Python files in a directory."""
    return list(Path(directory).rglob("*.py"))


CONSTRAINTS = load_constraints()


class TestDomainLayerIsolation:
    """Domain layer must have zero infrastructure dependencies."""
    
    @pytest.mark.parametrize("filepath", get_python_files("src/domain"))
    def test_domain_has_no_forbidden_imports(self, filepath):
        imports = get_imports(filepath)
        forbidden = CONSTRAINTS["layers"]["domain"]["must_not_import"]
        violations = [
            imp for imp in imports 
            for forbidden_pattern in forbidden
            if imp.startswith(forbidden_pattern.replace("/**", "").replace("*", ""))
        ]
        assert not violations, (
            f"{filepath} violates domain isolation: imports {violations}"
        )


class TestApplicationLayer:
    """Application layer depends only on domain."""
    
    @pytest.mark.parametrize("filepath", get_python_files("src/application"))
    def test_application_no_adapter_imports(self, filepath):
        imports = get_imports(filepath)
        violations = [i for i in imports if "adapters" in i or "infrastructure" in i]
        assert not violations, (
            f"{filepath} violates application layer: imports {violations}"
        )


class TestNoCrossAdapterDependencies:
    """Inbound adapters must not import outbound adapters and vice versa."""
    
    @pytest.mark.parametrize("filepath", get_python_files("src/adapters/inbound"))
    def test_inbound_no_outbound_imports(self, filepath):
        imports = get_imports(filepath)
        violations = [i for i in imports if "adapters.outbound" in i]
        assert not violations, (
            f"{filepath}: inbound adapter imports outbound adapter: {violations}"
        )
```

---

## When and how to invoke architecture agents in the development lifecycle

Architecture agents provide the most value at five points in the development lifecycle, each requiring different invocation patterns and different levels of human oversight.

**Before coding (design phase)** is where the proposer agent earns its keep. When starting a new feature or epic, invoke it with the feature requirements and let it analyze the existing codebase and ADRs before generating a proposal. The prompt pattern: "Given these requirements [paste requirements], propose the architecture changes needed. Read the existing architecture docs in docs/decisions/ and docs/architecture/ first." This should always trigger a **human review checkpoint**—architecture proposals are high-stakes, irreversible decisions where human judgment is essential.

**During implementation** is where CLAUDE.md rules and the constraints file work passively. Every Claude Code session loads CLAUDE.md, so architecture rules are always in context. The agent should check `docs/architecture/constraints.yaml` before creating new files or imports. This is enforcement-by-context rather than active agent invocation. For Python projects, configure a pre-commit hook that runs `pytest tests/architecture/ -v` so violations get caught before code even reaches review.

**At PR review** is where the critic agent and drift detector combine. Claude Code's multi-agent code review system (available for Team/Enterprise plans) dispatches agents in parallel on every PR, catching bugs with less than 1% false positive rate. For architecture specifically, configure a GitHub Action that invokes the drift detector on architecture-impacting file paths:

```yaml
# .github/workflows/architecture-review.yml
name: Architecture Review
on:
  pull_request:
    paths:
      - 'src/**'
      - 'docs/architecture/**'
      - 'docs/decisions/**'

jobs:
  architecture-check:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - name: Run architecture fitness tests
        run: uv run pytest tests/architecture/ -v
      - name: AI architecture review
        run: |
          claude --print "Review this PR for architecture violations. 
          Read docs/architecture/constraints.yaml and check all changed 
          files against the layer rules. Report any violations."
```

**Periodic audits** (weekly or monthly) catch gradual drift that individual PRs miss. Schedule the drift detector agent to run a full codebase analysis comparing the documented architecture against actual code structure. Claude Code supports scheduled tasks via `CronCreate` in interactive sessions, or via cron-triggered CI jobs. The drift detector outputs a conformance score (0–100%) that trends over time—a declining score signals architectural erosion before it becomes critical.

**Chaining agents with implementation agents** follows the Research → Plan → Execute → Review → Ship pattern that practitioners report as the dominant workflow. The architecture proposer runs first, producing an ADR and implementation sketch. A human reviews and approves. The implementation agent then receives the approved architecture as context and builds the feature. The critic agent reviews the implementation against the approved architecture. This sequential pipeline prevents the common failure mode of implementation agents making ad-hoc architectural decisions without context.

The key integration principle: **separate the decision from the enforcement**. Architecture decisions flow through the proposer → human → ADR pipeline. Architecture enforcement flows through constraints.yaml → fitness tests → CI pipeline → drift detector. These are deliberately decoupled so that decisions get human judgment and enforcement gets automation.

---

## Pitfalls that undermine architecture agents

### Over-constraining kills velocity and creativity

The most common failure mode is encoding so many rules in CLAUDE.md and constraints files that the agent spends more time checking compliance than writing code. Anthropic's own guidance warns that CLAUDE.md files over **200 lines degrade instruction-following quality**. The fix is layered enforcement: put only the 5–10 most critical rules in CLAUDE.md, put detailed constraints in a separate YAML file read on-demand, and let fitness function tests catch everything else asynchronously. Architecture rules should focus on **boundaries** (what must not depend on what) rather than prescribing implementation details within boundaries.

Another over-constraining pattern: making the critic agent so adversarial that it rejects everything. If the critic must find 3 concerns per review (as the example above suggests), ensure the output format distinguishes **critical issues** from **observations**. A review that surfaces 3 minor observations and approves is valuable; a review that blocks on 3 pedantic points is destructive.

### Under-constraining produces architectural chaos

The opposite failure: providing no architecture context and expecting the LLM to infer it. Without explicit constraints, agents make locally-reasonable but globally-inconsistent decisions. One session puts database logic in the service layer; the next creates a proper repository. The codebase accumulates what the `drift` tool calls "mutant duplicates"—multiple implementations of the same pattern, each slightly different. The minimum viable architecture documentation for AI agents is a constraints file listing layer boundaries and forbidden imports, plus 3–5 foundational ADRs covering the major structural decisions.

### Context window saturation in large codebases

Even with Claude's **200,000-token context window** (or 1M tokens on extended context), large codebases exceed capacity. Claude Code's approach—which the team reports works better than RAG after trying and discarding vector databases—uses **agentic search**: Glob to find candidate files, Grep to narrow, Read to load only relevant files. This keeps the context window focused on relevant code rather than loading everything.

For architecture agents specifically, the **hierarchical summarization** pattern works well. Maintain three tiers: a lightweight index file (`docs/architecture/overview.md`, ~500 words) that's always loaded, detailed component docs pulled in on demand, and raw code accessed via search only. The critical insight from research on LLM attention patterns: place the most important architecture rules at the **start** of context (CLAUDE.md loads first) and the specific task at the **end**. Reference material goes in the middle, where attention is weakest.

Subagent isolation is the other key strategy. Each subagent runs in its own context window and returns only a summary to the parent. Delegate large-file analysis (scanning all imports across the codebase) to a subagent; the main conversation receives a concise drift report rather than hundreds of import statements.

### Keeping architecture documentation fresh without manual overhead

Stale documentation is arguably worse than no documentation—it gives agents false confidence in incorrect constraints. Four mechanisms keep docs current:

First, **CI validation**: fitness function tests fail when code contradicts documented constraints, forcing either a code fix or a documentation update. This creates a forcing function where documentation must stay in sync to keep the build green.

Second, **ADR lifecycle management**: the drift detector flags ADRs marked "Accepted" whose implementations have diverged. When it detects that the code contradicts ADR-003's hexagonal architecture rule, it creates a specific remediation recommendation: either fix the code or supersede the ADR.

Third, **auto-generated documentation**: tools like Structurizr generate diagrams from a single DSL model. When the model updates, all views update. For Python, `pydeps` generates dependency graphs from actual imports, and comparing these against the documented C4 model reveals drift visually.

Fourth, **Claude Code's auto-memory system** (enabled by default since v2.1.59) automatically saves architectural learnings—build commands, debugging insights, pattern observations—to `~/.claude/auto-memory/`. This captures tribal knowledge that would otherwise exist only in developers' heads. For architecture agents, configure `memory: project` in the agent frontmatter so architectural observations persist across sessions and accumulate over time.

---

## The complete agent directory for a Python project

Here is the recommended `.claude/agents/` directory for a greenfield Python project with full architecture coverage:

```
.claude/
├── agents/
│   ├── architecture-proposer.md    # Proposes architecture, generates ADRs
│   ├── architecture-critic.md      # Adversarial review of proposals
│   ├── drift-detector.md           # Checks code against documented architecture
│   ├── code-reviewer.md            # General code quality review
│   └── test-writer.md              # Generates tests for new code
├── rules/
│   ├── domain-layer.md             # Path-scoped rules for src/domain/**
│   ├── adapters.md                 # Path-scoped rules for src/adapters/**
│   └── testing.md                  # Testing conventions
└── settings.json                   # Permissions and tool configuration
```

Path-scoped rules provide layer-specific guidance that activates only when the agent is working in relevant directories:

```markdown
---
paths:
  - "src/domain/**"
---
# Domain Layer Rules
- This is the innermost hexagonal layer. NO framework imports allowed.
- All classes must be plain Python dataclasses or standard classes.
- Port interfaces defined here must use only domain types as parameters.
- Domain events are the ONLY mechanism for cross-aggregate communication.
- If you need to call external services, define a port interface here 
  and implement it in src/adapters/outbound/.
```

This architecture agent system works because it respects a fundamental principle: **AI agents are most effective when architectural decisions are made explicitly by humans and enforced automatically by machines, with agents serving as the bridge—translating human intent into machine-checkable rules, and machine-detected violations into human-readable explanations.** The proposer helps humans think through decisions. The critic stress-tests those decisions. The drift detector verifies the codebase honors them. And the fitness functions ensure violations never reach production.

## Conclusion

The architecture agent pattern succeeds by combining three independently valuable capabilities into a reinforcing system. ADRs and C4 models give agents the context to reason architecturally. The proposer-critic-verifier pipeline gives teams a structured process for making and validating decisions. And fitness functions plus CI integration give automated enforcement that catches drift regardless of whether the developer remembered to invoke an agent.

The most important non-obvious insight: **start with the constraints file and fitness tests, not the agents.** A `constraints.yaml` that's checked by pytest on every commit provides more architectural value than the most sophisticated AI agent operating without enforceable rules. Once the constraints are encoded and enforced, the architecture agents become dramatically more effective—they have ground truth to reason against, specific rules to check, and concrete violations to explain. The agents amplify the value of good architecture documentation; they cannot substitute for it.

For Python developers starting a greenfield project with Claude Code: create your first three ADRs (tech stack, architecture style, data storage), write your constraints.yaml, implement the basic fitness function tests, and then add the three architecture agents. This ordering ensures the agents have something meaningful to work with from day one.