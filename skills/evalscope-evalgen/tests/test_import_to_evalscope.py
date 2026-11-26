import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'scripts' / 'import_to_evalscope.py'


class ImportToEvalScopeTest(unittest.TestCase):
    def _run(self, *args):
        return subprocess.run(
            [sys.executable, str(SCRIPT), *args],
            capture_output=True,
            text=True,
            timeout=20,
        )

    def test_rejects_path_outside_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = base / 'root'
            root.mkdir()
            outside = base / 'outside.jsonl'
            outside.write_text('{}\n', encoding='utf-8')
            result = self._run(
                '--eval-set',
                str(outside),
                '--eval-set-root',
                str(root),
                '--service-url',
                'http://127.0.0.1:1',
                '--timeout',
                '0.5',
            )
        self.assertEqual(result.returncode, 2)
        self.assertIn('outside the eval-set root', result.stdout)

    def test_reports_unreachable_service(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = base / 'root'
            root.mkdir()
            eval_set = root / 'eval_set.v1.jsonl'
            eval_set.write_text('{}\n', encoding='utf-8')
            result = self._run(
                '--eval-set',
                str(eval_set),
                '--eval-set-root',
                str(root),
                '--service-url',
                'http://127.0.0.1:1',
                '--timeout',
                '0.5',
            )
        self.assertEqual(result.returncode, 2)
        self.assertIn('not reachable', result.stdout)
        self.assertIn('--eval-set-root', result.stdout)


if __name__ == '__main__':
    unittest.main()
