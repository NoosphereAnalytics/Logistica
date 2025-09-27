import unittest


class TestSettingsImportPath(unittest.TestCase):
    def test_package_exports_instance(self):
        from logistica.core import settings  # should be the instance, not the module
        
        # Access a known attribute
        self.assertTrue(hasattr(settings, "resolved_database_url"))
        self.assertTrue(isinstance(settings.log_level, str))


if __name__ == "__main__":
    unittest.main()
