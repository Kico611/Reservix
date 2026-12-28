"""Local read-only plan audit. Run as python -m scripts.sql_query_audit --analyze.

Plans are representative SELECT equivalents, not locked worker transactions.
No secrets, message bodies, customer identifiers or raw plan predicates output.
"""
import argparse
import json
from datetime import timedelta
from uuid import UUID
from sqlalchemy import bindparam, text, Uuid


QUERIES = {
    "pending_queue": """
SELECT o.* FROM outbound_messages o
WHERE o.channel_id = :cid AND o.status = 'pending'
AND o.available_at <= :now
AND coalesce(o.expires_at, o.created_at + interval '5 minutes') > :now
AND NOT EXISTS (SELECT 1 FROM outbound_messages older
 WHERE older.channel_id=o.channel_id AND older.recipient_type=o.recipient_type
 AND older.recipient_value=o.recipient_value AND older.id<o.id
 AND older.status IN ('pending','sending'))
ORDER BY o.id LIMIT 1
""",
    "monitoring_outbox": """
SELECT channel_id,
 count(*) FILTER (WHERE status='pending' AND available_at <= :now AND created_at <= :pending_before),
 count(*) FILTER (WHERE status='sending' AND lease_expires_at <= :now),
 count(*) FILTER (WHERE status='unknown'),
 count(*) FILTER (WHERE status='failed' AND updated_at >= :failure_since)
FROM outbound_messages WHERE channel_id=:cid
AND (status IN ('pending','sending','unknown') OR (status='failed' AND updated_at >= :failure_since))
GROUP BY channel_id
""",
    "delivery_lookup": """
SELECT o.id FROM outbound_messages o LEFT JOIN delivery_reconciliation_jobs j ON j.outbox_id=o.id
WHERE o.channel_id=:cid AND o.status IN ('sent','unknown')
AND o.provider_outbound_message_id IS NOT NULL
AND coalesce(o.sent_at,o.created_at) BETWEEN :lookup_since AND :lookup_until
AND NOT EXISTS (SELECT 1 FROM delivery_receipts r WHERE r.channel_id=o.channel_id
 AND r.provider_message_id=o.provider_outbound_message_id AND r.status IN ('delivered','read','failed'))
AND (j.outbox_id IS NULL OR (j.attempts < 3 AND j.next_check_at <= :now))
ORDER BY coalesce(j.next_check_at,coalesce(o.sent_at,o.created_at)),o.id LIMIT 1
""",
    "reminder_candidates": """
SELECT a.id FROM appointments a JOIN salon_reminder_settings s ON s.salon_id=a.salon_id
JOIN salons l ON l.id=a.salon_id AND l.tenant_id=a.tenant_id
JOIN tenants t ON t.id=a.tenant_id
JOIN whatsapp_channels c ON c.id=a.channel_id
JOIN salon_channels sc ON sc.channel_id=a.channel_id AND sc.salon_id=a.salon_id
WHERE a.channel_id=:cid AND a.source='whatsapp' AND a.status='confirmed' AND s.enabled
AND s.lead_minutes BETWEEN 60 AND 10080 AND l.is_active AND t.status='active'
AND sc.is_active AND c.channel_type='dedicated' AND c.status='active'
AND a.starts_at BETWEEN :reminder_start AND :reminder_end
AND a.starts_at-make_interval(0,0,0,0,0,s.lead_minutes) BETWEEN :reminder_since AND :now
AND a.created_at <= a.starts_at-make_interval(0,0,0,0,0,s.lead_minutes)
AND NOT EXISTS (SELECT 1 FROM appointment_reminders r WHERE r.appointment_id=a.id)
ORDER BY a.starts_at,a.id LIMIT 100
""",
    "busy_intervals": """
SELECT a.starts_at,a.ends_at FROM appointments a
JOIN salons s ON s.id=a.salon_id AND s.tenant_id=a.tenant_id
JOIN employees e ON e.id=a.employee_id AND e.salon_id=s.id
WHERE e.id=:eid AND a.status='confirmed' AND a.starts_at<:range_end AND a.ends_at>:now
ORDER BY a.starts_at
""",
    "schedule_overrides": """
SELECT o.* FROM schedule_overrides o JOIN employees e ON e.id=o.employee_id
JOIN salons s ON s.id=e.salon_id WHERE e.id=:eid AND s.tenant_id=:tid AND s.id=:sid
AND o.date BETWEEN :date_start AND :date_end ORDER BY o.date
""",
}


