---
title: Data integrity in Django and PostgreSQL
url: https://docs.djangoproject.com/en/stable/topics/db/transactions/
publisher: Django documentation and PostgreSQL documentation
category: database
---
## Atomic operations and locking
Django's `transaction.atomic()` groups database writes so either all of them commit or none do. For counters such as stock, a read-then-write in Python is a race under concurrent requests: use `select_for_update()` inside `atomic()` (on PostgreSQL or MySQL; SQLite serializes writes) or an atomic database update such as `F('stock') - 1` with a check that the result never goes negative. Keep transactions short and never call an external payment gateway while holding a row lock.

## Constraints belong in the database
Application validation is bypassed by scripts, admin actions and concurrent requests. Use database constraints and indexes for invariants: unique email where required, unique (order, payment) references, check constraints for non-negative quantities or valid states. Django `UniqueConstraint`, `CheckConstraint` and `models.Index` are declared in models and created by migrations. Centralise status transitions in service functions so serializers, admin and background jobs share the same rules.

## Migrations safely
Migrations are part of the product. Review generated migrations before applying, never edit applied migration history to "fix" drift, and test that applying migrations to a fresh database works. For production changes use expand-and-contract: add a nullable column (or default), deploy code that writes both old and new, backfill in batches, then remove the old field in a later migration. Adding a NOT NULL column with a default or a non-concurrent index lock can block large tables.

## Query sanity
Watch for N+1 queries: use `select_related` for foreign keys and `prefetch_related` for many-to-many and reverse relations, and verify with the query log or a query-count assertion. Assert database state after an HTTP test, not only the response code. A 200 response with no persisted row is a failing feature.
