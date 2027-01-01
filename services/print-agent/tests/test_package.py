import unittest

import photomaster_print


class PackageTests(unittest.TestCase):
    def test_package_imports_and_exposes_its_version(self):
        self.assertEqual(photomaster_print.__version__, "0.1.0")


if __name__ == "__main__":
    unittest.main()
