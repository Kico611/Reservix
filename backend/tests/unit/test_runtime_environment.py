import unittest
from unittest.mock import Mock, patch
from sqlalchemy.engine import make_url
from core.runtime_environment import (
    validate_database_url, validate_production_settings, require_runtime_url,
    require_runtime_database, require_production_database, is_production,
)

URL = 'postgresql+psycopg://reservix_app:abcdefghijklmnopqrstuvwx@postgres:5432/reservix_prod'
DEV = make_url('postgresql+psycopg://reservix:dev@localhost:5433/reservix_dev')
BASE = dict(RESERVIX_ENV='production', RESERVIX_EXPECTED_DATABASE='reservix_prod',
            RESERVIX_AUTH_COOKIE_SECURE='1', RESERVIX_AUTH_ORIGINS='https://app.example.com',
            CORS_ORIGINS='https://app.example.com')
ARMED = dict(BASE, RESERVIX_PRODUCTION_RUNTIME_ENABLED='1', RESERVIX_OUTBOX_ENABLED='1',
             RESERVIX_DYNAMIC_CHANNELS_ENABLED='1', RESERVIX_HEALTH_SCHEDULER_ENABLED='1',
             RESERVIX_MONITORING_ENABLED='1', RESERVIX_OUTBOX_CHANNEL_IDS='00000000-0000-0000-0000-000000000001')


class TestRuntimeEnvironment(unittest.TestCase):
    def test_development_unchanged_and_production_reserved(self):
        validate_database_url(DEV, {})
        with self.assertRaises(RuntimeError):
            validate_database_url(URL, {})
        with self.assertRaises(RuntimeError):
            is_production({'RESERVIX_ENV':'typo'})

    def test_locked_production_without_workers(self):
        validate_production_settings(URL, BASE)
        with self.assertRaises(RuntimeError):
            validate_production_settings(URL, dict(BASE, RESERVIX_MAINTENANCE_ENABLED='1'))

    def test_production_rejects_wrong_db_host_role_and_override(self):
        for url in (URL.replace('reservix_prod','reservix_dev'), URL.replace('@postgres:', '@localhost:'),
                    URL.replace('reservix_app:', 'postgres:'), URL+'?host=localhost',
                    URL.replace('abcdefghijklmnopqrstuvwx','short')):
            with self.subTest(case=url.split('@')[-1]):
                with self.assertRaises(RuntimeError):
                    validate_database_url(url, BASE)

    def test_production_rejects_insecure_origins(self):
        for change in ({'RESERVIX_AUTH_COOKIE_SECURE':'0'}, {'CORS_ORIGINS':'*'},
                       {'CORS_ORIGINS':'http://app.example.com','RESERVIX_AUTH_ORIGINS':'http://app.example.com'},
                       {'CORS_ORIGINS':'https://localhost','RESERVIX_AUTH_ORIGINS':'https://localhost'}):
            with self.subTest(change=change):
                with self.assertRaises(RuntimeError):
                    validate_production_settings(URL, dict(BASE, **change))

    def test_production_requires_dynamic_allowlisted_and_monitored_sending(self):
        validate_production_settings(URL, ARMED)
        for change in ({'RESERVIX_DYNAMIC_CHANNELS_ENABLED':'0'}, {'RESERVIX_MONITORING_ENABLED':'0'},
                       {'RESERVIX_HEALTH_SCHEDULER_ENABLED':'0'}, {'RESERVIX_OUTBOX_CHANNEL_IDS':''},
                       {'RESERVIX_OUTBOX_CHANNEL_IDS':ARMED['RESERVIX_OUTBOX_CHANNEL_IDS']*2},
                       {'RESERVIX_OUTBOX_CHANNEL_ID':'fake'}, {'RUN_POSTGRES_TESTS':'1'},
                       {'RESERVIX_PRODUCTION_RUNTIME_ENABLED':'0'}):
            with self.subTest(change=change):
                with self.assertRaises(RuntimeError):
                    validate_production_settings(URL, dict(ARMED, **change))

    def test_runtime_dev_and_prod_identity(self):
        with patch.dict('os.environ', {}, clear=True):
            require_runtime_url(DEV)
            with self.assertRaises(RuntimeError):
                require_runtime_url(make_url(URL))
            conn = Mock(); conn.scalar.return_value = 'reservix_dev'
            require_runtime_database(conn, DEV)
        with patch.dict('os.environ', BASE, clear=True):
            with self.assertRaises(RuntimeError):
                require_runtime_url(make_url(URL))
        with patch.dict('os.environ', ARMED, clear=True):
            conn = Mock(); conn.scalar.side_effect = ['reservix_prod','reservix_app',False]
            require_runtime_database(conn, make_url(URL))

    def test_database_identity_rejects_wrong_and_privileged_roles(self):
        for values in (['reservix_dev'], ['reservix_prod','postgres'], ['reservix_prod','reservix_app',True],
                       ['reservix_prod','reservix_app',None]):
            conn = Mock(); conn.scalar.side_effect = values
            with self.assertRaises(RuntimeError):
                require_production_database(conn)

if __name__ == '__main__':
    unittest.main()
