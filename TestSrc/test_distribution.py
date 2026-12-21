import hashlib
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from Main import runlog, task_api
import download_models as models


class DistributionTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        metadata = patch.object(runlog, "RUNS", self.root)
        metadata.start()
        self.addCleanup(metadata.stop)

    def test_manual_lock_blocks_submission_and_releases(self):
        with patch("subprocess.Popen", return_value=Mock(pid=os.getpid())) as launch:
            with task_api.dispatch_lock(), self.assertRaises(task_api.ControlBusy):
                task_api.Tasks().start("文化中心", navigation_mode="map_only")
            launch.assert_not_called()
            first = task_api.Tasks().start("文化中心", navigation_mode="map_only")
            second = task_api.Tasks().start("喷泉")
            self.assertEqual(second["active_task_id"], first["task_id"])
            launch.assert_called_once()
            self.assertIsNone(task_api.Tasks().current_id())

    def test_dead_worker_does_not_block(self):
        runlog.save_json(self.root / ".current.json", {"task_id": runlog.new_run_id(), "pid": 42})
        with patch.object(task_api, "worker_alive", return_value=False):
            self.assertIsNone(task_api.shared_id())

    def test_offline_verification_and_atomic_repair(self):
        name = "test.pt"
        path = self.root / "Models" / name
        source = self.root / name
        with patch.dict(models.MODELS, {name: ("", hashlib.sha256(b"correct").hexdigest())}):
            source.write_bytes(b"correct")
            models.ensure(path, source=self.root)
            models.ensure(path, check=True)
            path.write_bytes(b"original")
            with self.assertRaises(ValueError):
                models.ensure(path, source=self.root)
            source.write_bytes(b"corrupt")
            with self.assertRaises(ValueError):
                models.ensure(path, repair=True, source=self.root)
            self.assertEqual(path.read_bytes(), b"original")
            self.assertFalse(list(path.parent.glob("*.part")))
            source.write_bytes(b"correct")
            models.ensure(path, repair=True, source=self.root)
            self.assertEqual(path.read_bytes(), b"correct")
