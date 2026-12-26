"""Install Reservix v2 operational monitoring; run from backend on reservix-v2. No database or network calls."""
from pathlib import Path
import subprocess

FILES = {'core/monitoring_policy.py': '"""Pure, deterministic operational alert rules. No personal data."""\n'
                              'from dataclasses import dataclass\n'
                              'from datetime import datetime, timedelta\n'
                              '\n'
                              "HEALTH_CODES = frozenset({'health_missing', 'health_overdue', 'health_incident'})\n"
                              "OUTBOX_CODES = frozenset({'circuit_open', 'outbox_pending_overdue', "
                              "'outbox_stale_claim',\n"
                              "                         'outbox_unknown', 'outbox_failure_burst'})\n"
                              "MAINTENANCE_CODES = frozenset({'maintenance_overdue'})\n"
                              '\n'
                              '@dataclass(frozen=True)\n'
                              'class Finding:\n'
                              '    code: str\n'
                              "    severity: str = 'warning'\n"
                              '    intervention_required: bool = False\n'
                              '    metric: int = 1\n'
                              '\n'
                              '\n'
                              'def channel_findings(row, *, now, health, outbox):\n'
                              '    findings = []\n'
                              '    if health:\n'
                              "        if row['last_checked_at'] is None:\n"
                              "            findings.append(Finding('health_missing'))\n"
                              "        elif (row['last_checked_at'] < now - timedelta(minutes=10)\n"
                              "              or (row['next_check_at'] is not None and row['next_check_at'] < now "
                              '- timedelta(minutes=3))):\n'
                              "            findings.append(Finding('health_overdue', 'critical', True))\n"
                              "        if row['incident_id'] is not None:\n"
                              "            intervention = bool(row['intervention_required'])\n"
                              "            findings.append(Finding('health_incident', 'critical' if intervention "
                              "else 'warning', intervention))\n"
                              '    if outbox:\n'
                              "        if row['circuit_reason'] is not None and (row['blocked_until'] is None or "
                              "row['blocked_until'] > now):\n"
                              "            manual = row['blocked_until'] is None\n"
                              "            findings.append(Finding('circuit_open', 'critical' if manual else "
                              "'warning', manual))\n"
                              '        for key, code, severity, intervention in (\n'
                              "            ('pending_overdue', 'outbox_pending_overdue', 'warning', False),\n"
                              "            ('stale_claims', 'outbox_stale_claim', 'critical', True),\n"
                              "            ('unknown_count', 'outbox_unknown', 'critical', True),\n"
                              "            ('recent_failures', 'outbox_failure_burst', 'warning', False),\n"
                              '        ):\n'
                              '            count = row[key]\n'
                              "            if count >= (5 if key == 'recent_failures' else 1):\n"
                              '                findings.append(Finding(code, severity, intervention, count))\n'
                              '    return findings\n'
                              '\n'
                              '\n'
                              'def maintenance_findings(*, next_run_at, now):\n'
                              '    if next_run_at is None or next_run_at < now - timedelta(minutes=5):\n'
                              "        return [Finding('maintenance_overdue', 'critical', True)]\n"
                              '    return []\n',
 'models/operational_alert.py': '"""Durable alert history, separate from provider health and delivery state."""\n'
                                'from datetime import datetime\n'
                                'from uuid import UUID, uuid4\n'
                                'from sqlalchemy import BigInteger, Boolean, CheckConstraint, DateTime, '
                                'ForeignKey, Index, Integer, String, Uuid, text\n'
                                'from sqlalchemy.orm import Mapped, mapped_column\n'
                                'from core.database import Base\n'
                                '\n'
                                '\n'
                                'class OperationalAlert(Base):\n'
                                "    __tablename__ = 'operational_alerts'\n"
                                '    __table_args__ = (\n'
                                '        CheckConstraint("severity IN (\'warning\',\'critical\')", '
                                "name='valid_severity'),\n"
                                '        CheckConstraint("metric >= 0 AND observation_count >= 1", '
                                "name='valid_counts'),\n"
                                '        CheckConstraint("last_seen_at >= opened_at AND (resolved_at IS NULL OR '
                                'resolved_at >= last_seen_at)", name=\'valid_times\'),\n'
                                '        CheckConstraint("(channel_id IS NULL AND scope = \'database\') OR '
                                '(channel_id IS NOT NULL AND scope = CAST(channel_id AS text))", '
                                "name='valid_scope'),\n"
                                "        Index('uq_operational_alerts_open', 'scope', 'code', unique=True, "
                                "postgresql_where=text('resolved_at IS NULL')),\n"
                                "        Index('ix_operational_alerts_channel_id', 'channel_id'),\n"
                                '    )\n'
                                '    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)\n'
                                '    scope: Mapped[str] = mapped_column(String(36), nullable=False)\n'
                                '    channel_id: Mapped[UUID | None] = mapped_column(Uuid, '
                                "ForeignKey('whatsapp_channels.id', ondelete='CASCADE'))\n"
                                '    code: Mapped[str] = mapped_column(String(40), nullable=False)\n'
                                '    severity: Mapped[str] = mapped_column(String(8), nullable=False)\n'
                                '    intervention_required: Mapped[bool] = mapped_column(Boolean, '
                                'nullable=False)\n'
                                '    metric: Mapped[int] = mapped_column(BigInteger, nullable=False)\n'
                                '    observation_count: Mapped[int] = mapped_column(BigInteger, nullable=False)\n'
                                '    opened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), '
                                'nullable=False)\n'
                                '    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), '
                                'nullable=False)\n'
                                '    resolved_at: Mapped[datetime | None] = '
                                'mapped_column(DateTime(timezone=True))\n'
                                '\n'
                                '\n'
                                'class OperationalMonitorState(Base):\n'
                                "    __tablename__ = 'operational_monitor_state'\n"
                                "    __table_args__ = (CheckConstraint('id = 1', name='singleton'), "
                                "CheckConstraint('run_count >= 0', name='valid_count'))\n"
                                '    id: Mapped[int] = mapped_column(Integer, primary_key=True, '
                                'autoincrement=False)\n'
                                '    last_run_at: Mapped[datetime | None] = '
                                'mapped_column(DateTime(timezone=True))\n'
                                '    run_count: Mapped[int] = mapped_column(BigInteger, nullable=False, '
                                "server_default=text('0'))\n",
 'alembic/versions/rsvx_monitor_01.py': '"""Operational monitoring and deduplicated alert history."""\n'
                                        'from alembic import op\n'
                                        'import sqlalchemy as sa\n'
                                        '\n'
                                        "revision = 'rsvx_monitor_01'\n"
                                        "down_revision = 'rsvx_maintenance_01'\n"
                                        'branch_labels = None\n'
                                        'depends_on = None\n'
                                        '\n'
                                        '\n'
                                        'def upgrade():\n'
                                        "    op.create_table('operational_alerts',\n"
                                        "        sa.Column('id', sa.Uuid(), nullable=False),\n"
                                        "        sa.Column('scope', sa.String(36), nullable=False),\n"
                                        "        sa.Column('channel_id', sa.Uuid()),\n"
                                        "        sa.Column('code', sa.String(40), nullable=False),\n"
                                        "        sa.Column('severity', sa.String(8), nullable=False),\n"
                                        "        sa.Column('intervention_required', sa.Boolean(), "
                                        'nullable=False),\n'
                                        "        sa.Column('metric', sa.BigInteger(), nullable=False),\n"
                                        "        sa.Column('observation_count', sa.BigInteger(), "
                                        'nullable=False),\n'
                                        "        sa.Column('opened_at', sa.DateTime(timezone=True), "
                                        'nullable=False),\n'
                                        "        sa.Column('last_seen_at', sa.DateTime(timezone=True), "
                                        'nullable=False),\n'
                                        "        sa.Column('resolved_at', sa.DateTime(timezone=True)),\n"
                                        "        sa.PrimaryKeyConstraint('id', "
                                        "name=op.f('pk_operational_alerts')),\n"
                                        "        sa.ForeignKeyConstraint(['channel_id'], "
                                        "['whatsapp_channels.id'], ondelete='CASCADE', "
                                        "name=op.f('fk_operational_alerts_channel_id_whatsapp_channels')),\n"
                                        '        sa.CheckConstraint("severity IN (\'warning\',\'critical\')", '
                                        "name=op.f('ck_operational_alerts_valid_severity')),\n"
                                        "        sa.CheckConstraint('metric >= 0 AND observation_count >= 1', "
                                        "name=op.f('ck_operational_alerts_valid_counts')),\n"
                                        "        sa.CheckConstraint('last_seen_at >= opened_at AND (resolved_at "
                                        "IS NULL OR resolved_at >= last_seen_at)', "
                                        "name=op.f('ck_operational_alerts_valid_times')),\n"
                                        '        sa.CheckConstraint("(channel_id IS NULL AND scope = '
                                        "'database') OR (channel_id IS NOT NULL AND scope = CAST(channel_id AS "
                                        'text))", name=op.f(\'ck_operational_alerts_valid_scope\')))\n'
                                        "    op.create_index('uq_operational_alerts_open', 'operational_alerts', "
                                        "['scope','code'], unique=True, postgresql_where=sa.text('resolved_at IS "
                                        "NULL'))\n"
                                        "    op.create_index('ix_operational_alerts_channel_id', "
                                        "'operational_alerts', ['channel_id'])\n"
                                        "    op.create_table('operational_monitor_state',\n"
                                        "        sa.Column('id', sa.Integer(), nullable=False, "
                                        'autoincrement=False),\n'
                                        "        sa.Column('last_run_at', sa.DateTime(timezone=True)),\n"
                                        "        sa.Column('run_count', sa.BigInteger(), nullable=False, "
                                        "server_default=sa.text('0')),\n"
                                        "        sa.PrimaryKeyConstraint('id', "
                                        "name=op.f('pk_operational_monitor_state')),\n"
                                        "        sa.CheckConstraint('id = 1', "
                                        "name=op.f('ck_operational_monitor_state_singleton')),\n"
                                        "        sa.CheckConstraint('run_count >= 0', "
                                        "name=op.f('ck_operational_monitor_state_valid_count')))\n"
                                        "    op.execute(sa.text('INSERT INTO operational_monitor_state (id) "
                                        "VALUES (1)'))\n"
                                        '\n'
                                        '\n'
                                        'def downgrade():\n'
                                        "    op.drop_table('operational_monitor_state')\n"
                                        "    op.drop_table('operational_alerts')\n",
 'repositories/postgres/monitoring_repository.py': '"""Read operational signals and synchronize only explicitly '
                                                   'evaluated alerts."""\n'
                                                   'from datetime import timedelta\n'
                                                   'from uuid import uuid4\n'
                                                   'from sqlalchemy import bindparam, select, text, update, Uuid\n'
                                                   'from sqlalchemy.dialects.postgresql import insert\n'
                                                   'from core.monitoring_policy import (channel_findings, '
                                                   'maintenance_findings,\n'
                                                   '    HEALTH_CODES, OUTBOX_CODES, MAINTENANCE_CODES)\n'
                                                   'from models.operational_alert import OperationalAlert\n'
                                                   'from models.database_maintenance_state import '
                                                   'DatabaseMaintenanceState\n'
                                                   '\n'
                                                   '# Single aggregate for the configured channels. No payloads '
                                                   'or recipients selected.\n'
                                                   "SNAPSHOT = text('''\n"
                                                   'WITH stats AS (\n'
                                                   ' SELECT channel_id,\n'
                                                   " count(*) FILTER (WHERE status = 'pending' AND available_at "
                                                   '<= :now AND created_at <= :pending_before) AS '
                                                   'pending_overdue,\n'
                                                   " count(*) FILTER (WHERE status = 'sending' AND "
                                                   'lease_expires_at <= :now) AS stale_claims,\n'
                                                   " count(*) FILTER (WHERE status = 'unknown') AS "
                                                   'unknown_count,\n'
                                                   " count(*) FILTER (WHERE status = 'failed' AND updated_at >= "
                                                   ':failure_since) AS recent_failures\n'
                                                   ' FROM outbound_messages\n'
                                                   ' WHERE channel_id IN :ids AND (status IN '
                                                   "('pending','sending','unknown') OR (status = 'failed' AND "
                                                   'updated_at >= :failure_since))\n'
                                                   ' GROUP BY channel_id\n'
                                                   ')\n'
                                                   'SELECT c.id, h.last_checked_at, s.next_check_at, i.id AS '
                                                   'incident_id,\n'
                                                   ' i.intervention_required, b.reason AS circuit_reason, '
                                                   'b.blocked_until,\n'
                                                   ' coalesce(o.pending_overdue, 0) AS pending_overdue,\n'
                                                   ' coalesce(o.stale_claims, 0) AS stale_claims,\n'
                                                   ' coalesce(o.unknown_count, 0) AS unknown_count,\n'
                                                   ' coalesce(o.recent_failures, 0) AS recent_failures\n'
                                                   'FROM whatsapp_channels c\n'
                                                   'LEFT JOIN channel_health_states h ON h.channel_id = c.id\n'
                                                   'LEFT JOIN channel_health_schedules s ON s.channel_id = c.id\n'
                                                   'LEFT JOIN channel_health_incidents i ON i.channel_id = c.id '
                                                   'AND i.closed_at IS NULL\n'
                                                   'LEFT JOIN channel_circuits b ON b.channel_id = c.id\n'
                                                   'LEFT JOIN stats o ON o.channel_id = c.id\n'
                                                   "WHERE c.id IN :ids AND c.status = 'active' AND c.provider = "
                                                   "'whapi'\n"
                                                   'ORDER BY c.id\n'
                                                   "''').bindparams(bindparam('ids', expanding=True, "
                                                   'type_=Uuid()))\n'
                                                   '\n'
                                                   '\n'
                                                   'class MonitoringRepository:\n'
                                                   '    def __init__(self, session):\n'
                                                   '        self.session = session\n'
                                                   '\n'
                                                   '    def sync_scope(self, *, channel_id, evaluated, findings, '
                                                   'now):\n'
                                                   '        scope = str(channel_id) if channel_id is not None '
                                                   "else 'database'\n"
                                                   '        evaluated = frozenset(evaluated)\n'
                                                   '        found = {f.code: f for f in findings}\n'
                                                   '        if len(found) != len(findings) or not found.keys() <= '
                                                   'evaluated:\n'
                                                   "            raise ValueError('Invalid alert findings')\n"
                                                   '        row = OperationalAlert\n'
                                                   '        for code, f in sorted(found.items()):\n'
                                                   '            stmt = insert(row).values(id=uuid4(), '
                                                   'scope=scope, channel_id=channel_id,\n'
                                                   '                code=code, severity=f.severity, '
                                                   'intervention_required=f.intervention_required,\n'
                                                   '                metric=f.metric, observation_count=1, '
                                                   'opened_at=now, last_seen_at=now)\n'
                                                   '            stmt = '
                                                   'stmt.on_conflict_do_update(index_elements=[row.scope, '
                                                   'row.code],\n'
                                                   '                index_where=row.resolved_at.is_(None),\n'
                                                   "                set_={'severity': stmt.excluded.severity, "
                                                   "'intervention_required': "
                                                   'stmt.excluded.intervention_required,\n'
                                                   "                      'metric': stmt.excluded.metric, "
                                                   "'last_seen_at': now,\n"
                                                   "                      'observation_count': "
                                                   'row.observation_count + 1},\n'
                                                   '                where=row.last_seen_at <= now)\n'
                                                   '            self.session.execute(stmt)\n'
                                                   '        missing = evaluated - found.keys()\n'
                                                   '        if missing:\n'
                                                   '            self.session.execute(update(row).where(row.scope '
                                                   '== scope, row.code.in_(missing),\n'
                                                   '                row.resolved_at.is_(None), row.last_seen_at '
                                                   '<= now).values(resolved_at=now))\n'
                                                   '\n'
                                                   '    def observe(self, *, channel_ids, health, outbox, '
                                                   'maintenance, now):\n'
                                                   '        evaluated = (HEALTH_CODES if health else frozenset()) '
                                                   '| (OUTBOX_CODES if outbox else frozenset())\n'
                                                   '        if channel_ids and evaluated:\n'
                                                   '            rows = self.session.execute(SNAPSHOT, '
                                                   'dict(ids=list(channel_ids), now=now,\n'
                                                   '                pending_before=now-timedelta(minutes=2), '
                                                   'failure_since=now-timedelta(minutes=15))).mappings()\n'
                                                   '            for row in rows:\n'
                                                   "                self.sync_scope(channel_id=row['id'], "
                                                   'evaluated=evaluated,\n'
                                                   '                    findings=channel_findings(row, now=now, '
                                                   'health=health, outbox=outbox), now=now)\n'
                                                   '        if maintenance:\n'
                                                   '            due = '
                                                   'self.session.scalar(select(DatabaseMaintenanceState.next_run_at).where(DatabaseMaintenanceState.id '
                                                   '== 1))\n'
                                                   '            self.sync_scope(channel_id=None, '
                                                   'evaluated=MAINTENANCE_CODES,\n'
                                                   '                '
                                                   'findings=maintenance_findings(next_run_at=due, now=now), '
                                                   'now=now)\n',
 'services/postgres/monitoring_scheduler.py': '"""Read-only observation of business state; writes only monitoring '
                                              'tables."""\n'
                                              'import asyncio\n'
                                              'import logging\n'
                                              'import math\n'
                                              'from uuid import UUID\n'
                                              'from sqlalchemy import func, select, text\n'
                                              'from models.operational_alert import OperationalMonitorState\n'
                                              'from repositories.postgres.monitoring_repository import '
                                              'MonitoringRepository\n'
                                              'from services.postgres.maintenance_scheduler import '
                                              'require_local_database\n'
                                              '\n'
                                              'logger = logging.getLogger(__name__)\n'
                                              "LOCK_KEY = 'reservix:operational-monitor:v1'\n"
                                              '\n'
                                              '\n'
                                              'class MonitoringScheduler:\n'
                                              '    def __init__(self, *, session_factory, channel_ids=(), '
                                              'health=False, outbox=False,\n'
                                              '                 maintenance=False, poll_seconds=60.0):\n'
                                              '        ids = tuple(channel_ids)\n'
                                              '        if len(ids) > 100 or len(set(ids)) != len(ids) or any(not '
                                              'isinstance(i, UUID) for i in ids):\n'
                                              "            raise ValueError('Invalid monitoring channel scope')\n"
                                              '        if not math.isfinite(poll_seconds) or poll_seconds <= 0:\n'
                                              "            raise ValueError('Invalid monitoring polling "
                                              "interval')\n"
                                              '        self.session_factory = session_factory\n'
                                              '        self.channel_ids = ids\n'
                                              '        self.health = health\n'
                                              '        self.outbox = outbox\n'
                                              '        self.maintenance = maintenance\n'
                                              '        self.poll_seconds = poll_seconds\n'
                                              '\n'
                                              '    def validate_startup(self):\n'
                                              '        with self.session_factory.begin() as session:\n'
                                              '            require_local_database(session)\n'
                                              '            if session.get(OperationalMonitorState, 1) is None:\n'
                                              "                raise RuntimeError('Monitoring migration "
                                              "required')\n"
                                              "            session.execute(text('SELECT 1 FROM operational_alerts "
                                              "LIMIT 1'))\n"
                                              '\n'
                                              '    def run_once(self):\n'
                                              '        with self.session_factory.begin() as session:\n'
                                              '            require_local_database(session)\n'
                                              '            session.execute(text("SET LOCAL statement_timeout = '
                                              '\'15s\'"))\n'
                                              '            session.execute(text("SET LOCAL lock_timeout = '
                                              '\'3s\'"))\n'
                                              '            if not '
                                              'session.scalar(select(func.pg_try_advisory_xact_lock(func.hashtextextended(LOCK_KEY, '
                                              '0)))):\n'
                                              '                return False\n'
                                              '            state = session.get(OperationalMonitorState, 1, '
                                              'with_for_update=True)\n'
                                              '            if state is None:\n'
                                              "                raise RuntimeError('Monitoring migration "
                                              "required')\n"
                                              '            now = session.scalar(select(func.clock_timestamp()))\n'
                                              '            '
                                              'MonitoringRepository(session).observe(channel_ids=self.channel_ids, '
                                              'health=self.health,\n'
                                              '                outbox=self.outbox, maintenance=self.maintenance, '
                                              'now=now)\n'
                                              '            state.last_run_at = '
                                              'session.scalar(select(func.clock_timestamp()))\n'
                                              '            state.run_count += 1\n'
                                              '        return True\n'
                                              '\n'
                                              '    async def run_forever(self, stop: asyncio.Event):\n'
                                              '        while not stop.is_set():\n'
                                              '            try:\n'
                                              '                await asyncio.to_thread(self.run_once)\n'
                                              '            except Exception:\n'
                                              '                # Database outages cannot be persisted in the '
                                              'unavailable database.\n'
                                              "                logger.error('Operational monitoring tick failed; "
                                              "retry on next poll')\n"
                                              '            if not stop.is_set():\n'
                                              '                try:\n'
                                              '                    await asyncio.wait_for(stop.wait(), '
                                              'timeout=self.poll_seconds)\n'
                                              '                except TimeoutError:\n'
                                              '                    pass\n',
 'tests/unit/test_monitoring_policy.py': 'import unittest\n'
                                         'from datetime import datetime, timedelta, timezone\n'
                                         'from core.monitoring_policy import channel_findings, '
                                         'maintenance_findings\n'
                                         '\n'
                                         '\n'
                                         'class TestMonitoringPolicy(unittest.TestCase):\n'
                                         '    def setUp(self):\n'
                                         '        self.now = datetime(2026, 12, 26, 12, tzinfo=timezone.utc)\n'
                                         '        self.row = dict(last_checked_at=self.now, '
                                         'next_check_at=self.now+timedelta(minutes=5),\n'
                                         '            incident_id=None, intervention_required=False, '
                                         'circuit_reason=None, blocked_until=None,\n'
                                         '            pending_overdue=0, stale_claims=0, unknown_count=0, '
                                         'recent_failures=0)\n'
                                         '\n'
                                         '    def findings(self, **changes):\n'
                                         '        return {f.code: f for f in channel_findings(self.row | changes, '
                                         'now=self.now, health=True, outbox=True)}\n'
                                         '\n'
                                         '    def test_healthy(self):\n'
                                         '        self.assertEqual(self.findings(), {})\n'
                                         '\n'
                                         '    def test_missing_and_overdue(self):\n'
                                         "        self.assertIn('health_missing', "
                                         'self.findings(last_checked_at=None))\n'
                                         '        '
                                         "self.assertEqual(self.findings(last_checked_at=self.now-timedelta(minutes=11))['health_overdue'].severity, "
                                         "'critical')\n"
                                         "        self.assertIn('health_overdue', "
                                         'self.findings(next_check_at=self.now-timedelta(minutes=4)))\n'
                                         '\n'
                                         '    def test_incident_escalation(self):\n'
                                         '        '
                                         "self.assertFalse(self.findings(incident_id=1)['health_incident'].intervention_required)\n"
                                         '        self.assertTrue(self.findings(incident_id=1, '
                                         "intervention_required=True)['health_incident'].intervention_required)\n"
                                         '\n'
                                         '    def test_manual_and_timed_circuit(self):\n'
                                         '        '
                                         "self.assertTrue(self.findings(circuit_reason='http_401')['circuit_open'].intervention_required)\n"
                                         "        self.assertFalse(self.findings(circuit_reason='http_429', "
                                         "blocked_until=self.now+timedelta(minutes=1))['circuit_open'].intervention_required)\n"
                                         "        self.assertNotIn('circuit_open', "
                                         "self.findings(circuit_reason='http_429', blocked_until=self.now))\n"
                                         '\n'
                                         '    def test_queue_metrics(self):\n'
                                         '        f = self.findings(pending_overdue=2, stale_claims=1, '
                                         'unknown_count=3, recent_failures=5)\n'
                                         "        self.assertEqual(f['outbox_pending_overdue'].metric, 2)\n"
                                         "        self.assertTrue(f['outbox_unknown'].intervention_required)\n"
                                         "        self.assertEqual(f['outbox_stale_claim'].severity, 'critical')\n"
                                         "        self.assertIn('outbox_failure_burst', f)\n"
                                         "        self.assertNotIn('outbox_failure_burst', "
                                         'self.findings(recent_failures=4))\n'
                                         '\n'
                                         '    def test_disabled_features_not_evaluated(self):\n'
                                         '        self.assertEqual(channel_findings(self.row | '
                                         'dict(unknown_count=1, last_checked_at=None),\n'
                                         '            now=self.now, health=False, outbox=False), [])\n'
                                         '\n'
                                         '    def test_maintenance_grace(self):\n'
                                         '        '
                                         'self.assertEqual(maintenance_findings(next_run_at=self.now-timedelta(minutes=5), '
                                         'now=self.now), [])\n'
                                         '        '
                                         'self.assertTrue(maintenance_findings(next_run_at=self.now-timedelta(minutes=6), '
                                         'now=self.now)[0].intervention_required)\n'
                                         '        self.assertEqual(maintenance_findings(next_run_at=None, '
                                         "now=self.now)[0].code, 'maintenance_overdue')\n",
 'tests/unit/test_monitoring_lifespan.py': 'import os\n'
                                           'import unittest\n'
                                           'from unittest.mock import AsyncMock, patch\n'
                                           'from fastapi.testclient import TestClient\n'
                                           'import main\n'
                                           '\n'
                                           '\n'
                                           'class TestMonitoringLifespan(unittest.TestCase):\n'
                                           '    def test_monitor_start_and_graceful_shutdown(self):\n'
                                           '        async def wait(stop):\n'
                                           '            await stop.wait()\n'
                                           "        flags = {'RESERVIX_MONITORING_ENABLED':'1', "
                                           "'RESERVIX_OUTBOX_ENABLED':'0',\n"
                                           "            'RESERVIX_HEALTH_SCHEDULER_ENABLED':'0', "
                                           "'RESERVIX_REMINDERS_ENABLED':'0',\n"
                                           "            'RESERVIX_RECONCILIATION_ENABLED':'0', "
                                           "'RESERVIX_MAINTENANCE_ENABLED':'0'}\n"
                                           '        with patch.dict(os.environ, flags), '
                                           "patch('main._check_database'), \\\n"
                                           "                patch.object(main.engine, 'dispose'), "
                                           "patch('main.MonitoringScheduler') as cls:\n"
                                           '            cls.return_value.run_forever = '
                                           'AsyncMock(side_effect=wait)\n'
                                           '            app = main.create_app()\n'
                                           '            with TestClient(app) as client:\n'
                                           '                self.assertTrue(app.state.monitoring_enabled)\n'
                                           '                '
                                           "self.assertEqual(client.get('/health/ready').status_code, 200)\n"
                                           '            self.assertFalse(app.state.monitoring_enabled)\n'
                                           '            self.assertTrue(app.state.monitoring_task.done())\n'
                                           '            cls.return_value.validate_startup.assert_called_once()\n'
                                           '            cls.return_value.run_forever.assert_awaited_once()\n',
 'tests/integration/postgres/test_postgres_operational_monitoring.py': 'import os\n'
                                                                       'import unittest\n'
                                                                       'from datetime import timedelta\n'
                                                                       'from uuid import uuid4\n'
                                                                       '\n'
                                                                       '\n'
                                                                       "@unittest.skipUnless(os.getenv('RUN_POSTGRES_TESTS') "
                                                                       "== '1', 'PostgreSQL tests disabled')\n"
                                                                       'class '
                                                                       'TestOperationalMonitoring(unittest.TestCase):\n'
                                                                       '    def setUp(self):\n'
                                                                       '        from sqlalchemy import text\n'
                                                                       '        from core.database import '
                                                                       'SessionLocal, engine\n'
                                                                       '        from models.whatsapp_channel '
                                                                       'import WhatsAppChannel\n'
                                                                       '        self.assertIn(engine.url.host, '
                                                                       "{'localhost', '127.0.0.1', '::1'})\n"
                                                                       '        self.factory = SessionLocal\n'
                                                                       '        self.ids = [uuid4(), uuid4()]\n'
                                                                       '        with self.factory.begin() as s:\n'
                                                                       '            '
                                                                       "self.assertEqual(s.scalar(text('SELECT "
                                                                       "current_database()')), 'reservix_dev')\n"
                                                                       '            for cid in self.ids:\n'
                                                                       '                '
                                                                       's.add(WhatsAppChannel(id=cid, '
                                                                       "name='Monitoring fixture', "
                                                                       "provider='whapi',\n"
                                                                       '                    '
                                                                       'provider_channel_id=str(uuid4()), '
                                                                       "phone_number='+38763000001',\n"
                                                                       '                    '
                                                                       "credential_ref='test', "
                                                                       "channel_type='shared', status='active'))\n"
                                                                       '        self.addCleanup(self.cleanup)\n'
                                                                       '\n'
                                                                       '    def cleanup(self):\n'
                                                                       '        from sqlalchemy import delete\n'
                                                                       '        from models.whatsapp_channel '
                                                                       'import WhatsAppChannel\n'
                                                                       '        from models.outbound_message '
                                                                       'import OutboundMessage\n'
                                                                       '        with self.factory.begin() as s:\n'
                                                                       '            '
                                                                       's.execute(delete(OutboundMessage).where(OutboundMessage.channel_id.in_(self.ids)))\n'
                                                                       '            '
                                                                       's.execute(delete(WhatsAppChannel).where(WhatsAppChannel.id.in_(self.ids)))\n'
                                                                       '\n'
                                                                       '    def alerts(self, cid):\n'
                                                                       '        from sqlalchemy import select\n'
                                                                       '        from models.operational_alert '
                                                                       'import OperationalAlert\n'
                                                                       '        with self.factory() as s:\n'
                                                                       '            return '
                                                                       'list(s.scalars(select(OperationalAlert).where(OperationalAlert.channel_id==cid)\n'
                                                                       '                '
                                                                       '.order_by(OperationalAlert.opened_at, '
                                                                       'OperationalAlert.id)))\n'
                                                                       '\n'
                                                                       '    def observe(self, *, ids=None, '
                                                                       'health=False, outbox=True):\n'
                                                                       '        from sqlalchemy import func, '
                                                                       'select\n'
                                                                       '        from '
                                                                       'repositories.postgres.monitoring_repository '
                                                                       'import MonitoringRepository\n'
                                                                       '        with self.factory.begin() as s:\n'
                                                                       '            '
                                                                       'MonitoringRepository(s).observe(channel_ids=self.ids '
                                                                       'if ids is None else ids,\n'
                                                                       '                health=health, '
                                                                       'outbox=outbox, maintenance=False,\n'
                                                                       '                '
                                                                       'now=s.scalar(select(func.clock_timestamp())))\n'
                                                                       '\n'
                                                                       '    def '
                                                                       'test_dedup_resolve_reopen_and_channel_isolation(self):\n'
                                                                       '        from '
                                                                       'repositories.postgres.channel_circuit_repository '
                                                                       'import ChannelCircuitRepository\n'
                                                                       '        with self.factory.begin() as s:\n'
                                                                       '            '
                                                                       'ChannelCircuitRepository(s).record_error(self.ids[0], '
                                                                       "'http_401')\n"
                                                                       '        self.observe()\n'
                                                                       '        self.observe()\n'
                                                                       '        alerts = '
                                                                       'self.alerts(self.ids[0])\n'
                                                                       '        self.assertEqual(len(alerts), 1)\n'
                                                                       '        '
                                                                       'self.assertEqual(alerts[0].observation_count, '
                                                                       '2)\n'
                                                                       '        '
                                                                       'self.assertTrue(alerts[0].intervention_required)\n'
                                                                       '        '
                                                                       'self.assertEqual(self.alerts(self.ids[1]), '
                                                                       '[])\n'
                                                                       '        with self.factory.begin() as s:\n'
                                                                       '            '
                                                                       'ChannelCircuitRepository(s).clear(self.ids[0])\n'
                                                                       '        self.observe()\n'
                                                                       '        '
                                                                       'self.assertIsNotNone(self.alerts(self.ids[0])[0].resolved_at)\n'
                                                                       '        with self.factory.begin() as s:\n'
                                                                       '            '
                                                                       'ChannelCircuitRepository(s).record_error(self.ids[0], '
                                                                       "'http_401')\n"
                                                                       '        self.observe()\n'
                                                                       '        alerts = '
                                                                       'self.alerts(self.ids[0])\n'
                                                                       '        self.assertEqual(len(alerts), 2)\n'
                                                                       '        '
                                                                       'self.assertEqual(sum(a.resolved_at is '
                                                                       'None for a in alerts), 1)\n'
                                                                       '\n'
                                                                       '    def '
                                                                       'test_not_evaluated_does_not_resolve(self):\n'
                                                                       '        from '
                                                                       'repositories.postgres.channel_circuit_repository '
                                                                       'import ChannelCircuitRepository\n'
                                                                       '        from models.whatsapp_channel '
                                                                       'import WhatsAppChannel\n'
                                                                       '        with self.factory.begin() as s:\n'
                                                                       '            '
                                                                       'ChannelCircuitRepository(s).record_error(self.ids[0], '
                                                                       "'http_401')\n"
                                                                       '        self.observe()\n'
                                                                       '        with self.factory.begin() as s:\n'
                                                                       '            '
                                                                       'ChannelCircuitRepository(s).clear(self.ids[0])\n'
                                                                       '            s.get(WhatsAppChannel, '
                                                                       "self.ids[0]).status = 'suspended'\n"
                                                                       '        self.observe()\n'
                                                                       '        self.observe(ids=[self.ids[1]])\n'
                                                                       '        self.observe(health=True, '
                                                                       'outbox=False)\n'
                                                                       '        '
                                                                       'self.assertIsNone(self.alerts(self.ids[0])[0].resolved_at)\n'
                                                                       '\n'
                                                                       '    def '
                                                                       'test_pending_and_unknown_unchanged(self):\n'
                                                                       '        from sqlalchemy import func, '
                                                                       'select, update\n'
                                                                       '        from '
                                                                       'repositories.postgres.outbox_repository '
                                                                       'import OutboxRepository\n'
                                                                       '        from models.outbound_message '
                                                                       'import OutboundMessage\n'
                                                                       '        with self.factory.begin() as s:\n'
                                                                       '            repo = OutboxRepository(s)\n'
                                                                       '            ids = '
                                                                       '[repo.enqueue(channel_id=self.ids[0], '
                                                                       "inbound_message_id=f'monitor-{i}',\n"
                                                                       "                recipient_type='phone', "
                                                                       "recipient_value='+38763123456', "
                                                                       "text='Test').id for i in range(2)]\n"
                                                                       '            now = '
                                                                       's.scalar(select(func.clock_timestamp()))\n'
                                                                       '            '
                                                                       's.execute(update(OutboundMessage).where(OutboundMessage.id==ids[0]).values(created_at=now-timedelta(minutes=3)))\n'
                                                                       '            '
                                                                       "s.execute(update(OutboundMessage).where(OutboundMessage.id==ids[1]).values(status='unknown'))\n"
                                                                       '        self.observe()\n'
                                                                       '        self.assertEqual({a.code for a in '
                                                                       'self.alerts(self.ids[0])}, '
                                                                       "{'outbox_pending_overdue','outbox_unknown'})\n"
                                                                       '        with self.factory() as s:\n'
                                                                       '            '
                                                                       'self.assertEqual([s.get(OutboundMessage, '
                                                                       'i).status for i in ids], '
                                                                       "['pending','unknown'])\n"
                                                                       '        '
                                                                       'self.assertEqual(self.alerts(self.ids[1]), '
                                                                       '[])\n'
                                                                       '\n'
                                                                       '    def '
                                                                       'test_health_missing_then_observed(self):\n'
                                                                       '        from sqlalchemy import func, '
                                                                       'select\n'
                                                                       '        from '
                                                                       'integrations.whatsapp.v2.whapi_channel_health '
                                                                       'import HealthObservation, ChannelHealth\n'
                                                                       '        from '
                                                                       'repositories.postgres.channel_health_repository '
                                                                       'import ChannelHealthRepository\n'
                                                                       '        self.observe(health=True, '
                                                                       'outbox=False)\n'
                                                                       '        '
                                                                       'self.assertEqual(self.alerts(self.ids[0])[0].code, '
                                                                       "'health_missing')\n"
                                                                       '        with self.factory.begin() as s:\n'
                                                                       '            '
                                                                       'ChannelHealthRepository(s).record(self.ids[0], '
                                                                       'HealthObservation(ChannelHealth.AUTH, '
                                                                       '200),\n'
                                                                       '                '
                                                                       'checked_at=s.scalar(select(func.clock_timestamp())))\n'
                                                                       '        self.observe(health=True, '
                                                                       'outbox=False)\n'
                                                                       '        '
                                                                       'self.assertIsNotNone(self.alerts(self.ids[0])[0].resolved_at)\n'
                                                                       '        '
                                                                       'self.assertIsNone(self.alerts(self.ids[1])[0].resolved_at)\n'
                                                                       '\n'
                                                                       '    def '
                                                                       'test_global_lock_prevents_overlapping_cycle(self):\n'
                                                                       '        from sqlalchemy import func, '
                                                                       'select\n'
                                                                       '        from '
                                                                       'services.postgres.monitoring_scheduler '
                                                                       'import MonitoringScheduler, LOCK_KEY\n'
                                                                       '        scheduler = '
                                                                       'MonitoringScheduler(session_factory=self.factory, '
                                                                       'channel_ids=self.ids, outbox=True)\n'
                                                                       '        with self.factory.begin() as s:\n'
                                                                       '            '
                                                                       'self.assertTrue(s.scalar(select(func.pg_try_advisory_xact_lock(func.hashtextextended(LOCK_KEY, '
                                                                       '0)))))\n'
                                                                       '            '
                                                                       'self.assertFalse(scheduler.run_once())\n'
                                                                       '        '
                                                                       'self.assertEqual(self.alerts(self.ids[0]), '
                                                                       '[])\n'}

