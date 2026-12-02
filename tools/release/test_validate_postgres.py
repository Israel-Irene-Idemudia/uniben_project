"""Offline guard tests; no PostgreSQL server or credentials are used."""
import unittest
from tools.release.validate_postgres import configuration


class PostgresTargetGuardTests(unittest.TestCase):
    def fixture(self):
        return {"SKHOLAR_POSTGRES_ACK": "isolated-disposable-synthetic",
            "SKHOLAR_TEST_POSTGRES_DSN": "postgresql://skholar_r2_test_runner:synthetic-password@db.example/skholar_r2_test_control?sslmode=require",
            "SKHOLAR_TEST_POSTGRES_HOST": "db.example", "SKHOLAR_TEST_POSTGRES_DB": "skholar_r2_test_control"}

    def test_only_explicit_target_and_fresh_random_test_database(self):
        env = self.fixture()
        first, second = configuration(env), configuration(env)
        self.assertEqual(first["NAME"], "skholar_r2_test_control")
        self.assertNotEqual(first["TEST"]["NAME"], second["TEST"]["NAME"])

    def test_no_database_url_fallback_or_unacknowledged_host(self):
        for key in ("SKHOLAR_POSTGRES_ACK", "SKHOLAR_TEST_POSTGRES_DSN", "SKHOLAR_TEST_POSTGRES_HOST", "SKHOLAR_TEST_POSTGRES_DB"):
            env = self.fixture()
            del env[key]
            env["DATABASE_URL"] = self.fixture()["SKHOLAR_TEST_POSTGRES_DSN"]
            with self.subTest(key=key), self.assertRaises(ValueError):
                configuration(env)

    def test_rejects_production_names_admin_roles_and_ssl_bypass(self):
        for dsn in ("postgresql://postgres:synthetic@db.example/skholar_r2_test_control",
                    "postgresql://skholar_r2_test_runner:synthetic@db.example/production",
                    "postgresql://skholar_r2_test_runner:synthetic@db.example/skholar_r2_test_control?sslmode=disable",
                    "postgresql://skholar_r2_test_runner:synthetic@db.example/skholar_r2_test_control?options=unsafe"):
            env = self.fixture()
            env["SKHOLAR_TEST_POSTGRES_DSN"] = dsn
            with self.subTest(dsn=dsn), self.assertRaises(ValueError):
                configuration(env)
