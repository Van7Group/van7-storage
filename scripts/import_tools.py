#!/usr/bin/env python3
"""Preview a UTF-8 list of URLs or JSON cards. --apply appends only ready cards."""
import argparse
from collections import defaultdict
from datetime import date, timedelta
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import unicodedata
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
FIELDS = set("id name url cat desc github website aliases tags license platforms free checked".split())
REPO = re.compile(r"github\.com/([\w.-]+/[\w.-]+)", re.I)


def url_key(value):
    """Preserve path case, functional queries and hash routes such as CPP styles."""
    if not isinstance(value, str) or re.search(r'[\s\x00-\x1f\\<>"]', value):
        raise ValueError("Invalid URL")
    u = urlsplit(value)
    if u.scheme not in ("http", "https") or not u.hostname or u.username is not None:
        raise ValueError("Expected a public HTTP(S) URL without credentials")
    host = u.hostname.removeprefix("www.")
    if u.port is not None and u.port != (443 if u.scheme == "https" else 80):
        host += ":" + str(u.port)
    key = host + u.path.rstrip("/")
    if REPO.fullmatch(key):
        key = key.lower().removesuffix(".git")
    parts = [p for p in u.query.split("&") if p and not re.match(
        r"^(utm_[^=]*|gclid|fbclid)=", p, re.I)]
    return key + ("?" + "&".join(parts) if parts else "") + ("#" + u.fragment if u.fragment else "")


def name_key(name):
    return re.sub(r"[\W_]+", "", unicodedata.normalize("NFKC", name).casefold())


def keys(row, cache):
    values = [row.get(k) for k in ("url", "github", "website")] + row.get("aliases", [])
    urls = {url_key(v) for v in values if v}
    # A GitHub file, issue or nested page is not the repository itself.
    for key in list(urls):
        match = REPO.fullmatch(key)
        if not match:
            continue
        meta = cache.get("repos", {}).get(match[1], {})
        for field in ("url", "homepage"):
            if meta.get(field):
                try:
                    urls.add(url_key(meta[field]))
                except ValueError:
                    pass  # Optional third-party metadata can contain malformed URLs.
    return urls


def prepare(raw, cats):
    card = {"url": raw} if isinstance(raw, str) else dict(raw)
    if set(card) - FIELDS:
        raise ValueError("Unknown card field")
    key = url_key(card.get("url"))
    for field in ("tags", "platforms", "aliases"):
        values = card.get(field, [])
        if not isinstance(values, list) or not all(isinstance(x, str) and x.strip() for x in values):
            raise ValueError("Invalid " + field)
    for field in ("github", "website"):
        if field in card:
            link = url_key(card[field])
            if field == "github" and (not card[field].startswith("https://") or not REPO.fullmatch(link)
                                      or link.split("/")[1] in {"orgs","topics","features","marketplace","users","settings","collections"}):
                raise ValueError("Invalid GitHub repository URL")
    for field in ("name", "desc", "cat", "license", "free", "checked"):
        if field in card and (not isinstance(card[field], str) or not card[field].isprintable()):
            raise ValueError("Invalid " + field)
    if card.get("cat") and card["cat"] not in cats:
        raise ValueError("Unknown category")
    if card.get("desc") and (not card["desc"].isascii() or len(card["desc"]) > 200):
        raise ValueError("Description must be ASCII, up to 200 characters")
    if "free" in card and card["free"] not in ("free", "oss", "freemium"):
        raise ValueError("Invalid price tag")
    if "checked" in card:
        date.fromisoformat(card["checked"])
    card.setdefault("id", "it_" + hashlib.sha256(key.encode()).hexdigest()[:20])
    if type(card["id"]) not in (str, int) or not re.fullmatch(r"[A-Za-z0-9_-]+", str(card["id"])):
        raise ValueError("Invalid ID")
    return card


