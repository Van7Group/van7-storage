# Maintaining the VAN7 catalog

[Browse the live directory](https://van7-moldova.com/labs/catalog/)

Use Python 3.10 or newer. Import, duplicate detection, view generation and tests use the standard library. Only the optional GitHub queries need an authenticated GitHub CLI (gh). No additional server or database is needed.

## Import

Run these commands in the repository root. Keep input and reports outside the repository.

    python scripts/import_tools.py ../links.txt --lookup > ../preview.json
    python scripts/import_tools.py ../cards.json
    python scripts/import_tools.py ../cards.json --apply --lookup
    python scripts/enrich.py
    python scripts/build_views.py
    python scripts/build_views.py --check
    python -m unittest discover -s tests

Input accepts UTF-8 URLs, one per line, a JSON array of URLs or cards, one card, or an object with an items array. Use - to read stdin. For existing batches, pass the batch items JSON directly. Preview makes no changes. With --lookup, new GitHub repository URLs can supply a suggested name and short description. Other domains are never crawled by the importer.

- ready contains complete, unmatched cards. Only these are appended by --apply. Check the applied count.
- draft contains missing fields. Complete the cards and pass that array back to the importer.
- duplicate means the primary address already matches an explicit link. Nothing is overwritten.
- review includes name or ID collisions, overlapping websites, renamed repositories, invalid data and known inactive repositories. Review these separately. A shared domain alone is insufficient.

Names are normalized for case, spacing and punctuation. URL comparison ignores common tracking parameters and default ports. Path case, meaningful query parameters and fragments are preserved. GitHub repository roots ignore case and a trailing .git. Individual files and issues remain distinct. No redirect crawler runs during import.

## Cards

Existing IDs and primary links are stable. Each card needs name, url (HTTP or HTTPS), cat (an existing category ID) and desc (English, one line, up to 200 ASCII characters for new entries). Supply id to reuse an assigned batch ID. Otherwise the importer derives one from the normalized URL.

Optional fields are omitted when unknown.

| Field | Meaning |
| --- | --- |
| github | HTTPS repository root when the main URL points elsewhere |
| website | Official website |
| aliases | Array of other confirmed HTTP or HTTPS addresses for this same tool |
| tags, platforms | Arrays of short labels |
| license | License identifier, preferably SPDX |
| free | free, oss or freemium as defined in the README |
| checked | YYYY-MM-DD of the last successful link check |

## Repository metadata

The lightweight website reads data.json. For GitHub metadata, look up the string form of a card ID in [catalog/github.json](../catalog/github.json) under items, then use that key in repos. Several pages can share one repository. Profiles and the GitHub homepage have no repository record.

The cache records the public canonical URL, star count, archive flag, last push time and, if available, license, primary language and homepage. Its checked date refers to the metadata request. It does not certify a working website. A status of unavailable means no public repository could be confirmed. Never infer a license or a free plan from public visibility.

After a successful append, --apply regenerates the views. With --lookup it also runs scripts/enrich.py first. For offline imports, run scripts/enrich.py when online. It groups up to 35 repositories per GitHub API query and reuses records for 30 days. Use --days 0 for a full refresh. Failed requests leave the previous cache in place. The --lookup preview does not publish metadata. Review the diff and run the normal release checks before publishing. None of these commands pushes a commit.
