import unittest
from datetime import date
from decimal import Decimal
from services.postgres.admin.analytics_policy import report_range,summarize

class TestAnalyticsPolicy(unittest.TestCase):
    def test_ranges(self):
        today=date(2027,1,2)
        self.assertEqual(report_range(today,'week'),(date(2026,12,28),today))
        self.assertEqual(report_range(today,'last_month'),(date(2026,12,1),date(2026,12,31)))
        self.assertEqual(report_range(today,'month'),(date(2027,1,1),today))
    def test_invalid_ranges(self):
        today=date(2027,1,2)
        for args in [('custom',None,today),('custom',today,date(2026,12,31)),('custom',date(2025,1,1),today),('unknown',None,None)]:
            with self.assertRaises(ValueError):report_range(today,*args)
    def test_completed_values_separate_currencies_and_unpriced(self):
        d=date(2027,1,1)
        def row(status,cur,n,p,amount):return(d,'e','Employee','s','Service',status,'admin',cur,n,p,Decimal(amount) if amount else None,1800*n)
        result=summarize([row('completed','BAM',2,1,'20'),row('completed','EUR',1,1,'10'),row('confirmed','BAM',1,1,'99'),row('cancelled','BAM',1,1,'99'),row('no_show','BAM',1,1,'99')],d,d)
        self.assertEqual(result['total'],6);self.assertEqual(result['completed_values'],[{'currency':'BAM','amount':'20.00'},{'currency':'EUR','amount':'10.00'}]);self.assertEqual(result['unpriced_completed'],1)
        self.assertEqual(result['booked_minutes'],120);self.assertEqual(result['completed_minutes'],90)
        self.assertEqual(result['employees'][0]['completed'],3);self.assertEqual(result['services'][0]['no_show'],1)
    def test_empty_and_month_bins(self):
        r=summarize([],date(2026,12,1),date(2027,2,1))
        self.assertEqual([x['date'] for x in r['series']],['2026-12','2027-01','2027-02'])
        self.assertEqual(r['total'],0);self.assertEqual(r['completed_values'],[])