def plan(data, incoming, cache):
    cats = {c["id"] for c in data["cats"]}
    urls, names, ids = defaultdict(set), defaultdict(set), set()
    direct = defaultdict(set)
    result = {k: [] for k in ("ready", "draft", "duplicate", "review")}

    def index(card, links):
        ident = str(card["id"])
        ids.add(ident)
        for key in keys(card, {}):
            direct[key].add(ident)
        names[name_key(card["name"])].add(ident)
        for link in links:
            urls[link].add(ident)

    for row in data["items"]:
        index(row, keys(row, cache))
    drafts = set()
    for n, raw in enumerate(incoming, 1):
        try:
            card = prepare(raw, cats)
            links = keys(card, cache)
        except (TypeError, ValueError) as e:
            result["review"].append({"row": n, "reason": str(e)})
            continue
        matches = set().union(*(urls.get(k, ()) for k in links))
        same_name = names.get(name_key(card.get("name", "")), set())
        ident = str(card["id"])
        repo = REPO.fullmatch(url_key(card.get("github") or card["url"]))
        meta = cache.get("repos", {}).get(repo[1]) if repo else None
        if matches or same_name or ident in ids:
            conflicts = matches | same_name | ({ident} if ident in ids else set())
            # Shared homepage hints are not proof that two projects are identical.
            status = "duplicate" if len(conflicts) == 1 and direct.get(url_key(card["url"])) else "review"
            result[status].append({"row": n, "matches": sorted(conflicts), "card": card})
        elif meta and (
                meta.get("archived") or meta.get("status") == "unavailable" or
                (meta.get("pushed") and meta["pushed"][:10] < (date.today()-timedelta(days=365)).isoformat())):
            result["review"].append({"row": n, "reason": "Archived, inactive or unavailable repository", "card": card})
        elif not all(card.get(k, "").strip() for k in ("name", "cat", "desc")):
            if url_key(card["url"]) in drafts:
                result["duplicate"].append({"row": n, "reason":"Repeated draft URL", "card":card})
                continue
            drafts.add(url_key(card["url"]))
            match = REPO.fullmatch(url_key(card["url"]))
            if match:
                info = cache.get("repos", {}).get(match[1], {})
                card.setdefault("name", info.get("name") or match[1].split("/")[1])
                desc = info.get("description") or ""
                if desc.isascii() and desc.isprintable() and len(desc) <= 200:
                    card.setdefault("desc", desc)
            card.setdefault("name", urlsplit(card["url"]).hostname)
            card.setdefault("desc", "")
            card.setdefault("cat", "")
            result["draft"].append(card)
        else:
            result["ready"].append(card)
            index(card, links)
    return result


def run(root, incoming, apply=False, lookup=False):
    path = root / "data.json"
    original = path.read_bytes()
    data = json.loads(original)
    cache = root / "catalog/github.json"
    metadata = json.loads(cache.read_bytes()) if cache.exists() else {}
    if lookup:
        if __package__:
            from .enrich import lookup as resolve
        else:
            from enrich import lookup as resolve
        urls = [v for row in incoming for v in ([row.get('url'),row.get('github')] if isinstance(row,dict) else [row])]
        resolve(urls, metadata.setdefault("repos", {}))
    report = plan(data, incoming, metadata)
    report["applied"] = 0
    if apply and report["ready"]:
        data["items"].extend(report["ready"])
        eol = "\r\n" if b"\r\n" in original else "\n"
        with tempfile.NamedTemporaryFile(dir=root, delete=False) as tmp:
            target = Path(tmp.name)
        try:
            target.write_bytes((json.dumps(data, ensure_ascii=False, indent=1) + "\n").replace("\n", eol).encode())
            target.chmod(path.stat().st_mode & 0o777)
            if path.read_bytes() != original:
                raise ValueError("Concurrent edit detected. Retry against fresh data.")
            os.replace(target, path)
        finally:
            target.unlink(missing_ok=True)
        report["applied"] = len(report["ready"])
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", help="URL list or JSON array / items object, '-' for stdin")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--lookup", action="store_true", help="Fetch new public repository hints with gh")
    args = parser.parse_args()
    try:
        text = (sys.stdin.buffer.read() if args.input == "-" else Path(args.input).read_bytes()).decode("utf-8-sig").strip()
        rows = json.loads(text) if text.startswith(("[", "{")) else [s.strip() for s in text.splitlines() if s.strip()]
        if isinstance(rows, dict):
            rows = rows.get("items", [rows])
        if not isinstance(rows, list) or not rows:
            raise ValueError("Expected at least one card or URL")
        report = run(ROOT, rows, args.apply, args.lookup)
        print(json.dumps(report, indent=2), flush=True)
        if report["applied"]:
            import subprocess
            for script in (["enrich.py"] if args.lookup else []) + ["build_views.py"]:
                task = subprocess.run([sys.executable, str(ROOT/"scripts"/script)], stdout=sys.stderr)
                if task.returncode:
                    parser.error("Cards saved. Retry " + script + " before publishing.")
    except (OSError, ValueError) as error:
        parser.error(str(error))
