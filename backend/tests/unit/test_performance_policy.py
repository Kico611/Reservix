import unittest
from sqlalchemy.engine import make_url
from scripts.performance_policy import PROFILES, MATRIX, profile_report, validate_perf_url
from scripts.performance_matrix import unique_channels, rss_mb
from types import SimpleNamespace

class TestPerformancePolicy(unittest.TestCase):
    def test_channel_topology(self):
        self.assertEqual([PROFILES[k].channels for k in MATRIX],[1,2,4,9,17,17])
    def test_bounded_profiles(self):
        for p in PROFILES.values():
            with self.subTest(p=p):
                r=profile_report(p)
                self.assertLessEqual(p.salons,100)
                self.assertLessEqual(p.users_per_channel+(p.users_per_channel+9)//10,300)
                self.assertLessEqual(r['queued_messages'],600)
                self.assertLessEqual(p.outbox_per_channel,60)
                self.assertLessEqual(p.concurrency,32)
                self.assertGreater(p.booking_contenders,1)
    def test_correct_counts(self):
        r=profile_report(PROFILES['stress100'])
        self.assertEqual(r['webhook_requests'],4488)
        self.assertEqual(r['booking_attempts'],1200)
        self.assertEqual(r['queued_messages'],510)
    def test_guard(self):
        good=make_url('postgresql+psycopg://reservix_perf:secret@127.0.0.1:55433/reservix_dev')
        env={'RESERVIX_ENV':'development'}
        validate_perf_url(good,env)
        for bad in (good.set(database='reservix_prod'),good.set(host='localhost'),good.set(port=5433),good.set(username='postgres'),good.set(query={'host':'remote'})):
            with self.subTest(bad=bad),self.assertRaises(RuntimeError): validate_perf_url(bad,env)
        for e in ({},{'RESERVIX_ENV':'production'},{**env,'PGHOSTADDR':'1.1.1.1'},{**env,'PGSERVICE':'override'}):
            with self.assertRaises(RuntimeError): validate_perf_url(good,e)
    def test_dedup_channel_rows(self):
        a=SimpleNamespace(id='a'); b=SimpleNamespace(id='b')
        rows=[(1,2,3,4,a),(5,6,7,8,a),(9,10,11,12,b)]
        self.assertEqual([r[4].id for r in unique_channels(rows)],['a','b'])
    def test_rss_optional(self):
        n=rss_mb(); self.assertTrue(n is None or n>0)

    def test_restart_rejects_other_project(self):
        import json
        from unittest.mock import patch
        from scripts.performance_matrix import restart_test_db
        info={'Config':{'Labels':{'com.docker.compose.project':'reservix-v2-prod','com.docker.compose.service':'postgres'}},
              'HostConfig':{'PortBindings':{'5432/tcp':[{'HostIp':'127.0.0.1','HostPort':'55433'}]}}}
        with patch.dict('os.environ',{},clear=True), patch('subprocess.check_output',side_effect=['desktop-linux',json.dumps('npipe://./pipe/dockerDesktopLinuxEngine'),json.dumps([info])]) as docker:
            with self.assertRaises(RuntimeError): restart_test_db('a'*64)
            self.assertEqual(docker.call_count,3)
            self.assertFalse(any('restart' in call.args[0] for call in docker.call_args_list))

    def test_restart_rejects_remote_context(self):
        import json
        from unittest.mock import patch
        from scripts.performance_matrix import restart_test_db
        with patch.dict('os.environ',{},clear=True),patch('subprocess.check_output',side_effect=['remote',json.dumps('ssh://remote')]) as docker:
            with self.assertRaises(RuntimeError): restart_test_db('a'*64)
            self.assertEqual(docker.call_count,2)

    def test_fake_gateway_success_and_ambiguous_outcome(self):
        import asyncio
        import sys
        from unittest.mock import patch
        from scripts.performance_matrix import FakeGateway
        class Ambiguous(Exception): pass
        contract=SimpleNamespace(SendResult=lambda *a:a)
        exceptions=SimpleNamespace(MessageDeliveryUnknownError=Ambiguous)
        async def check():
            gateway=FakeGateway(delay=0); channel=SimpleNamespace(id='a')
            result=await gateway.send_menu(channel=channel,recipient='synthetic',text='test',options=[])
            self.assertEqual(result[0],'a'); self.assertEqual(result[2],'sent')
            gateway.fail.add('a')
            with self.assertRaises(Ambiguous): await gateway.send_text(channel=channel,recipient='synthetic',text='test')
            self.assertEqual(gateway.calls['a'],2)
        with patch.dict(sys.modules,{'integrations.whatsapp.v2.contracts':contract,'integrations.whatsapp.v2.exceptions':exceptions}): asyncio.run(check())
