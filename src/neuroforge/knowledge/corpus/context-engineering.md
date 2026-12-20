---
title: Context engineering for coding agents
url: https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents
publisher: Anthropic engineering and NeuroForge design notes
category: ai-engineering
---
## Context is a budget, not a bucket
Large language models have finite attention budgets. Dumping an entire repository, all memory files and every instruction into each request increases cost and can reduce quality as important details are buried. Effective context engineering treats context as a scarce resource: keep stable instructions and identity minimal and stable, retrieve task-relevant files, symbols and memory just in time, and isolate subtasks with their own focused context and condensed results.

## Memory separation and evidence
Distinguish what lives where: durable project decisions and constraints belong in versioned files; the current plan and task state belong in a task record; raw evidence (test output, logs, screenshots) is referenced by path rather than pasted wholesale; general research and news live in a separate global archive so switching projects does not drag unrelated noise along. Treat remembered facts as fallible: include dates and sources, and re-check critical architectural claims against the codebase.

## Deterministic tools for deterministic work
Prefer code for work that code can do reliably: AST parsing, dependency graphs, running tests, checking database state, computing diffs. Use a model for interpretation, prioritisation and writing where judgement is needed. Verify output with independent signals (tests, persisted state, browser interaction, human review of risky actions) instead of trusting a confident sentence.
