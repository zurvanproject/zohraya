import argparse
import importlib.util
from pathlib import Path
import shutil
import unittest
from unittest.mock import patch

import test_nasu_offsite_roundtrip_e2e as shell
import test_nasu_ollama_4b_recovery as ollama

spec = importlib.util.spec_from_file_location("gpu_move", Path(__file__).resolve().parents[1]/"gpu_move.py")
move = importlib.util.module_from_spec(spec)
spec.loader.exec_module(move)


class Transfer(unittest.TestCase):
    def test_roundtrip(self):
        old = shell.OffsiteRoundTripE2E("test_cold_restart_without_original_host")
        assets = ollama.SyntheticOllamaRecovery("test_snapshot_is_complete_and_verifiable")
        for fixture in (old, assets):
            self.addCleanup(fixture.doCleanups)
            fixture.setUp()
        shutil.copy(move.TOOLS/"nasu_ollama_4b_recovery.py", old.root)
        for rel in ("frontier-lab/frontier", "zurvan-world-lab/lab",
                    "learning-lab/feedback", "zurvan-perspective/ledger"):
            path = old.base/(rel+".sqlite3")
            path.parent.mkdir(exist_ok=True)
            shutil.copy(old.base/"continuity/continuity.sqlite3", path)
        result = old.run_drill(NASU_BUNDLE_OLLAMA_QWEN3_4B="1",
                               NASU_OLLAMA_MODELS_DIR=str(assets.models),
                               NASU_OLLAMA_BIN=str(assets.binary),
                               NASU_OLLAMA_LIB_DIR=str(assets.libs))
        self.assertEqual(result.returncode, 0, result.stderr)
        old.base.rename(old.root/"gone")
        old.repo.rename(old.root/"unavailable")
        dest = old.root/"new"
        args = argparse.Namespace(destination=dest, source=old.store/"stored", snapshot=None)
        with patch.object(move.shutil,"which",return_value="/fake/ollama"), patch.object(move,"smoke",return_value=1024):
            report = move.target(args)
        self.assertEqual(report["optional_absent"], [])
        self.assertIn("feedback.sqlite3",report["databases"])
        self.assertFalse(report["activation"])
        self.assertEqual((dest/"models"/move.model.TAG_REL).read_bytes(),assets.tag.read_bytes())

    def test_vram(self):
        for size in (0, 1234):
            with patch.object(move,"api",side_effect=[{"done":True,"response":"سلام"},
                    {"models":[{"name":move.model.TAG,"size_vram":size}]}]):
                if size:
                    self.assertEqual(move.probe(1),size)
                else:
                    with self.assertRaises(RuntimeError):
                        move.probe(1)
