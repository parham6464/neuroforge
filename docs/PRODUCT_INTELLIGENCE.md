# Product Intelligence

> The user's request is the starting point, not the complete specification.

## What it solves

A coding agent asked to "build a store admin panel" typically builds CRUD screens. A product engineer also asks: what happens when a payment callback arrives twice, stock runs out mid-order, a refund is requested after delivery, or two customers buy the last unit? NeuroForge makes those implicit requirements visible **before** implementation and separates what must be built now from what is only a product idea.

## How it works

1. **Bilingual domain detection** (`product.domain.DomainDetector`) scores the 10 YAML packs by weighted keyword hits: request hits weigh `3.0` each (+1 if any), codebase identifier hits weigh `0.5` each (capped). Persian text is normalised (Arabic ی/ک, ZWNJ, digits). The top request-matched domains (typically 1–2) become the product context. If the request is ambiguous, codebase hints may identify a domain with lower confidence; when nothing is convincing the blueprint says so and asks questions instead of guessing.
2. **Requirement discovery** merges the selected packs plus five universal cross-cutting requirements:
   - `universal.access_control`, `universal.input_validation` (essential)
   - `universal.error_handling`, `universal.observability`, `universal.backup_restore` (expected)
3. **Classification** for every requirement:
   - **essential** — correctness, security, data integrity or financial safety. Implement now; do not defer.
   - **expected** — common domain expectation. Implement unless a recorded product decision says otherwise.
   - **optional** — aligned capability; Category C in the blueprint. Evaluate and implement if clearly valuable/feasible, otherwise record the choice.
   - **assumption** — depends on jurisdiction/business model. Recorded as a product confirmation question, never auto-built.
4. **Mentioned vs discovered**: a requirement is `mentioned_in_request` when any of its signal words/phrases appears in the request. Otherwise it is marked **discovered** and shown first in the blueprint. Discovered essential/expected requirements drive the planner's "proactively discovered scope".
5. **Coverage review** (`CompletenessReview`) matches signal tokens against codebase identifiers (file names, symbols, routes, model names/fields). It reports a percentage and missing essentials/expecteds. **This is a keyword signal, not semantic proof of behaviour**; the report says so.
6. **Lifecycles** (`LifecycleEngine`) provide states, allowed transitions, actors, conditions, side effects and failure handling. Unknown transitions or actors are rejected; tests/plans can use them as business rules.

## The ten domain packs

| Pack | Example roles | Lifecycles | Highlights |
|---|---|---|---|
| `ecommerce` | customer, seller, store_admin, support_agent | order, payment | Duplicate-payment prevention, failed-callback recovery, inventory integrity, cancellation, returns/refunds, audit history, staff permissions, shipment tracking, variants |
| `cafe_restaurant` | guest, customer, waiter, barista, kitchen_staff, cashier, manager | dine-in order | Kitchen tickets, real-time item availability, recipe-based ingredient deduction, voids, price/cost history, shift cash settlement, QR table menu, allergens |
| `payments_fintech` | customer, merchant, finance_operator, support_agent, auditor, system | payment intent, refund | Double-entry ledger, idempotency, webhook signature verification, controlled refunds/reversals, audit trail, reconciliation, amount validation, KYC/AML assumption |
| `saas_subscription` | visitor, member, workspace_admin, billing_admin, support_agent, system | subscription | Entitlement enforcement, renewal/dunning, tenant isolation, webhook idempotency, proration, self-service cancel, usage metering |
| `booking_reservation` | customer, staff_member, receptionist, manager, system | booking | Atomic slot locking, UTC + business timezone/DST, cancellation policy, availability rules, no-show, reschedule, reminders, optional deposit |
| `crm` | sales_rep, sales_manager, marketing_user, support_agent, admin, system | lead | Unified timeline, ownership permissions, consent management, assignment, follow-ups, pipeline, duplicate merge, export/erasure |
| `lms_education` | guest, student, instructor, teaching_assistant, admin, finance_operator | enrollment | Server-side lesson gating, course authoring, refund window by progress, progress tracking, assessments, verifiable certificate, signed media links |
| `logistics_delivery` | customer, dispatcher, driver, warehouse_operator, support_agent | delivery | Tracking timeline, proof of delivery, driver assignment/capacity, failed-attempt codes, location history, routing, COD reconciliation, offline idempotent sync |
| `healthcare_clinic` | patient, receptionist, doctor, nurse, clinic_manager, system | appointment | Need-to-know record access, audit log, versioned signed notes, encryption/redaction, prescription safety, consent forms, billing/insurance optional, retention assumption |
| `social_community` | guest, member, moderator, community_admin, system | report | Reporting/moderation queue, block/mute/privacy across surfaces, rate limits, cursor pagination, notifications, account deletion, upload safety, anti-spam, DM assumption |

Each pack also carries user journeys, edge cases, security requirements and testing scenarios. These feed the blueprint, context and business rules.

## Pack schema (to add a domain)

```yaml
id: my_domain
title: Human title
title_fa: عنوان فارسی
keywords: [english, keywords]
keywords_fa: [کلیدواژه, فارسی]
roles: [customer, admin]
entities: [Thing]
lifecycles:
  - name: thing
    states: [new, active, closed]
    transitions:
      - {from: new, to: active, actors: [admin, system], condition: "verified", side_effects: [notify]}
    failure_handling: "What must remain true when this fails."
requirements:
  - id: my.unique_requirement   # globally unique
    title: Requirement statement
    title_fa: عنوان
    category: essential        # essential | expected | optional | assumption
    rationale: why it matters
    risk_if_missing: what breaks
    signals: [identifier, signal, واژه]   # used for request mention + code coverage signals
journeys: [{actor: customer, name: Buy, steps: [browse, pay]}]
edge_cases: ["Two requests race"]
security: ["Server-side ownership check"]
testing: ["Concurrent orders never oversell"]
```

Packs load at first use, validated for required keys, non-empty content and unique ids. Domain detection never silently attaches a low-confidence pack to the blueprint without saying so.

## Anti-overengineering rule

NeuroForge is proactive, not expansionist: essential/expected discoveries become scoped work; optional aligned capabilities are Category C with explicit judgement; assumptions and speculative items are recorded, not forced into the current task. The blueprint lists both `discovered_scope` and `out_of_scope_ideas`, plus `unknown_questions` that only a product owner can settle.

## Known limits

- Packs encode curated common-domain knowledge, not jurisdiction-specific legal/regulatory advice.
- Keyword detection may miss unusual wording or multi-domain products; codebase hints partly compensate.
- Requirements are general by design; a human should still read the blueprint for product-specific gaps.
- Coverage review is identifier-based and heuristic; behavioural verification requires tests/browser/DB evidence.

## Test coverage

`tests/test_product.py` (22 tests) validates every pack schema, bilingual domain detection across all ten domains, discovered requirements for Persian/English requests, optional/assumption classification, coverage signals, lifecycle transitions/actors, and JSON serialisation.
