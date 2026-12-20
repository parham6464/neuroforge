# Agent Protocol

NeuroForge does not rely on a single mega-prompt. Each role has a narrow mission, explicit inputs/outputs, tool permissions and acceptance criteria (`agents.roles`). Roles may be played by the same model or by no model at all; the **deterministic reviewer and quality gate are what actually block unverified completion**.

## Roles

| Role id | Mission | May use |
|---|---|---|
| `product_architect` | Turn a request into a complete, coherent product definition without over-engineering | read, memory |
| `domain_analyst` | Model business roles, events, state machines and invariants | read, memory |
| `investigator` | Find the root cause with evidence and falsifiable hypotheses | read, tests, test DB, browser |
| `software_architect` | Choose the best-justified architecture and keep contracts/migrations safe | read, memory |
| `implementer` | Deliver the best justified production-quality implementation + tests | read, write source, tests, commands, browser, test DB |
| `code_reviewer` | Independently review the actual diff against the request, blueprint and evidence | read, tests, memory |
| `qa_engineer` | Prove software works from a user's perspective including DB and browser | read, tests, test DB, browser, memory |
| `security_auditor` | Find and verify realistic security/abuse risks | read, tests, test DB (isolated only) |
| `ux_reviewer` | Verify usability and layout on desktop/mobile | read, browser |
| `release_engineer` | Assess readiness, capacity, deployment strategy and rollback | read, tests, memory |

No role is granted production, deployment, financial or destructive permissions. Those always require a human decision through the permission policy.

## Prompt contract

`AgentRole.prompt(task, context)` requires the role to return concise, structured deliverables and explicitly instructs it to:

- report facts, evidence, decisions and assumptions, not private chain-of-thought;
- never claim a test, browser flow or database check ran without evidence;
- stay inside its permissions and request approval for high-risk actions;
- distinguish observed facts, inferences, hypotheses and unknowns.

## Standard workflow

```text
request
  → product_architect + domain_analyst   (what should exist?)
  → software_architect                   (blueprint, affected files, risks, rollback)
  → implementer                          (best-first complete change + tests)
  → qa_engineer / security_auditor / ux_reviewer (real evidence)
  → code_reviewer                        (independent deterministic review)
  → release_engineer                     (when deployment/capacity matters)
  → Quality Gate → completion report
```

Debug missions put `investigator` first and restrict the change to the confirmed root cause. Report missions stop after analysis and may not modify source.

## Independent review (`agents.review`)

`IndependentReviewer(root).review(request, blueprint, changed_files, evidence, findings)` inspects the actual working tree (git changes + untracked files). It checks:

1. **Scope** — changed files versus the blueprint's `affected_files` (tests allowed). Unexpected files produce a medium finding.
2. **Protected files** — `must_not_touch`, `.env*`, keys/pem patterns. Any match is a high, blocking finding.
3. **Anti-deferral** — scans only added diff lines/untracked files for high-signal deferral phrases in English and Persian ("improve this later", temporary workarounds, "بعداً بهترش می‌کنیم", …). High hits block completion.
4. **Security scan** — secrets and dangerous patterns in changed files, merged with supplied findings. High/critical secret/static findings block.
5. **Test evidence** — if code changed (non-doc files), at least one passed test-like evidence item is required; any failed evidence blocks. A 1-file docs change needs no test.
6. **Shortcut markers** — reports suppression-marker patterns in changed lines when no passed evidence exists.

Verdicts: `approved`, `changes_requested` (non-blocking medium findings), `blocked` (any blocking or high/critical finding). The reviewer does not claim to prove absence of defects.

## Self-correction (`agents.self_correct`)

`SelfCorrectionEngine(task, max_attempts=3, memory=...)` records `(hypothesis, action, outcome, category, evidence)` attempts.

| Situation | Decision |
|---|---|
| Attempt succeeded | `done` |
| Identical hypothesis + action already failed | `reassess` (not allowed) — a different hypothesis or discriminating test is required |
| Failure category is `permission_blocked` | `escalate` to human immediately |
| Failed attempts reached `max_attempts` | `escalate` with failure memory |
| New strategy differs and budget remains | `retry`, `strategy_changed=true` |

Every failed attempt is classified (`test_failure`, `wrong_hypothesis`, `environment`, `missing_dependency`, `permission_blocked`, `spec_mismatch`, `flaky_test`, `unknown`) and persisted as a failure-memory record with lesson and timestamp.

## Completion protocol

A coding agent using NeuroForge must:

1. Call `plan` (or read the plan) and respect its mode. In Report Mode, do not edit files.
2. Implement the blueprint plus discovered essential/expected requirements, or record an explicit human product decision for anything not implemented.
3. Execute real tests and real DB/browser checks where applicable; fix failures at the root cause.
4. Run `verify` / `review`; only `PASS` and `approved` permit a "done" claim.
5. Report separately: what was requested, what was additionally discovered/implemented, evidence actually executed, remaining blocked items, and what was **not** tested.
