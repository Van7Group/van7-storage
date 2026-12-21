#!/usr/bin/env python3
"""Merge recent radar reports into an offline review queue. Never publish."""
import argparse
from datetime import date, timedelta
import json
import os
from pathlib import Path
import tempfile

if __package__:
    from .import_tools import keys, plan, url_key
else:
    from import_tools import keys, plan, url_key


def collect(reports, target, catalog, today=None):
    today = today or date.today()
    if not reports.is_dir():
        raise FileNotFoundError(reports)
    data = json.loads((catalog / "data.json").read_bytes())
    cache = json.loads((catalog / "catalog/github.json").read_bytes())
    if not data["items"] or not data["cats"] or not isinstance(cache["repos"], dict):
        raise ValueError("Invalid catalog")
    pending = {}
    if target.exists():
        old = json.loads(target.read_bytes())
        for entry in old["candidates"] + old["review"]:
            pending[url_key(entry["card"]["url"])] = entry
    for offset in reversed(range(14)):
        day = (today - timedelta(days=offset)).isoformat()
        path = reports / (day + ".candidates.json")
        if not path.exists():
            continue
        for row in json.loads(path.read_bytes())["final"]:
            key = url_key(row["url"])
            prev = pending.get(key, {})
            if prev.get("last_seen", "") >= day:
                continue
            card = dict(name=row.get("name"), url=row["url"], cat=row.get("category_id"),
                        desc=row.get("desc"))
            if row.get("license") and row["license"] != "NOASSERTION":
                card["license"] = row["license"]
            pending[key] = dict(card=card, stars=row.get("stars"), homepage=row.get("homepage"),
                                first_seen=prev.get("first_seen", day), last_seen=day)

    # Confirmed URLs only. Shared repository homepages require human review.
    published = {k for i in data["items"] for k in keys(i, {})}
    rows = [entry for key, entry in sorted(pending.items()) if key not in published]
    proposals = [r["card"] for r in rows]
    results = plan(data, proposals, cache)
    review = {x["row"]: x for x in results["review"] + results["duplicate"]}
    incomplete = {url_key(c["url"]) for c in results["draft"]}
    output = {"candidates": [], "review": []}
    for n, row in enumerate(rows, 1):
        row.pop("reason", None)
        row.pop("matches", None)
        if n in review:
            conflict = review[n]
            row["reason"] = conflict.get("reason", "Potential duplicate")
            row["matches"] = conflict.get("matches", [])
        elif url_key(row["card"]["url"]) in incomplete:
            row["reason"] = "Missing required field"
        elif row.get("homepage"):
            try:
                if url_key(row["homepage"]) in published:
                    row["reason"] = "Homepage already listed"
            except ValueError:
                row["reason"] = "Invalid homepage"
        output["review" if "reason" in row else "candidates"].append(row)
    payload = (json.dumps(output, ensure_ascii=False, indent=1) + "\n").encode()
    if not target.exists() or target.read_bytes() != payload:
        target.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as f:
            tmp = Path(f.name)
        try:
            tmp.write_bytes(payload)
            os.replace(tmp, target)
        finally:
            tmp.unlink(missing_ok=True)
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reports", type=Path)
    parser.add_argument("queue", type=Path)
    parser.add_argument("--catalog", type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args()
    result = collect(args.reports, args.queue, args.catalog)
    print(json.dumps({k: len(v) for k, v in result.items()}))
