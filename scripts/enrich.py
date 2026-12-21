#!/usr/bin/env python3
"""Cache public GitHub metadata. Python stdlib + an authenticated GitHub CLI."""
import argparse
import datetime as dt
import json
import os
import re
import subprocess
import time
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'catalog/github.json'
FIELDS = 'url isPrivate isArchived stargazerCount pushedAt homepageUrl licenseInfo{spdxId} primaryLanguage{name}'


def slug(url):
    match = re.match(r'https?://(?:www\.)?github\.com/([a-z0-9-]+)/([a-z0-9_.-]+)(?:[/?#]|$)', url, re.I)
    if not match or match[1].lower() in {'orgs','topics','users','marketplace','features','collections','settings'}:
        return None
    repo = match[2].lower().removesuffix('.git')
    if repo.strip('.'):
        return match[1].lower() + '/' + repo


def fetch(keys, drafts=False):
    # Only validated slugs are interpolated. CLI credentials stay with gh.
    fields = FIELDS + (' description name' if drafts else '')
    parts = []
    for n, key in enumerate(keys):
        if not re.fullmatch(r'[a-z0-9-]+/[a-z0-9_.-]+',key):
            raise ValueError('Invalid repository')
        owner, repo = key.split('/')
        parts.append(f'r{n}:repository(owner:"{owner}",name:"{repo}"){{{fields}}}')
    query = 'query {' + ' '.join(parts) + '}'
    for attempt in range(3):
        p = subprocess.run(['gh','api','graphql','--input','-'], input=json.dumps({'query':query}),
                           capture_output=True, text=True, timeout=60)
        try:
            body = json.loads(p.stdout)
            errors = body.get('errors', [])
            if body.get('data') and all(e.get('type')=='NOT_FOUND' for e in errors):
                return [body['data'][f'r{i}'] for i in range(len(keys))]
        except (ValueError, KeyError):
            pass
        if 'rate limit' in p.stderr.lower():
            break
        if attempt < 2:
            time.sleep(3 * (attempt+1))
    raise SystemExit('GitHub request failed. Check gh login and API quota. Previous cache retained.')


def record(row, today):
    if not row or row['isPrivate']:
        return {'checked':today,'status':'unavailable'}
    info = dict(checked=today, url=row['url'], stars=row['stargazerCount'],
                archived=row['isArchived'], pushed=row['pushedAt'])
    license_id = (row['licenseInfo'] or {}).get('spdxId')
    if license_id and license_id != 'NOASSERTION':
        info['license'] = license_id
    if row['primaryLanguage']:
        info['language'] = row['primaryLanguage']['name']
    home = (row.get('homepageUrl') or '').strip()
    try:
        parsed = urlsplit(home)
        if (parsed.scheme in ('https','http') and parsed.hostname and parsed.username is None
                and not parsed.query and not re.search(r'[\s<>\\]',home)):
            info['homepage'] = home
    except ValueError:
        pass
    return info


def lookup(urls, cache):
    """Resolve only unknown public GitHub links for the import preview."""
    keys = sorted({key for url in urls if isinstance(url,str) and (key := slug(url)) and key not in cache})
    for offset in range(0,len(keys),35):
        group = keys[offset:offset+35]
        for key, row in zip(group, fetch(group, drafts=True)):
            info = record(row,dt.date.today().isoformat())
            if 'url' in info:
                info.update(name=row['name'],description=row['description'])
            cache[key] = info
        if offset+len(group)<len(keys):
            time.sleep(1)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--days', type=int, default=30, help='Refresh after N days (0 forces refresh)')
    days = parser.parse_args().days
    items = json.loads((ROOT/'data.json').read_text(encoding='utf8'))['items']
    refs = {}
    for item in items:
        key = slug(item.get('github') or item['url'])
        if key:
            refs[str(item['id'])] = key
    cache = json.loads(OUT.read_text(encoding='utf8'))['repos'] if OUT.exists() else {}
    today = dt.date.today()
    cutoff = (today - dt.timedelta(days=days)).isoformat()
    keys = sorted(set(refs.values()))
    todo = [k for k in keys if cache.get(k,{}).get('checked','') <= cutoff]
    for offset in range(0,len(todo),35):
        group = todo[offset:offset+35]
        for key,row in zip(group,fetch(group)):
            cache[key] = record(row,today.isoformat())
        print('Fetched',offset+len(group),'of',len(todo),flush=True)
        if offset+len(group)<len(todo):
            time.sleep(1)
    result = {'items':refs,'repos':{k:cache[k] for k in keys}}
    payload = (json.dumps(result,ensure_ascii=False,sort_keys=True,indent=1)+'\n').encode()
    if not OUT.exists() or OUT.read_bytes()!=payload:
        tmp = OUT.with_suffix('.json.tmp')
        tmp.write_bytes(payload)
        os.replace(tmp,OUT)
    print(len(refs),'links,',len(keys),'repositories,',sum('url' not in cache[k] for k in keys),'unavailable')


if __name__=='__main__':
    main()
