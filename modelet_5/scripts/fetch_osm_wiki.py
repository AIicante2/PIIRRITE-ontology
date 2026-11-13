"""Instantané des définitions du wiki OpenStreetMap utiles au vocabulaire du modelet 5.

À lancer rarement, à la main : c'est le SEUL script du modelet qui accède au réseau. Il interroge l'API publique du
wiki OSM (lecture seule) pour les pages Key:<clé> et Tag:<clé>=<valeur> (et leurs versions FR:) des clés et
étiquettes présentes sur le campus, extrait le paramètre « description » des modèles KeyDescription /
ValueDescription, et fige le tout dans scripts/data/vocabulary/osm_wiki.json avec la révision de chaque page.
`creation.py` lit ensuite ce fichier, hors ligne.

Licence : le contenu du wiki OSM est diffusé sous CC BY-SA 2.0 (© contributeurs du wiki OpenStreetMap) ; les
définitions sont reprises avec attribution (lien vers la page et sa révision), le balisage wiki étant retiré.

Usage, depuis la racine du dépôt :
  python -m modelet_5.scripts.fetch_osm_wiki
"""
from __future__ import annotations

import json
import re
import time
from datetime import datetime, timezone

import requests

from .creation import VOCAB, campus_tags, read_csv

API = 'https://wiki.openstreetmap.org/w/api.php'
HEADERS = {'User-Agent': 'PIIRRITE-vocabulary-snapshot/1.0 (research ontology build; python-requests)'}
OUT = VOCAB / 'osm_wiki.json'
BATCH = 50
PAUSE_S = 1.0


def clean_wikitext(s: str) -> str:
    """Retire le balisage wiki d'un texte (repris de l'ancien creation.py)."""
    if not s:
        return ''
    s = re.sub(r'<!--.*?-->', ' ', s, flags=re.DOTALL)
    s = re.sub(r'<ref[^>/]*/\s*>', ' ', s, flags=re.IGNORECASE)
    s = re.sub(r'<ref[^>]*>.*?</ref>', ' ', s, flags=re.IGNORECASE | re.DOTALL)
    s = re.sub(r'\{\{\s*(?:Tag|Key)\s*\|\s*([^|}]+)\s*\|\s*([^|}]+)\s*\}\}', r'\1=\2', s, flags=re.IGNORECASE)
    s = re.sub(r'\{\{\s*(?:Tag|Key)\s*\|\s*([^|}]+)\s*\}\}', r'\1', s, flags=re.IGNORECASE)
    s = re.sub(r'\{\{[^{}]*\}\}', ' ', s)
    s = re.sub(r'\[(https?://[^\s\]]+)\s+([^\]]+)\]', r'\2', s)
    s = re.sub(r'\[(https?://[^\s\]]+)\]', '', s)
    s = re.sub(r'\[\[([^|\]]+)\|([^\]]+)\]\]', r'\2', s)
    s = re.sub(r'\[\[([^\]]+)\]\]', r'\1', s)
    s = s.replace("'''", '').replace("''", '')
    s = re.sub(r'</?[^>]+>', ' ', s)
    return re.sub(r'\s+', ' ', s).strip()


def template_block(wikitext: str) -> str:
    """Bloc du modèle KeyDescription / ValueDescription (modèles imbriqués compris)."""
    m = re.search(r'\{\{\s*(?:KeyDescription|ValueDescription)\b', wikitext, flags=re.IGNORECASE)
    if not m:
        return ''
    depth, i = 0, m.start()
    while i < len(wikitext) - 1:
        two = wikitext[i:i + 2]
        if two == '{{':
            depth += 1
            i += 2
        elif two == '}}':
            depth -= 1
            i += 2
            if depth == 0:
                return wikitext[m.start():i]
        else:
            i += 1
    return wikitext[m.start():]


def description(block: str) -> str:
    """Paramètre « description » d'un bloc de modèle, jusqu'au paramètre suivant (même sur la même ligne)."""
    p = re.search(r'\|\s*description\s*=\s*(.*?)(?=\|\s*[A-Za-z0-9_:-]+\s*=|\}\}\s*\Z|\Z)', block,
                  flags=re.IGNORECASE | re.DOTALL)
    d = clean_wikitext(p.group(1)) if p else ''
    return d if len(re.findall(r'[^\W\d_]', d)) >= 3 else ''   # écarte les « … », « ? » et pages vides


def wanted_titles() -> list[str]:
    tags = campus_tags()
    keys = set(tags) | {r['key'] for r in read_csv('properties.csv') if r['source'] == 'osm'}
    pairs = {r['tag'] for r in read_csv('kinds.csv') if '=' in r['tag']}
    pairs |= {f"{r['key']}={r['value']}" for r in read_csv('values.csv') if r['key'] in keys}
    titles = []
    for k in sorted(keys):
        titles += [f'Key:{k}', f'FR:Key:{k}']
    for t in sorted(pairs):
        titles += [f'Tag:{t}', f'FR:Tag:{t}']
    return titles


def fetch(titles: list[str]) -> dict[str, dict]:
    session = requests.Session()
    session.headers.update(HEADERS)
    pages: dict[str, dict] = {}
    for i in range(0, len(titles), BATCH):
        chunk = titles[i:i + BATCH]
        r = session.get(API, params={
            'action': 'query', 'prop': 'revisions', 'rvprop': 'content|ids|timestamp', 'rvslots': 'main',
            'formatversion': 2, 'format': 'json', 'redirects': 1, 'titles': '|'.join(chunk)}, timeout=30)
        r.raise_for_status()
        q = r.json().get('query', {})
        # titre demandé -> titre final (normalisation puis redirection)
        final = {t: t for t in chunk}
        norm = {n['from']: n['to'] for n in q.get('normalized', [])}
        redir = {n['from']: n['to'] for n in q.get('redirects', [])}
        for t in chunk:
            x = norm.get(t, t)
            final[t] = redir.get(x, x)
        by_title = {p['title']: p for p in q.get('pages', [])}
        for t in chunk:
            p = by_title.get(final[t], {})
            revs = p.get('revisions') or []
            if 'missing' in p or not revs:
                continue
            content = revs[0].get('slots', {}).get('main', {}).get('content', '')
            block = template_block(content)
            if block:
                pages[t] = {'page': final[t], 'revid': revs[0].get('revid'), 'timestamp': revs[0].get('timestamp'),
                            'template': block, 'description': description(block)}
        print(f'{min(i + BATCH, len(titles))}/{len(titles)} pages demandées, {len(pages)} définitions trouvées')
        time.sleep(PAUSE_S)
    return pages


def main() -> None:
    titles = wanted_titles()
    pages = fetch(titles)
    OUT.write_text(json.dumps({
        'source': 'https://wiki.openstreetmap.org',
        'license': 'https://creativecommons.org/licenses/by-sa/2.0/',
        'attribution': '© OpenStreetMap wiki contributors',
        'retrieved_at': datetime.now(timezone.utc).isoformat(timespec='seconds'),
        'requested': len(titles),
        'pages': pages,
    }, ensure_ascii=False, indent=1), encoding='utf-8')
    print(f'{len(pages)} définitions figées dans {OUT.name}')


if __name__ == '__main__':
    main()
