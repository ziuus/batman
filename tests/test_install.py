"""Regression tests for the public BATMAN installer; never touch real sysfs."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


class InstallerTest(unittest.TestCase):
    def run_install(self, prefix, cwd, *args):
        return subprocess.run(
            [str(ROOT / "install.sh"), "--prefix", str(prefix), "--no-sudo", *args],
            cwd=cwd,
            text=True,
            capture_output=True,
        )

    def test_direct_install_from_unrelated_cwd_and_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            other = path / "different cwd"
            other.mkdir()
            prefix = path / "prefix with spaces"
            # No shell wraps the installer; a missing first-line shebang fails this.
            result = self.run_install(prefix, other)
            self.assertEqual(result.returncode, 0, result.stderr)
            binary = prefix / "bin" / "batman"
            self.assertEqual(binary.read_bytes(), (ROOT / "batman").read_bytes())
            self.assertTrue(os.access(binary, os.X_OK))
            mock = path / "mock"
            mock.mkdir()
            for name, content in {"capacity": "61", "status": "Discharging",
                                  "conservation_mode": "0"}.items():
                (mock / name).write_text(content)
            env = dict(os.environ, BATTERY_CAPACITY=str(mock / "capacity"),
                       BATTERY_STATUS=str(mock / "status"),
                       CONSERVATION_MODE=str(mock / "conservation_mode"),
                       LIMIT80_PIDFILE=str(mock / "pid"))
            proc = subprocess.run([str(binary), "status"], env=env,
                                  capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertIn("Battery Capacity", proc.stdout)
            self.assertIn("61%", proc.stdout)
            # Same bytes must remain unchanged on repeated invocation.
            before = binary.stat().st_mtime_ns
            result = self.run_install(prefix, other)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("already installed", result.stdout)
            self.assertEqual(binary.stat().st_mtime_ns, before)

    def test_restore_executable_bit(self):
        with tempfile.TemporaryDirectory() as tmp:
            prefix = Path(tmp)
            binary = prefix / "bin" / "batman"
            binary.parent.mkdir()
            binary.write_bytes((ROOT / "batman").read_bytes())
            binary.chmod(0o644)
            result = self.run_install(prefix, prefix)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue(os.access(binary, os.X_OK))

    @unittest.skipIf(os.getuid() == 0, "root correctly skips sudo")
    def test_privilege_mode_includes_directory_creation(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            prefix = path / "prefix"
            log = path / "sudo-commands"
            fake_bin = path / "fake-bin"
            fake_bin.mkdir()
            sudo = fake_bin / "sudo"
            # Stub sudo only within this process. Commands still operate in tmp.
            sudo.write_text('#!/bin/bash\nprintf "%s\\n" "$1" >> "$BATMAN_TEST_LOG"\nexec "$@"\n')
            sudo.chmod(0o755)
            env = dict(os.environ, PATH=str(fake_bin) + os.pathsep + os.environ["PATH"],
                       BATMAN_TEST_LOG=str(log))
            result = subprocess.run([str(ROOT / "install.sh"), "--prefix", str(prefix)],
                                    cwd=path, capture_output=True, text=True, env=env)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(log.read_text().splitlines(), ["mkdir", "install"])
            self.assertTrue((prefix / "bin" / "batman").is_file())

    def test_invalid_prefix_is_rejected(self):
        for args in (["--prefix"], ["--prefix="], ["--prefix", "--no-sudo"]):
            with self.subTest(args=args):
                result = subprocess.run([str(ROOT / "install.sh"), *args],
                                        capture_output=True, text=True)
                self.assertEqual(result.returncode, 2)
                self.assertIn("--prefix requires a path", result.stderr)


if __name__ == "__main__":
    unittest.main()
