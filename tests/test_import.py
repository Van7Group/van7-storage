import json
import tempfile
import unittest
from pathlib import Path
from scripts.import_tools import plan, run


def card(name, url, **fields):
    return dict(name=name, url=url, desc="Example tool", cat="dev", **fields)


class TestImport(unittest.TestCase):
    def setUp(self):
        self.data = {"cats": [{"id": "dev"}], "items": [
            card("Old", "https://github.com/Old/Project", id=1,
                 aliases=["https://tool.example/"])]}
        self.cache = {"repos": {"old/project": {
            "url": "https://github.com/New/Project", "homepage": "https://home.example"}}}

    def test_aliases_and_review(self):
        report = plan(self.data, [
            "http://www.tool.example/?utm_source=test",
            "https://github.com/OLD/project.git",
            "https://github.com/new/project",
            "https://home.example",
            card("o-ld", "https://another.example"),
            "https://github.com/old/project/blob/main/readme.md",
        ], self.cache)
        self.assertEqual([len(report[k]) for k in ("duplicate", "review", "draft")], [2, 3, 1])

    def test_distinct_and_in_batch(self):
        urls = ["https://x.example/" + part for part in ("#01a", "#01b", "?id=1", "?id=2", "A", "a")]
        cards = [card(str(n), url) for n, url in enumerate(urls)]
        report = plan(self.data, cards + cards, {})
        self.assertEqual(len(report["ready"]), len(urls))
        self.assertEqual(len(report["duplicate"]), len(urls))

    def test_invalid(self):
        rows = ["javascript:bad", "https://user:pass@example.org", None,
                card("Bad", "https://new.example", id="1"),
                card("Bad", "https://new.example", tags="bad"),
                card("Bad", "https://new.example", aliases=["file:///invalid"])]
        self.assertEqual(len(plan(self.data, rows, {})["review"]), len(rows))

    def test_preview_apply_repeat(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "data.json"
            original = json.dumps(self.data).encode()
            path.write_bytes(original)
            batch = [card("Good", "https://new.example"), "https://draft.example"]
            self.assertEqual(run(root, batch)["applied"], 0)
            self.assertEqual(path.read_bytes(), original)
            self.assertEqual(run(root, batch, True)["applied"], 1)
            self.assertEqual(run(root, batch, True)["applied"], 0)
            self.assertEqual(json.loads(path.read_bytes())["items"][0], self.data["items"][0])