PATCHES = {'models/__init__.py': [('__all__.append("DatabaseMaintenanceState")',
                         '__all__.append("DatabaseMaintenanceState")\n'
                         '\n'
                         'from models.operational_alert import OperationalAlert, OperationalMonitorState\n'
                         '__all__.extend(["OperationalAlert", "OperationalMonitorState"])')],
 'main.py': [('from services.postgres.maintenance_scheduler import MaintenanceScheduler',
              'from services.postgres.maintenance_scheduler import MaintenanceScheduler\n'
              'from services.postgres.monitoring_scheduler import MonitoringScheduler'),
             ('        app.state.maintenance_enabled = False\n        stop = asyncio.Event()',
              '        app.state.maintenance_enabled = False\n'
              '        app.state.monitoring_task = None\n'
              '        app.state.monitoring_enabled = False\n'
              '        stop = asyncio.Event()'),
             ('            if multi_ids:\n                concurrency = parse_concurrency',
              '            if _flag("RESERVIX_MONITORING_ENABLED"):\n'
              '                monitor_ids = multi_ids or ((UUID(os.environ["RESERVIX_OUTBOX_CHANNEL_ID"]),) if '
              'enabled or health_enabled else ())\n'
              '                monitor = MonitoringScheduler(session_factory=SessionLocal, '
              'channel_ids=monitor_ids,\n'
              '                    health=health_enabled, outbox=enabled, maintenance=maintenance_enabled)\n'
              '                await run_in_threadpool(monitor.validate_startup)\n'
              '                app.state.monitoring_task = asyncio.create_task(monitor.run_forever(stop), '
              'name="reservix-monitoring")\n'
              '                app.state.monitoring_enabled = True\n'
              '            if multi_ids:\n'
              '                concurrency = parse_concurrency'),
             ('            app.state.maintenance_enabled = False\n            app.state.outbox_enabled = False',
              '            if app.state.monitoring_task is not None:\n'
              '                outcomes = await asyncio.gather(app.state.monitoring_task, '
              'return_exceptions=True)\n'
              '                if any(isinstance(outcome, BaseException) for outcome in outcomes):\n'
              '                    logger.error("Operational monitoring task terminated unexpectedly")\n'
              '            app.state.monitoring_enabled = False\n'
              '            app.state.maintenance_enabled = False\n'
              '            app.state.outbox_enabled = False'),
             ('        return {"status": "ok", "outbox_enabled": app.state.outbox_enabled,',
              '        monitoring_task = app.state.monitoring_task\n'
              '        if app.state.monitoring_enabled and (monitoring_task is None or monitoring_task.done()):\n'
              '            raise HTTPException(status_code=503, detail="Operational monitoring unavailable")\n'
              '        return {"status": "ok", "outbox_enabled": app.state.outbox_enabled,')],
 'tests/unit/test_main_v2.py': [('"RESERVIX_MAINTENANCE_ENABLED": "0"})',
                                 '"RESERVIX_MAINTENANCE_ENABLED": "0",\n'
                                 '                                      "RESERVIX_MONITORING_ENABLED": "0"})')]}

