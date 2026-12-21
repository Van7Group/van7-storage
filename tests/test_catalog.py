import unittest
from scripts import enrich, build_views
from unittest.mock import patch


class CatalogTests(unittest.TestCase):
    def test_repository_scope(self):
        self.assertEqual(enrich.slug("https://github.com/TEAM/Tool.git"), "team/tool")
        self.assertEqual(enrich.slug("https://github.com/Team/Tool/blob/main/file"), "team/tool")
        for url in ("https://github.com/Team", "https://github.com/", "https://github.com/topics/web", "https://example.org/a/b"):
            self.assertIsNone(enrich.slug(url))

    def test_missing_or_private(self):
        for row in (None, {"isPrivate": True, "name": "hidden"}):
            self.assertEqual(enrich.record(row,"2026-12-21"), {"checked":"2026-12-21","status":"unavailable"})

    def test_cache(self):
        with patch.object(enrich,"fetch") as fetch:
            enrich.lookup(["https://github.com/TEAM/Tool"], {"team/tool": {}})
            fetch.assert_not_called()

    def test_views(self):
        data = build_views.load()
        views = build_views.build(data)
        self.assertIn(f"{len(data['items']):,} tools",views["README.md"])
        self.assertIn(data["items"][-1]["name"],views["README.md"])
        self.assertIn("https://van7-moldova.com/labs/catalog/",views["README.md"])
