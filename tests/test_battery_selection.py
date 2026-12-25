"""Multi-battery discovery and driver readback using only mocked sysfs."""
from pathlib import Path
import os
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


class BatterySelectionTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.mock = Path(self.temp.name)
        self.sysfs = self.mock / "sys"
        self.a = self.sysfs / "class/power_supply/BAT0"
        self.b = self.sysfs / "class/power_supply/BAT1"
        for battery, capacity, status in ((self.a, "17", "Discharging"), (self.b, "83", "Charging")):
            battery.mkdir(parents=True)
            for name, value in (("type", "Battery"), ("capacity", capacity), ("status", status)):
                (battery / name).write_text(value + "\n")
        self.threshold = self.b / "charge_control_end_threshold"
        self.threshold.write_text("80\n")

        tools = self.mock / "tools"
        tools.mkdir()
        self.unexpected = self.mock / "unexpected"
        for name in ("sudo", "nohup", "killall"):
            stub = tools / name
            stub.write_text('#!/bin/sh\nprintf "%s\\n" "$0" >> "$BATMAN_TEST_UNEXPECTED"\nexit 99\n')
            stub.chmod(0o755)
        # Simulate a kernel driver reading back a rounded value (or a read
        # failure) after a write to the writable threshold fixture.
        cat = tools / "cat"
        real_cat = shutil.which("cat")
        cat.write_text(
            '#!/bin/sh\n'
            'if [ "$1" = "${BATMAN_TEST_ROUND_PATH:-}" ]; then\n'
            '    if [ "${BATMAN_TEST_ROUND_VALUE:-}" = fail ]; then exit 1; fi\n'
            '    printf "%s\\n" "$BATMAN_TEST_ROUND_VALUE"\n'
            '    exit 0\n'
            'fi\n'
            f'exec "{real_cat}" "$@"\n'
        )
        cat.chmod(0o755)
        self.env = dict(
            PATH=str(tools) + os.pathsep + os.environ["PATH"],
            HOME=str(self.mock),
            BATMAN_SYSFS_ROOT=str(self.sysfs),
            LIMIT80_PIDFILE=str(self.mock / "pid"),
            LIMIT80_STATE=str(self.mock / "state"),
            LIMIT80_LOG=str(self.mock / "log"),
            BATMAN_TEST_UNEXPECTED=str(self.unexpected),
        )

    def run_cli(self, *args, **overrides):
        result = subprocess.run(
            [shutil.which("bash"), str(ROOT / "batman"), *args],
            env=dict(self.env, **{key: str(value) for key, value in overrides.items()}),
            text=True, capture_output=True, timeout=5,
        )
        self.assertFalse(self.unexpected.exists(), "Unexpected privileged/background call")
        return result

    def test_auto_chooses_battery_with_matching_control(self):
        result = self.run_cli("status")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Battery Capacity: 83%", result.stdout)
        self.assertIn("Battery Status: Charging", result.stdout)
        self.assertIn(str(self.threshold), result.stdout)

    def test_explicit_battery_without_threshold_does_not_borrow_other(self):
        result = self.run_cli("status", BATTERY_CAPACITY=self.a / "capacity", BATTERY_STATUS=self.a / "status")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Battery Capacity: 17%", result.stdout)
        self.assertIn("Conservation mode: interface not found", result.stdout)
        self.assertNotIn(str(self.threshold), result.stdout)

    def test_explicit_battery_without_threshold_cannot_write_other(self):
        result = self.run_cli("set", "60", BATTERY_CAPACITY=self.a / "capacity", BATTERY_STATUS=self.a / "status")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.threshold.read_text().strip(), "80")

    def test_single_status_override_keeps_capacity_on_same_battery(self):
        result = self.run_cli("status", BATTERY_STATUS=self.b / "status")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Battery Capacity: 83%", result.stdout)
        self.assertIn(str(self.threshold), result.stdout)

    def test_explicit_threshold_alone_selects_its_battery(self):
        result = self.run_cli("status", CONSERVATION_MODE=self.threshold)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Battery Capacity: 83%", result.stdout)
        self.assertIn("Battery Status: Charging", result.stdout)

    def test_mismatched_battery_paths_rejected_before_write(self):
        result = self.run_cli("set", "60", BATTERY_CAPACITY=self.a / "capacity", BATTERY_STATUS=self.b / "status")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("different batteries", result.stdout)
        self.assertEqual(self.threshold.read_text().strip(), "80")

    def test_explicit_other_threshold_rejected_before_write(self):
        result = self.run_cli("set", "60", BATTERY_CAPACITY=self.a / "capacity",
                              BATTERY_STATUS=self.a / "status", CONSERVATION_MODE=self.threshold)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("paths differ", result.stdout)
        self.assertEqual(self.threshold.read_text().strip(), "80")

    def test_symlink_alias_of_same_battery_is_accepted(self):
        alias = self.mock / "same-battery"
        alias.symlink_to(self.b, target_is_directory=True)
        result = self.run_cli("set", "60", BATTERY_CAPACITY=alias / "capacity",
                              BATTERY_STATUS=self.b / "status", CONSERVATION_MODE=self.threshold)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.threshold.read_text().strip(), "60")

    def test_exact_readback_reports_verified_threshold(self):
        result = self.run_cli("set", "77", CONSERVATION_MODE=self.threshold)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Verified threshold: 77%", result.stdout)
        self.assertEqual(self.threshold.read_text().strip(), "77")

    def test_rounded_readback_reports_actual_and_nonzero(self):
        result = self.run_cli("set", "77", CONSERVATION_MODE=self.threshold,
                              BATMAN_TEST_ROUND_PATH=self.threshold, BATMAN_TEST_ROUND_VALUE="80")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Requested 77%; driver reports 80%", result.stdout)
        self.assertNotIn("Verified threshold:", result.stdout)
        self.assertEqual(self.threshold.read_text().strip(), "77")

    def test_readback_failure_is_not_reported_as_success(self):
        result = self.run_cli("set", "77", CONSERVATION_MODE=self.threshold,
                              BATMAN_TEST_ROUND_PATH=self.threshold, BATMAN_TEST_ROUND_VALUE="fail")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("actual threshold could not be verified", result.stdout)
        self.assertEqual(self.threshold.read_text().strip(), "77")

    def test_disable_readback_mismatch_is_reported(self):
        result = self.run_cli("disable", CONSERVATION_MODE=self.threshold,
                              BATMAN_TEST_ROUND_PATH=self.threshold, BATMAN_TEST_ROUND_VALUE="95")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Requested 100%; driver reports 95%", result.stdout)
        self.assertNotIn("Verified threshold: 100%", result.stdout)

    def test_platform_vendor_fallback_uses_mock_root(self):
        self.threshold.unlink()
        vendor = self.sysfs / "devices/platform/samsung"
        vendor.mkdir(parents=True)
        (vendor / "battery_life_extender").write_text("1\n")
        result = self.run_cli("status")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("[Samsung Extender]", result.stdout)
        self.assertIn("Conservation Mode: ENABLED (80%)", result.stdout)


if __name__ == "__main__":
    unittest.main()