def summarize_plan(plan):
    # Never print raw EXPLAIN filters (they can contain literal parameters).
    nodes = []
    def walk(node):
        fields = ("Node Type", "Relation Name", "Index Name", "Plan Rows", "Actual Rows",
                  "Actual Loops", "Rows Removed by Filter", "Shared Hit Blocks", "Shared Read Blocks")
        nodes.append({k: node[k] for k in fields if k in node})
        for child in node.get("Plans", []):
            walk(child)
    walk(plan["Plan"])
    result = {"nodes": nodes}
    for k in ("Planning Time", "Execution Time"):
        if k in plan:
            result[k] = plan[k]
    return result


def main():
    from core.database import engine
    from services.postgres.messaging.reconciliation_policy import MAX_AGE, MIN_AGE
    from services.postgres.messaging.reminder_policy import CATCH_UP, MIN_LEAD_MINUTES, MAX_LEAD_MINUTES
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--analyze", action="store_true", help="Execute read-only SELECT plans")
    parser.add_argument("--channel-id", type=UUID)
    parser.add_argument("--employee-id", type=UUID)
    args = parser.parse_args()
    url = engine.url
    if url.get_backend_name() != "postgresql" or url.host not in {"localhost", "127.0.0.1", "::1"} or url.database != "reservix_dev":
        raise SystemExit("SQL audit requires local PostgreSQL reservix_dev")
    results = {}
    try:
        with engine.begin() as conn:
            conn.execute(text("SET TRANSACTION READ ONLY"))
            conn.execute(text("SET LOCAL statement_timeout = '15s'"))
            conn.execute(text("SET LOCAL lock_timeout = '3s'"))
            if conn.scalar(text("SELECT current_database()")) != "reservix_dev":
                raise RuntimeError("Unexpected database")
            now = conn.scalar(text("SELECT clock_timestamp()"))
            cid = args.channel_id or conn.scalar(text("SELECT id FROM whatsapp_channels WHERE status='active' ORDER BY id LIMIT 1"))
            employee_query = "SELECT e.id, s.id AS salon_id, s.tenant_id FROM employees e JOIN salons s ON s.id=e.salon_id"
            if args.employee_id:
                employee = conn.execute(text(employee_query + " WHERE e.id=:eid").bindparams(bindparam("eid", type_=Uuid())), {"eid":args.employee_id}).mappings().one_or_none()
            else:
                employee = conn.execute(text(employee_query + " WHERE e.is_active ORDER BY e.id LIMIT 1")).mappings().first()
            results["sample"] = {"channel_id": str(cid) if cid else None, "employee_id": str(employee['id']) if employee else None, "analyze": args.analyze}
            results["tables"] = [dict(r) for r in conn.execute(text("""SELECT relname, n_live_tup, n_dead_tup FROM pg_stat_user_tables WHERE relname IN ('appointments','outbound_messages','schedule_overrides','delivery_receipts','delivery_reconciliation_jobs') ORDER BY relname""")).mappings()]
            params = dict(cid=cid, now=now, pending_before=now-timedelta(minutes=2), failure_since=now-timedelta(minutes=15), lookup_since=now-MAX_AGE, lookup_until=now-MIN_AGE,
                reminder_start=now+timedelta(minutes=MIN_LEAD_MINUTES)-CATCH_UP, reminder_end=now+timedelta(minutes=MAX_LEAD_MINUTES), reminder_since=now-CATCH_UP,
                range_end=now+timedelta(days=7), date_start=now.date(), date_end=now.date()+timedelta(days=30))
            if employee:
                params.update(eid=employee['id'], tid=employee['tenant_id'], sid=employee['salon_id'])
            prefix = "EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " if args.analyze else "EXPLAIN (FORMAT JSON) "
            for name, sql in QUERIES.items():
                if (name in ('busy_intervals','schedule_overrides') and not employee) or (name not in ('busy_intervals','schedule_overrides') and not cid):
                    results[name] = {"skipped": "no fixture"}
                    continue
                stmt = text(prefix + sql)
                # Bind UUIDs explicitly; dates and datetimes are native driver values.
                for key in ('cid','eid','tid','sid'):
                    if ':'+key in sql:
                        stmt = stmt.bindparams(bindparam(key,type_=Uuid()))
                try:
                    with conn.begin_nested():
                        raw = conn.execute(stmt, params).scalar_one()
                        if isinstance(raw, str): raw = json.loads(raw)
                        results[name] = summarize_plan(raw[0])
                except Exception as exc:
                    # Never leak SQL parameters/connection credentials in the report.
                    results[name] = {"error": type(exc).__name__}
        print(json.dumps(results, indent=2, default=str))
        if any(isinstance(v,dict) and 'error' in v for v in results.values()):
            raise SystemExit(1)
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
