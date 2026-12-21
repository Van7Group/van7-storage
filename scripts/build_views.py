#!/usr/bin/env python3
"""Regenerate README statistics, section views, free picks and INDEX from data.json.

data.json is the single source of truth. Keep the README markers intact.
Edit the surrounding prose by hand and regenerate the marked blocks with:

    python3 scripts/build_views.py            # write views
    python3 scripts/build_views.py --check    # fail if views are stale

Optional card fields are carried through to section JSON. See docs/catalog.md.
"""
from __future__ import annotations

import json
import re
import sys
import collections
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data.json"
CATALOG = ROOT / "catalog"
RAW_BASE = "https://raw.githubusercontent.com/Van7Group/van7-storage/main"

# Field order used inside section JSON items (data.json itself stays key-sorted).
ITEM_FIELDS = ("id", "name", "url", "desc", "cat", "free", "checked",
               "github", "website", "aliases", "tags", "license", "platforms")


def load() -> dict:
    return json.loads(DATA.read_text(encoding="utf-8"))


def eol_for(path: Path) -> str:
    """Line ending of an existing view, so regenerating never rewrites the whole file.

    The repository is mixed: data.json is CRLF, every generated view is LF.
    """
    if path.exists():
        head = path.read_bytes()[:4096]
        if b"\r\n" in head:
            return "\r\n"
    return "\n"


def to_bytes(text: str, path: Path) -> bytes:
    return text.replace("\n", eol_for(path)).encode("utf-8")


def sections(cats: list[dict]) -> list[dict]:
    """Root categories, alphabetical by display name (order used by INDEX and the md nav)."""
    return sorted((c for c in cats if not c.get("parentId")), key=lambda c: c["name"].lower())


def children(cats: list[dict], parent_id: str) -> list[dict]:
    """Direct subcategories of a category, alphabetical by display name."""
    return sorted((c for c in cats if c.get("parentId") == parent_id), key=lambda c: c["name"].lower())


def descendants(cats: list[dict], root_id: str) -> list[dict]:
    """Every category below a section, flattened, alphabetical by display name.

    The tree is two levels deep in practice (infra → infra_vps → infra_vps_mgmt …),
    but the walk is generic so a third level keeps working.
    """
    out: list[dict] = []
    queue = [root_id]
    while queue:
        for child in children(cats, queue.pop(0)):
            out.append(child)
            queue.append(child["id"])
    return sorted(out, key=lambda c: c["name"].lower())


def slug(name: str) -> str:
    """GitHub-style heading anchor."""
    s = name.lower()
    s = re.sub(r"[^\w\s-]", "", s, flags=re.UNICODE)
    return s.replace(" ", "-")


def item_view(item: dict) -> dict:
    out = {}
    for key in ITEM_FIELDS:
        if key in item:
            out[key] = item[key]
    for key in item:  # forward-compatible: never drop unknown fields
        if key not in out:
            out[key] = item[key]
    return out


