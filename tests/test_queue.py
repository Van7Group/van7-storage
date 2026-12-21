from datetime import date
import json
from pathlib import Path
import tempfile
import unittest

from scripts.candidate_queue import collect


class QueueTests(unittest.TestCase):
    def test_accumulate_recheck_and_recover(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "catalog").mkdir()
            (root / "catalog/github.json").write_text('{"repos":{}}')
            dest = root / "queue.json"
            db = root / "data.json"
            known = dict(id="k", name="Known", cat="dev", url="https://known.example")
            data = {"cats": [{"id": "dev"}], "items": [known]}
            db.write_text(json.dumps(data))
            report = root / "2026-12-19.candidates.json"
            rows = [dict(name=n, category_id="dev", desc="A tool", url="https://"+u+".example")
                    for n,u in [("New","new"),("Known","different"),("Already","known")]]
            report.write_text(json.dumps({"final": rows + rows}))
            run = lambda day: collect(root, dest, root, date(2026,12,day))
            output = run(21)
            self.assertEqual([len(output[k]) for k in ("candidates","review")], [1,1])
            self.assertEqual(output, run(21))
            report.write_text("bad json")
            with self.assertRaises(ValueError):
                run(21)
            self.assertEqual(json.loads(dest.read_bytes()),output)
            report.unlink()
            self.assertEqual(output,run(22))
            data["items"].append(dict(id="new", **output["candidates"][0]["card"]))
            db.write_text(json.dumps(data))
            self.assertFalse(run(23)["candidates"])
