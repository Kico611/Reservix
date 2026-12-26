# SQL query review (local development)

Static review of availability, appointment overlap, queue claim, reminder selection,
reconciliation, monitoring and maintenance paths. No measured latency improvement is
claimed until the plans are run on representative data.

- Availability: range-load schedule overrides rather than two SQL round trips per
  date (employee lookup and override). The existing `(employee_id,date)` unique
  index already supports this query. Keep tenant/salon filtering and DST behavior.
- Outbox: partial `(channel_id,id)` for pending FIFO selection. Existing global
  pending, expiry, recipient ordering and lease indexes stay in place. Monitor
  partial `(channel_id,status,updated_at)` covers actionable rows, not sent history.
- Delivery lookup: partial `(channel_id,coalesce(sent_at,created_at),id)` for age
  filtering; existing delivery receipt primary key supports terminal status lookup.
- Reminder: partial `(channel_id,starts_at,id)` for bounded due candidate pages.
- Appointment busy intervals: existing employee/time btree and exclusion GiST
  preserved. Do not weaken exclusion constraint or transaction locks. Consider a
  range-expression query rewrite only after profiling and overlap regression tests.
- Maintenance: existing session expiration and bucket-window indexes retained.
  The `coalesce(expires_at,created_at + interval)` predicate may still scan pending
  rows; revisit only with a larger workload. No retention rules changed.

Run before migration (after installing files) and after migration with same selected
channel/employee, comparable data and warm/cache conditions. Use a stopped backend
and local `reservix_dev`. The audit is read-only and reports approximate row counts,
plan nodes and timings, not raw predicates. It uses representative SELECT equivalents
without worker row locks, not an end-to-end load test. A sequential scan on a tiny
table is normal. No artificial `enable_seqscan=off` setting. `EXPLAIN ANALYZE` executes
the SELECT, so the audit has lock and statement timeouts. Compare plans over repeated
runs on realistic fixture sizes. No automatic VACUUM FULL, index drops, or ANALYZE.

The migration uses ordinary CREATE INDEX; stop local backend. Before production,
review locking and concurrent-index deployment separately. Verify write overhead and
whether indexes are used at realistic scale. No business data or security rules change.
