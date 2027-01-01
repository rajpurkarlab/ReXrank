import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from medgemma_inference import MedGemmaMCQInference


class CheckpointTest(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "results.json"
        self.old = '{"first": {"answer": "A"}}'
        self.path.write_text(self.old)
        self.runner = MedGemmaMCQInference.__new__(MedGemmaMCQInference)
        self.runner.process_single_case = Mock(return_value={"answer": "B"})

    def test_interrupted_write_leaves_previous_checkpoint_intact(self):
        def interrupt(results, stream, **kwargs):
            stream.write("{")
            raise KeyboardInterrupt

        with patch("medgemma_inference.json.dump", side_effect=interrupt):
            with self.assertRaises(KeyboardInterrupt):
                self.runner.process_batch({"second": {}}, output_file=self.path)
        self.assertEqual(self.path.read_text(), self.old)
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])

    def test_damaged_checkpoint_is_not_overwritten(self):
        self.path.write_text('{"first":')
        with self.assertRaises(json.JSONDecodeError):
            self.runner.process_batch({"second": {}}, output_file=self.path)
        self.runner.process_single_case.assert_not_called()
        self.assertEqual(self.path.read_text(), '{"first":')

    def test_write_error_is_not_saved_as_case_error(self):
        with patch("medgemma_inference.json.dump", side_effect=OSError("disk full")) as dump:
            with self.assertRaisesRegex(OSError, "disk full"):
                self.runner.process_batch({"second": {}}, output_file=self.path)
        self.assertEqual(dump.call_count, 1)
        self.assertEqual(self.path.read_text(), self.old)

    def test_resume_preserves_successes_and_records_case_errors(self):
        self.runner.process_single_case.side_effect = [{"answer": "B"}, ValueError("bad input")]
        result = self.runner.process_batch({"first": {}, "second": {}, "third": {}}, output_file=self.path)
        self.assertEqual(self.runner.process_single_case.call_count, 2)
        self.assertEqual(result, {"first": {"answer": "A"}, "second": {"answer": "B"},
                                  "third": {"error": "bad input"}})
        self.assertEqual(json.loads(self.path.read_text()), result)
