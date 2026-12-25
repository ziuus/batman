"""Release checksum proof with real tiny archives, no system install/hardware."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
SCRIPT=ROOT/'scripts/release-checksums.sh'


class ReleaseChecksums(unittest.TestCase):
    def run_checksums(self, path, tag='v1.0.7-test'):
        return subprocess.run(['bash',str(SCRIPT),str(path),tag],text=True,capture_output=True,timeout=10)

    def test_missing_artifact_fails_without_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp)
            (d/'batman-v1.0.7-test.tar.gz').write_bytes(b'test only')
            result=self.run_checksums(d)
            self.assertNotEqual(result.returncode,0)
            self.assertIn('Missing/invalid release artifact',result.stderr)
            self.assertFalse((d/'checksums-v1.0.7-test.sha256').exists())

    @unittest.skipUnless(shutil.which('dpkg-deb') and shutil.which('tar'),'packaging tools unavailable')
    def test_real_archives_verify_after_download_relocation(self):
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp); built=d/'CI output'; built.mkdir(); download=d/'user download'; download.mkdir()
            tag='v1.0.7-test'
            tar=built/f'batman-{tag}.tar.gz'; deb=built/f'batman-{tag}.deb'
            subprocess.run(['tar','-czf',str(tar),'-C',str(ROOT),'batman','README.md','install.sh','LICENSE'],check=True,timeout=10)
            staging=d/'pkg'; binary=staging/'usr/local/bin/batman'; binary.parent.mkdir(parents=True)
            shutil.copyfile(ROOT/'batman',binary); binary.chmod(0o755)
            control=staging/'DEBIAN';control.mkdir()
            (control/'control').write_text('Package: batman\nVersion: 1.0.7-test\nSection: utils\nPriority: optional\nArchitecture: all\nDepends: bash\nMaintainer: Test <test@example.invalid>\nDescription: Local packaging fixture only\n')
            subprocess.run(['dpkg-deb','--build',str(staging),str(deb)],check=True,capture_output=True,timeout=10)
            result=self.run_checksums(built,tag)
            self.assertEqual(result.returncode,0,result.stderr)
            manifest=built/f'checksums-{tag}.sha256'
            self.assertEqual([s.split('  ',1)[1] for s in manifest.read_text().splitlines()],[tar.name,deb.name])
            for f in (tar,deb,manifest): shutil.copyfile(f,download/f.name)
            verified=subprocess.run(['sha256sum','-c',manifest.name],cwd=download,text=True,capture_output=True,timeout=10)
            self.assertEqual(verified.returncode,0,verified.stderr)
            self.assertIn(tar.name+': OK',verified.stdout)
            self.assertIn(deb.name+': OK',verified.stdout)
            extracted=d/'extract-only'
            subprocess.run(['dpkg-deb','-x',str(download/deb.name),str(extracted)],check=True,timeout=10)
            self.assertEqual((extracted/'usr/local/bin/batman').read_bytes(),(ROOT/'batman').read_bytes())
            (download/deb.name).write_bytes(b'invalid altered artifact')
            failed=subprocess.run(['sha256sum','-c',manifest.name],cwd=download,text=True,capture_output=True,timeout=10)
            self.assertNotEqual(failed.returncode,0)


if __name__=='__main__': unittest.main()
