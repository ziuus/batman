"""Installed CLI must not silently substitute a fixed vendor mode for a limit."""
from pathlib import Path
import os
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


class InstalledEnablePercentageTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.sysfs = root / "sys"
        self.battery = self.sysfs / "class/power_supply/BAT0"
        self.battery.mkdir(parents=True)
        for name, value in (("type", "Battery"), ("capacity", "71"), ("status", "Charging")):
            (self.battery / name).write_text(value + "\n")
        tools = root / "tools"
        tools.mkdir()
        self.unexpected = root / "unexpected"
        for name in ("sudo", "nohup"):
            stub = tools / name
            stub.write_text(
                '#!/bin/sh\nprintf "%s\\n" "$0" >> "$BATMAN_TEST_UNEXPECTED"\nexit 99\n'
            )
            stub.chmod(0o755)
        self.env = {
            "PATH": str(tools) + os.pathsep + os.defpath,
            "HOME": str(root),
            "BATMAN_SYSFS_ROOT": str(self.sysfs),
            "LIMIT80_PIDFILE": str(root / "pid"),
            "LIMIT80_STATE": str(root / "state"),
            "LIMIT80_LOG": str(root / "log"),
            "BATMAN_TEST_UNEXPECTED": str(self.unexpected),
        }
        prefix = root / "prefix"
        installed = subprocess.run(
            [str(ROOT / "install.sh"), "--prefix", str(prefix), "--no-sudo"],
            cwd=root, env=self.env, text=True, capture_output=True, timeout=5,
        )
        self.assertEqual(installed.returncode, 0, installed.stderr)
        self.bin = prefix / "bin/batman"
        self.assertTrue(self.bin.is_file() and os.access(self.bin, os.X_OK))
        self.env["PATH"] = str(prefix / "bin") + os.pathsep + self.env["PATH"]

    def node(self, relative, value):
        path = self.sysfs / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(value + "\n")
        return path

    def run_cli(self, *args, input_text=None, **overrides):
        result = subprocess.run(
            ["batman", *args], env=dict(self.env, **{k: str(v) for k, v in overrides.items()}),
            input=input_text, text=True, capture_output=True, timeout=5,
        )
        self.assertFalse(self.unexpected.exists(), "unexpected privilege or daemon action")
        for name in ("LIMIT80_PIDFILE", "LIMIT80_STATE", "LIMIT80_LOG"):
            self.assertFalse(Path(self.env[name]).exists())
        return result

    def assert_refused(self, result, path, before, message):
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn(message, result.stdout)
        self.assertEqual(path.read_text(), before + "\n")
        self.assertNotIn("Conservation mode ENABLED", result.stdout)

    def test_installed_read_only_discovery_and_menu(self):
        threshold = self.node("class/power_supply/BAT0/charge_control_end_threshold", "80")
        status = self.run_cli("status")
        self.assertEqual(status.returncode, 0, status.stderr)
        self.assertIn("Battery Capacity: 71%", status.stdout)
        self.assertIn("Charge Limit: 80%", status.stdout)
        menu = self.run_cli("interactive", input_text="1\n2\n6\n0\n")
        self.assertEqual(menu.returncode, 0, menu.stderr)
        self.assertIn("80% limiter: ACTIVE", menu.stdout)
        self.assertEqual(threshold.read_text(), "80\n")

    def test_native_default_enable_and_explicit_valid_limits(self):
        threshold = self.node("class/power_supply/BAT0/charge_control_end_threshold", "100")
        for args, expected in ((("enable",), "60"), (("enable", "77"), "77"), (("on", "80"), "80")):
            with self.subTest(args=args):
                result = self.run_cli(*args)
                self.assertEqual(result.returncode, 0, result.stdout)
                self.assertIn("Verified threshold: " + expected + "%", result.stdout)
                self.assertEqual(threshold.read_text(), expected + "\n")

    def test_invalid_explicit_input_does_not_write_native_or_vendor(self):
        threshold = self.node("class/power_supply/BAT0/charge_control_end_threshold", "80")
        vendor = self.node("bus/platform/drivers/ideapad_acpi/mock/conservation_mode", "0")
        for path, before, overrides in ((threshold, "80", {}), (vendor, "0", {"CONSERVATION_MODE": vendor})):
            for value in ("", "0", "101", "080", "garbage", "-10"):
                with self.subTest(path=path.name, value=value):
                    path.write_text(before + "\n")
                    self.assert_refused(
                        self.run_cli("enable", value, **overrides), path, before, "Invalid percentage",
                    )

    def test_explicit_percentage_does_not_silently_enable_lenovo_fixed_mode(self):
        vendor = self.node("bus/platform/drivers/ideapad_acpi/mock/conservation_mode", "0")
        for args in (("enable", "80"), ("on", "60"), ("enable", "100")):
            with self.subTest(args=args):
                vendor.write_text("0\n")
                self.assert_refused(self.run_cli(*args), vendor, "0", "Explicit percentage not supported")

    def test_explicit_percentage_refused_on_other_fixed_vendor_controls(self):
        for relative, initial in (
            ("devices/platform/samsung/battery_life_extender", "0"),
            ("devices/platform/huawei-wmi/charge_thresholds", "0 100"),
        ):
            path = self.node(relative, initial)
            with self.subTest(relative=relative):
                self.assert_refused(
                    self.run_cli("enable", "80"), path, initial, "Explicit percentage not supported",
                )
            path.unlink()

    def test_explicit_percentage_refused_on_custom_binary_override(self):
        path = self.node("custom/conservation_mode", "0")
        self.assert_refused(
            self.run_cli("on", "75", CONSERVATION_MODE=path), path, "0", "Explicit percentage not supported",
        )

    def test_no_argument_preserves_native_vendor_mode(self):
        for relative, before, after in (
            ("bus/platform/drivers/ideapad_acpi/mock/conservation_mode", "0", "1"),
            ("devices/platform/samsung/battery_life_extender", "0", "1"),
            ("devices/platform/huawei-wmi/charge_thresholds", "0 100", "40 70"),
        ):
            path = self.node(relative, before)
            with self.subTest(relative=relative):
                result = self.run_cli("enable")
                self.assertEqual(result.returncode, 0, result.stdout)
                self.assertEqual(path.read_text(), after + "\n")
            path.unlink()

    def test_surplus_arguments_are_refused_before_write(self):
        path = self.node("class/power_supply/BAT0/charge_control_end_threshold", "80")
        self.assert_refused(self.run_cli("enable", "60", "extra"), path, "80", "Usage:")


if __name__ == "__main__":
    unittest.main()
