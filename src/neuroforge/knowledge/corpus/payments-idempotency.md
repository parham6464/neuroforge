---
title: Payment correctness, idempotency and reconciliation
url: https://cheatsheetseries.owasp.org/
publisher: OWASP Cheat Sheet Series
category: payments
---
## Idempotency for money-moving operations
Networks time out, users double-click and gateways retry callbacks. Any operation that charges, refunds or pays out should accept an idempotency key from the client or derive a deterministic key from the business event. The server stores the key with the result in the same transaction as the money state change, and a repeated request returns the original result instead of performing the action again. A unique database constraint on the key is the safety net; an in-memory check alone races under concurrency.

## Webhook verification and replay safety
Treat payment callbacks as hostile public input. Verify the cryptographic signature (for example HMAC) over the raw body using a constant-time comparison, check the timestamp to limit replay, and confirm that amount, currency and order reference match what the server expects before marking anything paid. Persist the gateway event id so a redelivered event is a no-op. Do not rely on the browser return URL as proof of payment: verify it with the gateway, or wait for the verified callback. Arrival order is not guaranteed, so a refund event can theoretically be processed before its capture; reconcile by transaction state.

## Ledger thinking and amounts
Store money as integer minor units or validated decimals, never binary floating point. Keep an append-only ledger where each transaction has balanced debits and credits; corrections and refunds are new reversing entries rather than edits to history. Enforce refund limits (never refund more than captured minus already refunded) inside a database transaction with row locks or optimistic version checks. Distinguish payment status from order status so a callback failure cannot leave an order silently marked as paid or unpaid with money taken.

## Reconciliation and failure recovery
Periodically compare internal transaction state with gateway settlement reports and surface mismatches rather than hiding them. Timeouts after submission are ambiguous: mark as pending, query the gateway by reference, and retry status checks with backoff. Tests should cover duplicate callbacks, out-of-order callbacks, concurrent refunds, amount mismatch, signature failure and a timeout followed by a late success.
