import unittest
from datetime import date, datetime, time, timezone
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4
from zoneinfo import ZoneInfo


class TestSqlQueryReview(unittest.TestCase):
    def test_overrides_loaded_once_for_full_range(self):
        from services.postgres.booking.availability_service import AvailabilityService
        schedule = Mock()
        schedule.get_working_hours.return_value = [SimpleNamespace(day_of_week=0, start_time=time(9), end_time=time(17))]
        schedule.list_overrides.return_value = [SimpleNamespace(date=date(2027, 1, 18), is_day_off=True, start_time=None, end_time=None),
            SimpleNamespace(date=date(2027, 1, 19), is_day_off=False, start_time=time(10), end_time=time(12))]
        service = AvailabilityService(Mock(), Mock(), schedule, Mock())
        tenant, salon, employee = uuid4(), uuid4(), uuid4()
        start, end = date(2027, 1, 18), date(2027, 1, 24)
        result = service._get_working_intervals(tenant_id=tenant, salon_id=salon,
            employee_id=employee, start_date=start, end_date=end, salon_timezone=ZoneInfo('UTC'))
        self.assertEqual(result, [(datetime(2027, 1, 19, 10, tzinfo=timezone.utc), datetime(2027, 1, 19, 12, tzinfo=timezone.utc))])
        schedule.list_overrides.assert_called_once_with(tenant, salon, employee, start, end)
        schedule.get_override.assert_not_called()

    def test_audit_does_not_print_raw_predicates(self):
        from scripts.sql_query_audit import summarize_plan
        result = summarize_plan({'Plan': {'Node Type':'Index Scan', 'Index Name':'ix_example', 'Filter':'private_value',
            'Plans':[{'Node Type':'Seq Scan', 'Actual Rows':2}]}, 'Execution Time':1.2})
        self.assertEqual(result['nodes'][0]['Index Name'], 'ix_example')
        self.assertEqual(result['nodes'][1]['Actual Rows'], 2)
        self.assertNotIn('private_value', repr(result))
