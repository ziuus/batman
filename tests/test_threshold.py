"""Mocked charge-control semantics; no real sysfs, daemon, or sudo calls."""
from pathlib import Path
import os
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


class ThresholdInterfaceTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.mock = Path(self.temp.name)
        self.capacity = self.mock / "capacity"
        self.status = self.mock / "status"
        self.kernel = self.mock / "charge_control_end_threshold"
        self.binary = self.mock / "conservation_mode"
        self.capacity.write_text("61\n")
        self.status.write_text("Discharging\n")
        self.kernel.write_text("70\n")
        self.binary.write_text("0\n")

        # Fail closed if a regression tries to invoke sudo or background a
        # daemon. All CLI control paths in these tests use writable temp files.
        fake_bin = self.mock / "bin"
        fake_bin.mkdir()
        self.unexpected = self.mock / "unexpected"
        for name in ("sudo", "nohup", "killall"):
            tool = fake_bin / name
            tool.write_text('#!/bin/sh\nprintf "%s\\n" "$0" >> "$BATMAN_TEST_UNEXPECTED"\nexit 99\n')
            tool.chmod(0o755)
        self.env = dict(
            PATH=str(fake_bin) + os.pathsep + os.environ["PATH"],
            HOME=str(self.mock),
            BATTERY_CAPACITY=str(self.capacity),
            BATTERY_STATUS=str(self.status),
            LIMIT80_PIDFILE=str(self.mock / "pid"),
            LIMIT80_STATE=str(self.mock / "state"),
            LIMIT80_LOG=str(self.mock / "log"),
            BATMAN_TEST_UNEXPECTED=str(self.unexpected),
        )

    def run_cli(self, node, *args):
        result = subprocess.run(
            [shutil.which("bash"), str(ROOT / "batman"), *args],
            env=dict(self.env, CONSERVATION_MODE=str(node)),
            text=True,
            capture_output=True,
            timeout=5,
        )
        self.assertFalse(self.unexpected.exists(), "Unexpected privileged/background call")
        return result

    def test_explicit_standard_path_reports_kernel_interface(self):
        result = self.run_cli(self.kernel, "status")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("[Standard Kernel ACPI]", result.stdout)
        self.assertIn("Charge Limit: 70%", result.stdout)

    def test_explicit_standard_path_set_uses_percentage(self):
        result = self.run_cli(self.kernel, "set", "60")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.kernel.read_text().strip(), "60")

    def test_explicit_standard_path_enable_uses_percentage(self):
        result = self.run_cli(self.kernel, "enable", "80")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.kernel.read_text().strip(), "80")

    def test_explicit_standard_path_disable_uses_full_threshold(self):
        result = self.run_cli(self.kernel, "disable")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.kernel.read_text().strip(), "100")

    def test_binary_custom_interface_remains_binary(self):
        result = self.run_cli(self.binary, "enable")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.binary.read_text().strip(), "1")
        result = self.run_cli(self.binary, "disable")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.binary.read_text().strip(), "0")

    def test_unsupported_custom_percentage_is_non_mutating(self):
        result = self.run_cli(self.binary, "set", "60")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("no changes made", result.stdout)
        self.assertEqual(self.binary.read_text().strip(), "0")

    def test_invalid_requested_percentages_prevent_writes(self):
        for value in ("0", "-1", "101", "12x", "999999999999999999999"):
            with self.subTest(value=value):
                self.kernel.write_text("70\n")
                result = self.run_cli(self.kernel, "enable", value)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("Invalid percentage", result.stdout)
                self.assertEqual(self.kernel.read_text().strip(), "70")

    def test_kernel_zero_is_threshold_not_binary_disabled(self):
        self.kernel.write_text("0\n")
        result = self.run_cli(self.kernel, "status")
        self.assertEqual(result.returncode, 0)
        self.assertIn("Charge Limit: 0%", result.stdout)

    def test_invalid_kernel_readback_reports_unknown(self):
        self.kernel.write_text("101\n")
        result = self.run_cli(self.kernel, "status")
        self.assertEqual(result.returncode, 0)
        self.assertIn("Conservation Mode: Unknown (101)", result.stdout)
        self.assertIn("80% limiter: UNKNOWN", result.stdout)
        self.assertNotIn("Charge Limit: 101%", result.stdout)


if __name__ == "__main__":
    unittest.main()
