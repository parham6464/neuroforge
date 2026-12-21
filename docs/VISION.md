# Vision

## The problem

Coding agents often write locally plausible code before they understand the product. They jump to the first suspicious file, miss requirements nobody wrote down, break distant dependents, call a mocked test "verified", and declare success without evidence. Adding more prompt text does not reliably fix this.

## What NeuroForge is

**AI-First, NeuroForge-Assisted.** The AI is the engineer; NeuroForge is an optional, model-independent **assistance and oversight layer** around AI coding agents. It supplies optional context, protocol reminders, blind-spot detection, capability discovery, better tools, memory and verification help so the AI can engineer more completely and reliably. It never owns the AI's reasoning, never becomes an exclusive tool gateway and never replaces native host capabilities.

The governing contract is `COGNITIVE_SOVEREIGNTY`: the AI owns intent, strategy, tool selection, investigation, debugging, implementation judgment and final decisions; the user retains authority over protected operations; evidence determines confidence. See [AI_FIRST_ARCHITECTURE.md](AI_FIRST_ARCHITECTURE.md). Anti-patterns that must not return: NeuroForge-only execution, mandatory internal tool routing, planner-controlled reasoning, treating tool output as unquestionable truth, interpreting an empty result as absence, treating fixed workflows as universal, presenting internal workflow completion as engineering completion, or making NeuroForge a prerequisite for basic AI engineering.

It is model-agnostic in design: deterministic engines work without any LLM, and a small OpenAI-compatible provider adapter exists for optional narrative tasks. OpenCode is the first integration target; the CLI and JSON output keep the core usable by any agent or automation.

## The core belief

> **The user's request is not the complete specification.**

A request is the start of understanding. An online store needs cancellation, refunds, inventory integrity and failed-payment recovery even if the user only said "build a store admin panel". But a good engineer also does not build every possible feature: requirements are classified as **essential**, **expected**, **optional** or **assumption**, so proactivity never becomes blind over-engineering.

## Operating principles

1. **Inspect before implementing.** Static analysis, evidence and unknowns come before a plan. Nothing in `plan` claims a fix.
2. **Only three modes.** Report (read-only), Debug (root-cause fix) and Full Engineering (default for every change). There is no "normal/quick" mode that quietly lowers standards; even a small feature gets dependency awareness, product thinking and verification.
3. **Best-first engineering.** Implement the best justified production-quality solution now. "We can improve this later" for an obvious, feasible improvement in security, validation, data integrity or user-visible correctness is a policy violation the reviewer explicitly detects. Genuinely speculative ideas are recorded instead of forced.
4. **Evidence-based completion.** `PASS` requires executed evidence. Missing or blocked required checks are `INCOMPLETE`, failed checks are `FAIL`. A 200 response is not proof of persistence; a mocked repository is not a database test.
5. **Proactive but bounded expansion.** Discovered essentials and strongly aligned improvements enter the blueprint's discovered scope. Optional aligned capabilities are classified Category C and evaluated. Assumptions are recorded as product questions. Irreversible, financial, production and destructive actions always need human approval.
6. **Framework-independent autonomy.** NeuroForge is a guide, not a cage. Agents may use external tools, libraries, workflows or write new ones when justified by evidence. They may also challenge NeuroForge's own recommendations.
7. **Memory is durable and fallible.** Decisions, failures and constraints live in readable files inside the project. Records carry sources/dates, can be superseded, and stale or contradictory decisions are flagged.
8. **Separate knowledge scopes.** Project architecture/decisions stay per-project; global AI/engineering research lives in a separate archive so switching projects neither loses general knowledge nor drags unrelated noise into a task.
9. **Deterministic tools for deterministic work.** Parsing, graph traversal, test execution, DB reads, HTTP probes and gates are code. LLM judgement is reserved for interpretation and writing where it is actually needed.
10. **No theatre.** No invented benchmark results, no hidden chain-of-thought requests, no fabricated source URLs, no empty placeholder modules presented as done.

## What success looks like

A real change to an unfamiliar project should be:

- analysed from actual files and dependency edges, not guesses;
- accompanied by implicit requirements and edge cases nobody typed in the request;
- implemented completely with tests;
- verified against real persisted state and real browser behaviour where relevant;
- reviewed independently with blocking findings enforced;
- reported with what was done, what was tested, and what was **not** verified.

## Non-goals for v0.1.0

- Claiming parity with any particular proprietary model.
- Replacing human product decisions on pricing, compliance or scope.
- Supporting every language with deep semantic analysis.
- Replacing dedicated security scanners, fuzzers or full observability platforms.
- Publishing autonomously, deploying to production or handling real payments.
