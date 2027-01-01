import json
import subprocess
import sys
import zipfile
import unittest
from pathlib import Path

import test_nasu_portable as fixture
import test_nasu_offsite_roundtrip_e2e as shell


class Entry(unittest.TestCase):
    # Reuse the synthetic database setup without running inherited cases twice.
    setUpClass = classmethod(fixture.Portable.setUpClass.__func__)
    setUp = fixture.Portable.setUp
    def invoke(self, archive, flag, key, dest):
        return subprocess.run([sys.executable, "-I", "-B",
                               str(Path(__file__).resolve().parents[1]/"recover.py"),
                               "--archive", archive, flag, key, "--destination", dest],
                              cwd=self.base, capture_output=True, text=True, timeout=30)

    def test_drive_wrapper(self):
        src, meta, key = fixture.p.export(self.home, self.base, self.key.public_key())
        wrapper = self.base/"drive.zip"
        with zipfile.ZipFile(wrapper, "w") as z:
            z.write(src, "Nasu-Encrypted.zip")
            z.writestr("../outside", "ignore")
            z.writestr("restore.sh", "touch executed")
        self.home.rename(self.base/"offline")
        for i, (archive, flag, secret) in enumerate([
                (wrapper, "--local-key", key), (src, "--private-key", self.private)]):
            dest = self.base/str(i)
            result = self.invoke(archive, flag, secret, dest)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertFalse(json.loads(result.stdout)["activation"])
            self.assertEqual(json.loads((dest/"manifest.json").read_text()), meta)
            self.assertNotEqual(self.invoke(archive, flag, secret, dest).returncode, 0)
        self.assertFalse((self.base/"outside").exists())
        self.assertFalse((self.base/"executed").exists())

    def test_corrupt_wrapper(self):
        broken = self.base/"bad.zip"
        with zipfile.ZipFile(broken, "w") as z:
            z.writestr("Nasu-Encrypted.zip", b"invalid")
        dest = self.base/"out"
        result = self.invoke(broken, "--private-key", self.private, dest)
        self.assertEqual(result.returncode, 2)
        self.assertFalse(dest.exists())


class ColdEntry(unittest.TestCase):
    def test_without_origin(self):
        case = shell.OffsiteRoundTripE2E("test_cold_restart_without_original_host")
        self.addCleanup(case.doCleanups)
        case.setUp()
        self.assertEqual(case.run_drill().returncode, 0)
        case.repo.rename(case.root/"offline-code")
        case.base.rename(case.root/"offline-state")
        dest = case.root/"cold"
        for flag, value in [("--snapshot", "a"*64), ("--source", dest/"snapshot")]:
            out = case.root/("cold" if flag == "--snapshot" else "second")
            result = subprocess.run([sys.executable, "-I", "-B",
                                     str(Path(__file__).resolve().parents[1]/"recover.py"),
                                     flag, value, "--destination", out], env=case.env,
                                    capture_output=True, text=True, timeout=40)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout)["status"], "STAGED_INACTIVE")
            self.assertTrue((out/"code/README.md").is_file())
