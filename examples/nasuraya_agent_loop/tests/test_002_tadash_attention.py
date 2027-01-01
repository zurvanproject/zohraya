"""Include synthetic Tadash attention regressions in the agent discovery suite."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from examples.nasuraya_body_loop.__main__ import SOURCE, verified_sources


class TadashAttentionIntegration(unittest.TestCase):
    def test_attention_and_decision_evidence(self):
        # Generate defaults only in a clean, verified copy. No live agent state.
        with tempfile.TemporaryDirectory(prefix="tadash-attention-") as directory:
            work = Path(directory)
            for name in verified_sources():
                target = work / name
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(SOURCE / name, target)
            for args in (["synthetic_fixture.py"], ["-m", "unittest", "test_attention_evidence"]):
                with self.subTest(step=args[-1]):
                    result = subprocess.run(
                        [sys.executable, "-E", "-s", "-B", *args], cwd=work,
                        capture_output=True, text=True, timeout=100, check=False,
                    )
                    self.assertEqual(result.returncode, 0, result.stderr[-1500:])
