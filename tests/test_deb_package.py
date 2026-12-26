"""Real Debian archive metadata and isolated extract-only user journey."""
from pathlib import Path
import io
import os
import shutil
import subprocess
import tarfile
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
BUILDER = ROOT / "scripts/build-deb.sh"


@unittest.skipUnless(shutil.which("dpkg-deb") and shutil.which("dpkg"), "Debian packaging tools unavailable")
class DebianPackageTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.out = self.root / "package output"

    def build(self, tag):
        result = subprocess.run(
            ["bash", str(BUILDER), str(self.out), tag], cwd=self.root,
            text=True, capture_output=True, timeout=15,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("unusual owner or group", result.stderr)
        package = self.out / f"batman-{tag}.deb"
        self.assertTrue(package.is_file())
        return package

    def archive_members(self, package, flag):
        raw = subprocess.check_output(["dpkg-deb", flag, str(package)], timeout=10)
        with tarfile.open(fileobj=io.BytesIO(raw), mode="r:") as archive:
            return {m.name.removeprefix("./").rstrip("/"): m for m in archive.getmembers()}

    def test_dev_and_release_version_names(self):
        for tag, version in (("dev", "0.0.0-dev"), ("v1.2.3", "1.2.3")):
            with self.subTest(tag=tag):
                package = self.build(tag)
                output = subprocess.check_output(
                    ["dpkg-deb", "--field", str(package), "Version"], text=True, timeout=10,
                )
                self.assertEqual(output.strip(), version)

    def test_package_payload_root_owner_and_no_local_path_or_scripts(self):
        package = self.build("v1.2.3")
        members = self.archive_members(package, "--fsys-tarfile")
        self.assertEqual({name for name, member in members.items() if member.isfile()}, {"usr/bin/batman"})
        for name, member in members.items():
            with self.subTest(name=name):
                self.assertEqual((member.uid, member.gid), (0, 0))
                self.assertFalse(name.startswith("usr/local"))
                self.assertFalse(member.issym() or member.islnk())
        self.assertEqual(members["usr/bin/batman"].mode & 0o7777, 0o755)
        control = self.archive_members(package, "--ctrl-tarfile")
        self.assertFalse({"preinst", "postinst", "prerm", "postrm"}.intersection(control))

    def test_extract_preserves_manual_copy_and_runs_packaged_diagnostics(self):
        package = self.build("dev")
        extracted = self.root / "extract-only"
        manual = extracted / "usr/local/bin/batman"
        manual.parent.mkdir(parents=True)
        manual.write_bytes(b"#!/bin/sh\necho manual-fixture\n")
        manual.chmod(0o700)
        original = manual.read_bytes()
        subprocess.run(["dpkg-deb", "-x", str(package), str(extracted)], check=True, timeout=10)
        self.assertEqual(manual.read_bytes(), original)
        self.assertEqual(manual.stat().st_mode & 0o7777, 0o700)
        packaged = extracted / "usr/bin/batman"
        self.assertEqual(packaged.read_bytes(), (ROOT / "batman").read_bytes())
        self.assertTrue(os.access(packaged, os.X_OK))
        self.assertEqual(
            shutil.which("batman", path=f"{manual.parent}{os.pathsep}{packaged.parent}"),
            str(manual),
        )

        sysfs = self.root / "mock sysfs"
        battery = sysfs / "class/power_supply/BAT0"
        battery.mkdir(parents=True)
        for name, value in (("type", "Battery"), ("capacity", "71"), ("status", "Charging")):
            (battery / name).write_text(value + "\n")
        vendor = sysfs / "bus/platform/drivers/ideapad_acpi/mock/conservation_mode"
        vendor.parent.mkdir(parents=True)
        vendor.write_text("0\n")
        tools = self.root / "tools"
        tools.mkdir()
        for name in ("sudo", "nohup"):
            stub = tools / name
            stub.write_text("#!/bin/sh\nexit 99\n")
            stub.chmod(0o755)
        env = {
            "PATH": str(tools) + os.pathsep + os.defpath,
            "HOME": str(self.root),
            "BATMAN_SYSFS_ROOT": str(sysfs),
            "LIMIT80_PIDFILE": str(self.root / "pid"),
            "LIMIT80_STATE": str(self.root / "state"),
            "LIMIT80_LOG": str(self.root / "log"),
        }
        result = subprocess.run([str(packaged), "status"], env=env, text=True,
                                capture_output=True, timeout=5)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Battery Capacity: 71%", result.stdout)
        refused = subprocess.run([str(packaged), "enable", "80"], env=env, text=True,
                                 capture_output=True, timeout=5)
        self.assertNotEqual(refused.returncode, 0)
        self.assertIn("Explicit percentage not supported", refused.stdout)
        self.assertEqual(vendor.read_text(), "0\n")
        for name in ("LIMIT80_PIDFILE", "LIMIT80_STATE", "LIMIT80_LOG"):
            self.assertFalse(Path(env[name]).exists())

    def test_invalid_tags_do_not_create_artifacts(self):
        for tag in ("../escape", "vbad", ""):
            with self.subTest(tag=tag):
                result = subprocess.run(
                    ["bash", str(BUILDER), str(self.out), tag], cwd=self.root,
                    text=True, capture_output=True, timeout=10,
                )
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse(self.out.exists())


if __name__ == "__main__":
    unittest.main()
