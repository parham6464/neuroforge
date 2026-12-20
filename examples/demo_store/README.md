# Demo Cafe Store

A small dependency-free cafe storefront (Python standard library + SQLite + vanilla JS) used as a **real target** for NeuroForge end-to-end verification. It is intentionally production-shaped enough to exercise real behaviour:

- SQLite schema with `CHECK` constraints and foreign keys
- transactional stock deduction with no overselling under concurrent orders
- idempotency key on order creation (replay returns the original order)
- ownership check (phone) for order lookup and cancellation
- append-only `order_events` audit log
- responsive RTL Persian UI with external JS/CSS and CSP, no third-party requests

Run it:

```powershell
python run.py --port 8765 --db demo.sqlite
```

Run its tests:

```powershell
python -m pytest examples/demo_store/tests -q
```
