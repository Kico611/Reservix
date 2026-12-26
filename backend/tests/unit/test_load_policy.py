import unittest
from sqlalchemy.engine import make_url
from scripts.load_policy import PROFILES, percentile, summarize
from scripts.load_test import validate_source


class TestLoadPolicy(unittest.TestCase):
    def test_nearest_rank(self):
        values=list(range(1,101))
        self.assertEqual(percentile(values,.95),95)
        self.assertEqual(percentile(values,.99),99)
        self.assertEqual(percentile([7],.5),7)
        self.assertIsNone(percentile([], .95))

    def test_invalid_percentile(self):
        for p in (0,-1,1.1):
            with self.assertRaises(ValueError): percentile([1],p)

    def test_summary_includes_failures(self):
        result=summarize([('http_200',10),('http_429',20)],.5)
        self.assertEqual(result['operations_per_second'],4)
        self.assertEqual(result['latency_ms']['p95'],20)
        self.assertEqual(result['outcomes'],{'http_200':1,'http_429':1})

    def test_profiles_bounded(self):
        for p in PROFILES.values():
            self.assertLessEqual(p.channels,12)
            self.assertLessEqual(p.concurrency,32)
            self.assertLessEqual(p.drain_seconds,180)
            self.assertGreater(p.booking_contenders,1)

    def test_local_guard(self):
        validate_source(make_url('postgresql://test@localhost/reservix_dev'),{})
        for url in ('postgresql://test@remote/reservix_dev','postgresql://test@localhost/reservix_prod',
                    'postgresql://test@localhost/reservix_dev?host=remote','sqlite:///reservix_dev'):
            with self.subTest(url=url), self.assertRaises(RuntimeError):
                validate_source(make_url(url),{})
        with self.assertRaises(RuntimeError):
            validate_source(make_url('postgresql://test@localhost/reservix_dev'),{'PGHOSTADDR':'10.0.0.1'})
