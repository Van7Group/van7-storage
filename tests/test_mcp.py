import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from scripts.catalog_mcp import Source, TOOLS, rpc


class TestCatalogMCP(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = Source(False).get()

    def test_lookup(self):
        row = self.catalog.call("check_existing", {"key":"https://github.com/mksglu/context-mode"})["items"][0]
        self.assertEqual(row["url"], "https://contextmode.ai")
        self.assertEqual(self.catalog.call("get_tool", {"key": str(row["id"])})["items"][0],row)
        results = self.catalog.call("find_alternatives",{"key":str(row["id"])})["items"]
        self.assertTrue(results)
        self.assertTrue(all(r["id"]!=row["id"] and r["cat"]==row["cat"] for r in results))

    def test_search(self):
        rows = self.catalog.call("search_tools",{"query":"svgdiagram","limit":1})["items"]
        self.assertEqual(rows[0]["name"].lower(),"svgdiagram")
        free = self.catalog.call("find_free_tools",{})["items"]
        self.assertTrue(free and all(r.get("free") for r in free))
        self.assertEqual(len(self.catalog.call("get_new_tools",{"limit":3})["items"]),3)
        with self.assertRaises(ValueError):
            self.catalog.call("get_new_tools",{"limit":1000})

    def test_cache(self):
        with tempfile.TemporaryDirectory() as temp:
            src = Source(True)
            src.path = Path(temp)/"tools.json"
            src.path.write_bytes(Source(False).path.read_bytes())
            with patch("scripts.catalog_mcp.urlopen",side_effect=OSError):
                self.assertTrue(src.get().rows)
                src.expires = 0
                with patch("scripts.catalog_mcp.time.time",return_value=src.path.stat().st_mtime+1800):
                    self.assertTrue(src.get().rows)

    def test_stdio(self):
        msgs = [{"jsonrpc":"2.0","id":0,"method":"initialize","params":{"protocolVersion":"2025-06-18"}},
                {"jsonrpc":"2.0","method":"notifications/initialized"},
                {"jsonrpc":"2.0","id":1,"method":"tools/list"},
                {"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"get_new_tools"}}]
        path = Path(__file__).resolve().parents[1]/"scripts"/"catalog_mcp.py"
        proc = subprocess.run([sys.executable,"-I",str(path)],input="\n".join(map(json.dumps,msgs)),
                              text=True,capture_output=True,check=True,timeout=15)
        init, listing, call = [json.loads(l)["result"] for l in proc.stdout.splitlines()]
        self.assertEqual(init["protocolVersion"],"2025-06-18")
        self.assertEqual(set(t["name"] for t in listing["tools"]),set(TOOLS))
        self.assertTrue(json.loads(call["content"][0]["text"])["items"])
