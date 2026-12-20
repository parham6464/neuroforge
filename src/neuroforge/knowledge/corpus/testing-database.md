---
title: Database integration testing and safe test data
url: https://docs.pytest.org/en/stable/how-to/fixtures.html
publisher: pytest documentation
category: testing
---
## Test the real database, isolate the data
Database integration tests apply the real schema or migrations to an isolated database, create records, execute application operations and read the state back with a fresh query. SQLite in a temporary file is acceptable for a single-node app that uses SQLite in production; PostgreSQL-specific behaviour (locking, constraints, JSON fields) needs PostgreSQL. Every test run gets a unique run id so concurrent runs never share or delete each other's rows.

## Cleanup must be guaranteed and scoped
Use fixtures with yield or context managers so cleanup runs even when the test fails. Cleanup removes only records tagged with this run id, or simply drops the disposable test database file or container. On shared test databases never issue an unscoped "delete all" from a test. Take a manifest of created rows, delete by (table, primary key, run id), and verify the rows are gone. Refuse to run when the environment variable points at production or the database name looks like production.

## Useful assertions
After an operation, open a new connection or expire the ORM cache before asserting. Check constraints and invalid transitions as well as the happy path: duplicate unique values must raise, negative stock must be rejected, deleting a referenced row must behave as designed. Rollback tests confirm that a failure halfway through a multi-step operation leaves no partial data. Keep test data realistic (real unicode names, large amounts, duplicate emails) rather than only "test1".
