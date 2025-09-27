import os
import shutil
import tempfile
import importlib
import unittest


class TestSettingsConfig(unittest.TestCase):
    def setUp(self):
        self._env_backup = os.environ.copy()
        # Ensure config dir exists
        os.makedirs("config", exist_ok=True)

    def tearDown(self):
        # Restore environment
        os.environ.clear()
        os.environ.update(self._env_backup)
        # Clean up any test-specific config file
        tf = os.path.join("config", "testprofile.env")
        if os.path.exists(tf):
            os.remove(tf)

    def test_default_sqlite_url(self):
        # Import fresh Settings class
        mod = importlib.import_module("logistica.core.settings")
        importlib.reload(mod)
        s = mod.get_settings()
        self.assertEqual(s.resolved_database_url(), "sqlite:///data/logistica.db")

    def test_env_override_database_url(self):
        os.environ["DATABASE_URL"] = "postgresql+psycopg://u:p@h:5432/db"
        mod = importlib.import_module("logistica.core.settings")
        importlib.reload(mod)
        s = mod.get_settings()
        self.assertEqual(s.resolved_database_url(), os.environ["DATABASE_URL"])

    def test_profile_file_loading_and_env_override(self):
        # Write a profile file and ensure it's picked up via APP_ENV
        with open(os.path.join("config", "testprofile.env"), "w") as f:
            f.write("LOG_LEVEL=DEBUG\nUSE_OPENAI=true\nOPENAI_API_KEY=abc\n")

        os.environ["APP_ENV"] = "testprofile"
        mod = importlib.import_module("logistica.core.settings")
        importlib.reload(mod)
        s = mod.get_settings()
        self.assertEqual(s.log_level, "DEBUG")

        # Now override via env var
        os.environ["LOG_LEVEL"] = "WARNING"
        s2 = mod.get_settings()
        self.assertEqual(s2.log_level, "WARNING")

if __name__ == "__main__":
    unittest.main()