def compact(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def rows_of(items: list[dict], cat_id: str) -> list[dict]:
    return sorted((it for it in items if it["cat"] == cat_id), key=lambda it: it["name"].lower())


def group_items(items: list[dict], root: dict, subs: list[dict], cats: list[dict]) -> list[tuple[str, list[dict]]]:
    """[(heading, items)] for the .md view — subsections by name, section root last as 'Other'.

    A subsection that has subcategories of its own is one heading holding all of
    their items, subcategory by subcategory (reverse name order, matching the
    .json view), each block sorted by name.
    """
    groups: list[tuple[str, list[dict]]] = []
    for sub in subs:
        kids = descendants(cats, sub["id"])
        rows = rows_of(items, sub["id"])
        for kid in reversed(kids):
            rows += rows_of(items, kid["id"])
        if rows:
            groups.append((sub["name"], rows))
    loose = rows_of(items, root["id"])
    if loose:
        groups.append(("Other", loose))
    return groups


def json_items(items: list[dict], root: dict, subs: list[dict], cats: list[dict]) -> list[dict]:
    """Item order of the .json view: section root first, then subsections in reverse name order.

    Kept byte-compatible with the views published before this script was committed,
    so regenerating does not reshuffle files consumers already diff.
    """
    ordered = rows_of(items, root["id"])
    for sub in reversed(subs):
        kids = descendants(cats, sub["id"])
        ordered += rows_of(items, sub["id"])
        for kid in reversed(kids):
            ordered += rows_of(items, kid["id"])
    return ordered


def section_json(root: dict, subs: list[dict], items: list[dict]) -> str:
    cats = [root] + subs
    lines = [
        "{",
        '"section": ' + json.dumps({"id": root["id"], "name": root["name"], "emoji": root["emoji"]}, ensure_ascii=False) + ",",
        '"cats": [' + ",".join(compact(c) for c in cats) + "],",
        '"items": [',
        ",\n".join(compact(item_view(it)) for it in items),
        "]",
        "}",
    ]
    return "\n".join(lines) + "\n"


def section_md(root: dict, all_roots: list[dict], groups: list[tuple[str, list[dict]]], total: int) -> str:
    nav = []
    for sec in all_roots:
        label = f"[{sec['emoji']} {sec['name']}]({sec['id']}.md)"
        if sec["id"] == root["id"]:
            label += " ←"
        nav.append(label)
    out = [
        f"# {root['emoji']} {root['name']}",
        "",
        "> GENERATED from data.json by scripts/build_views.py — do not edit by hand.",
        "",
        "[↑ README](../README.md) | " + " | ".join(nav),
        "",
        f"**Items in this section: {total}**",
        "",
        "## Contents",
    ]
    out += [f"- [{name}](#{slug(name)}) ({len(rows)})" for name, rows in groups]
    for name, rows in groups:
        out += ["", f"## {name}"]
        out += [f"- [{it['name']}]({it['url']}) - {it['desc']}" for it in rows]
        out.append("↑ [back to top](#)")
    return "\n".join(out) + "\n"


def free_views(data: dict, roots: list[dict]) -> dict[str, str]:
    """catalog/free.json + catalog/free.md — everything tagged by scripts/tag_free.py."""
    cats = {c["id"]: c for c in data["cats"]}
    root_of = {}
    for root in roots:
        root_of[root["id"]] = root["id"]
        for c in descendants(data["cats"], root["id"]):
            root_of[c["id"]] = root["id"]

    tagged = [it for it in data["items"] if it.get("free")]
    tagged.sort(key=lambda it: it["name"].lower())
    counts = collections.Counter(it["free"] for it in tagged)

    payload = {
        "generated_by": "scripts/build_views.py",
        "source": "data.json",
        "count": len(tagged),
        "by_tag": {tag: counts.get(tag, 0) for tag in ("free", "oss", "freemium")},
        "items": [item_view(it) for it in tagged],
    }
    files = {"catalog/free.json": json.dumps(payload, ensure_ascii=False, indent=1) + "\n"}

    md = [
        "# 🆓 Free and open-source picks",
        "",
        "> GENERATED from data.json by scripts/build_views.py — do not edit by hand.",
        "",
        "[↑ README](../README.md) | [INDEX](INDEX.json)",
        "",
        "Every entry here carries a `free` tag that `scripts/tag_free.py` derived from the entry's own",
        "description: `oss` (open source, open weights or self-hostable), `free` (usable with no key,",
        "account or card) or `freemium` (a free tier exists next to paid plans). Entries without a tag",
        "are not listed — the catalog does not know their price, and guessing would be worse than saying so.",
        "",
        f"**Items: {len(tagged)}** — free {counts.get('free', 0)} · oss {counts.get('oss', 0)} · freemium {counts.get('freemium', 0)}",
    ]
    for root in roots:
        rows = [it for it in tagged if root_of.get(it["cat"]) == root["id"]]
        if not rows:
            continue
        md += ["", f"## {root['emoji']} {root['name']} ({len(rows)})"]
        md += [f"- [{it['name']}]({it['url']}) `{it['free']}` - {it['desc']}" for it in rows]
        md.append("↑ [back to top](#)")
    files["catalog/free.md"] = "\n".join(md) + "\n"
    return files


ABOUT = {
    "ai": "AI models, agents, APIs, MCP servers and agentic toolkits.",
    "auto": "Automation, browsers, self-hosted tools and scraping.",
    "biz": "Business, crypto, payments, trading, marketing and jobs.",
    "chat": "Messengers, clients, mailing, bots and temporary email.",
    "design": "3D, animations, fonts, icons, maps and UI tools.",
    "dev": "Development tools, APIs, editors, package managers and terminals.",
    "devices": "Android, emulators, operating systems and VMs.",
    "games": "Game claimers, libraries, mods and servers.",
    "hack": "Security, penetration testing and defensive tools.",
    "infra": "Cloud, databases, hosting, monitoring and VPS tools.",
    "edu": "Knowledge, courses, research, libraries and collections.",
    "life": "Moldova, sports and travel tools.",
    "media": "Images, OCR, video editing, compression and downloads.",
    "net": "Networks, hardware monitoring, remote access and Wi-Fi tools.",
    "osint": "Open-source intelligence and reconnaissance tools.",
    "win": "Windows activators, cleanup and tuning tools.",
}


def readme(data: dict, index: list[dict], template: str) -> str:
    """Keep hand-written documentation and regenerate only marked portions."""
    items = data["items"]
    n, categories = len(items), len(data["cats"])
    summary = (
        f"Public catalog of **{n:,} tools** across **{categories:,} categories** for AI agents and automation.\n\n"
        f"![Items](https://img.shields.io/badge/items-{n}-blue) "
        f"![Categories](https://img.shields.io/badge/categories-{categories}-green) "
        "![No login](https://img.shields.io/badge/no%20login-needed-brightgreen) "
        "![AI-readable](https://img.shields.io/badge/AI--readable-JSON-blue)"
    )
    table = ["| Section | About | Items | Subsections | Human page | Machine file |",
             "|---|---|---:|---:|---|---|"]
    links = []
    for sec in index:
        md, machine = sec["md"], sec["json"]
        table.append(
            f"| {sec['emoji']} [{sec['name']}]({md}) | {ABOUT.get(sec['id'], '')} "
            f"| {sec['count']} | {len(sec['subsections'])} | [{md}]({md}) | [{machine}]({machine}) |"
        )
        for sub in sec["subsections"]:
            if sub["count"]:
                label = f"[{sub['name']} / {sec['name']}]({md}#{slug(sub['name'])}) ({sub['count']})"
                links.append((sub["count"], label))
    links.sort(key=lambda pair: -pair[0])
    counts = collections.Counter(it["free"] for it in items if it.get("free"))
    pricing = (
        f"[{sum(counts.values()):,} entries](catalog/free.md) have a tag based on their description.\n\n"
        f"- `free` ({counts['free']:,}) requires no key, account or payment card.\n"
        f"- `oss` ({counts['oss']:,}) covers open source, open weights and self-hosted tools.\n"
        f"- `freemium` ({counts['freemium']:,}) offers a free tier alongside paid plans.\n\n"
        "An untagged entry has no recorded pricing information."
    )
    # Match the website's order. IDs vary in format and are not timestamps.
    recent = [f"- [{it['name']}]({it['url']}) - {it['desc']}" for it in reversed(items[-15:])]
    blocks = {"summary": summary, "sections": "\n".join(table), "pricing": pricing,
              "top": " · ".join(label for _, label in links[:12]), "recent": "\n".join(recent)}
    for key, content in blocks.items():
        start, end = f"<!-- generated:{key} -->", f"<!-- end:{key} -->"
        if template.count(start) != 1 or template.count(end) != 1 or template.index(start) >= template.index(end):
            raise ValueError(f"Missing or invalid README markers for {key}")
        template = template.split(start)[0] + start + "\n" + content + "\n" + end + template.split(end)[1]
    return template


def build(data: dict) -> dict[str, str]:
    cats, items = data["cats"], data["items"]
    roots = sections(cats)
    category_counts = collections.Counter(it["cat"] for it in items)
    files: dict[str, str] = {}
    index_sections = []

    for root in roots:
        subs = children(cats, root["id"])
        deep = descendants(cats, root["id"])
        ids = {root["id"]} | {c["id"] for c in deep}
        sec_items = [it for it in items if it["cat"] in ids]
        groups = group_items(sec_items, root, subs, cats)

        files[f"catalog/{root['id']}.json"] = section_json(root, deep, json_items(sec_items, root, subs, cats))
        files[f"catalog/{root['id']}.md"] = section_md(root, roots, groups, len(sec_items))

        index_sections.append({
            "id": root["id"],
            "name": root["name"],
            "emoji": root["emoji"],
            "count": len(sec_items),
            "subsections": [
                {
                    "id": s["id"],
                    "name": s["name"],
                    "count": category_counts[s["id"]] + sum(
                        category_counts[c["id"]] for c in descendants(cats, s["id"])
                    ),
                }
                for s in subs
            ],
            "json": f"catalog/{root['id']}.json",
            "md": f"catalog/{root['id']}.md",
            "raw": f"{RAW_BASE}/catalog/{root['id']}.json",
        })

    files["catalog/INDEX.json"] = json.dumps({
        "generated_by": "scripts/build_views.py",
        "source": "data.json",
        "items_total": len(items),
        "categories_total": len(cats),
        "sections": index_sections,
    }, ensure_ascii=False, indent=1) + "\n"
    files.update(free_views(data, roots))
    files["README.md"] = readme(data, index_sections, (ROOT / "README.md").read_text(encoding="utf-8"))
    return files


def main() -> int:
    check = "--check" in sys.argv[1:]
    files = build(load())
    stale = []
    for rel, text in files.items():
        path = ROOT / rel
        wanted = to_bytes(text, path)
        current = path.read_bytes() if path.exists() else None
        if current == wanted:
            continue
        stale.append(rel)
        if not check:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(wanted)
    if check:
        if stale:
            print("stale views: " + ", ".join(sorted(stale)))
            return 1
        print(f"views up to date ({len(files)} files)")
        return 0
    print(f"wrote {len(files) - len(stale)} files, {len(stale)} changed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