def prepare(root):
    if not (root / "alembic/versions/rsvx_maintenance_01.py").is_file():
        raise SystemExit("Maintenance migration not found. Run from current Reservix v2 backend.")
    pending = {}
    for name, content in FILES.items():
        path = root / name
        if path.exists() and path.read_text(encoding="utf-8") != content:
            raise SystemExit(f"Existing file differs; refusing to overwrite: {name}")
        pending[name] = content
    for name, edits in PATCHES.items():
        path = root / name
        if not path.is_file():
            raise SystemExit(f"Required file missing: {name}")
        content = path.read_text(encoding="utf-8")
        for old, new in edits:
            if content.count(new) == 1:
                continue
            if content.count(old) != 1:
                raise SystemExit(f"Unexpected source in {name}; no changes applied. Anchor: {old[:100]!r}")
            content = content.replace(old, new, 1)
        pending[name] = content
    for name, content in pending.items():
        compile(content, name, "exec")
    return pending


def main():
    root = Path.cwd()
    result = subprocess.run(["git", "branch", "--show-current"], capture_output=True, text=True, check=True)
    if result.stdout.strip() != "reservix-v2":
        raise SystemExit("Switch to reservix-v2 before installing.")
    pending = prepare(root)
    changed = 0
    for name, content in pending.items():
        path = root / name
        if path.exists() and path.read_text(encoding="utf-8") == content:
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        changed += 1
        print("Updated:", name)
    print(f"Monitoring installed. {changed} file(s) changed. No database changes executed.")
    print("Next: python -m alembic upgrade head")


if __name__ == "__main__":
    main()
