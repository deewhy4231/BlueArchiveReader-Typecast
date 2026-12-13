import unittest
from pathlib import Path

from ocr_setup import CAPABILITY, build_install_script, probe_ocr


class SetupTests(unittest.TestCase):
    def test_fixed_official_capability(self):
        script = build_install_script(Path("C:/Test/result.json"))
        self.assertIn("Add-WindowsCapability -Online -Name '" + CAPABILITY + "'", script)
        self.assertNotIn("Invoke-WebRequest", script)
        self.assertNotIn("Restart-Computer", script)
        self.assertNotIn("ExecutionPolicy", script)

    def test_report_path_quotes_escaped(self):
        script = build_install_script(Path("C:/O'Brien/result.json"))
        self.assertIn("O''Brien", script)

    def test_probe_on_current_windows(self):
        result = probe_ocr()
        self.assertEqual(result["state"], "ready", result)


if __name__ == "__main__":
    unittest.main()
