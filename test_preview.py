import json
from pathlib import Path
import subprocess
import sys
import unittest

TARGET = dict(id="a", action="target", revision=0, rows="1 2 | 3; 2 4 | 6 target 1 2")


def exchange(*requests):
    data = b"".join((r if isinstance(r,bytes) else json.dumps(r).encode())+b"\n" for r in requests)
    out = subprocess.check_output([sys.executable, "-B", "thoth.py", "--stdio"],
                                  input=data, cwd=Path(__file__).parent, timeout=15)
    return [json.loads(line) for line in out.splitlines()]


class Protocol(unittest.TestCase):
    def test_codex(self):
        hello, a, receipt, b, replay = exchange(dict(id="hi",action="capabilities",revision=0),
            TARGET, dict(id="r",action="receipt",revision=1), dict(TARGET,id="b",revision=1), TARGET)
        self.assertEqual(hello["version"], 1)
        self.assertEqual(a["status"], "exact")
        self.assertEqual(a["certificate"]["lambda"], ["1","0"])
        self.assertEqual(receipt["source"], "a")
        self.assertEqual(receipt["receipt"], a["receipt"])
        self.assertEqual(b["revision"], 2)
        self.assertEqual(replay, dict(a,replayed=True,current_revision=2))

    def test_rejections(self):
        bad = [dict(TARGET,id="b"),dict(TARGET,revision=False),dict(TARGET,rows="other"),
               dict(TARGET,revision=1,id="c",path="file"), b'{"id":"a","id":"b"}',
               b"\xff", dict(id="x",action="target",revision=1,rows="nonsense")]
        rows = exchange(TARGET,*bad)
        self.assertEqual(rows[1:], [dict(status="rejected",revision=1)]*len(bad))
        self.assertEqual(exchange(dict(id="r",action="receipt",revision=0)),
                         [dict(status="rejected",revision=0)])

    def test_other_certificates(self):
        variable, impossible = exchange(dict(TARGET,rows="1 2 | 3 target 1 0"),
            dict(TARGET,id="b",revision=1,rows="1 2 | 3; 1 2 | 4 target 1 0"))
        self.assertEqual(variable["kind"], "variable")
        self.assertIn("d", variable["certificate"])
        self.assertEqual(impossible["kind"], "inconsistent")
        self.assertIn("z", impossible["certificate"])

    def test_bad_pin(self):
        import tempfile
        from unittest.mock import patch
        from session import History
        with tempfile.TemporaryDirectory() as tmp:
            fake = Path(tmp)/"lean"
            fake.write_bytes(b"not a compiler")
            with patch("propositions.LEAN",fake):
                r = History(Path(tmp)/"test.sqlite").ask("Test","prove A -> A")["result"]
            self.assertEqual(r["status"], "unresolved")
            self.assertFalse(r["checks"])

    def test_limits(self):
        self.assertEqual(exchange(b"x"*16385,TARGET),[dict(status="oversize")])
        self.assertEqual(len(exchange(*([b"?"]*129))),128)


if __name__ == "__main__":
    unittest.main()
