"""Shared seasonal rules without network, credentials or platform imports."""
from datetime import date
import re

from credit_hints import title_key


def merge_sources(primary, supplement):
    if not primary:
        raise ValueError("Oto Atlas missing")
    merged = {}
    for source, rows in (("atlas", primary), ("ranking", supplement)):
        for row in rows:
            key = tuple(title_key(row[k]) for k in ("anime_title_ja", "role", "title", "artist")) + (row["sequence"],)
            if key not in merged:
                merged[key] = dict(row, origin=source, candidate=None, sources=list(row["sources"]))
            else:
                target = merged[key]
                target["sources"] = list(dict.fromkeys(target["sources"] + row["sources"]))
    return list(merged.values())


def credit_names(credit):
    m=re.match(r'^(?:\d+:\s*)?"([^"]+)" by ',credit)
    if not m:return []
    names=[m[1]]
    alias=re.fullmatch(r'(.+?) \(([^()]+)\)',m[1])
    if alias and re.search('[ぁ-龯]',alias[2]):names.extend(alias.groups())
    return names


def usage(credit,aired):
    m=re.search(r'\(eps? ([0-9 ,\-]+)\)',credit)
    if not m or not aired:return 'unknown'
    intervals=[]
    for x in m[1].split(','):
        if not re.fullmatch(r'\s*\d+(?:-\d+)?\s*',x):return 'unknown'
        pair=list(map(int,x.split('-')))
        intervals.append((pair[0],pair[-1]))
    return 'overlap' if any(a<=e<=b for a,b in intervals for e in aired) else 'outside'


def route(x,m,current):
    # Duration and episode count are screening heuristics, not proof of continuity.
    if 'two_cour_owner' in x:
        owner=x['two_cour_owner']
        if owner is None:return 'normal'
    else:
        try:
            start,end=[date(**x[k]) for k in ('startDate','endDate')]
        except (TypeError,ValueError,KeyError):
            return 'review' if 18<=((m or {}).get('episodes') or 0)<=30 else 'normal'
        if not 125<=(end-start).days<=205:return 'normal'
        if not m or not m.get('seasonYear') or not m.get('season') or not 18<=(m.get('episodes') or 0)<=30:return 'review'
        owner=f"{m['seasonYear']}-{m['season'].lower()}"
    return 'full' if owner==current else 'defer:'+owner



def episode_credit(credit, aired):
    """Use explicit in-quarter episode credits only. Keep complex cast lists unresolved."""
    if usage(credit, aired) != "overlap":
        return None
    match = re.fullmatch(r'(?:([0-9]+):\s*)?"([^"]+)" by (.+?) \(eps? [0-9 ,\-]+\)', credit)
    if not match:
        return None
    artist = match[3]
    alias = re.fullmatch(r"[^()]+ \(([^()]+)\)", artist)
    if alias and re.search("[ぁ-龯]", alias[1]) and not re.search("(?i)cv[:.]", alias[1]):
        artist = alias[1]
    if re.search(r"(?i)\b(?:feat|cv|ft)\b|[()]", artist):
        return None
    title = credit_names(credit)[-1]
    if not title or not artist or not int(match[1] or 1):
        return None
    return dict(title=title, artist=artist, sequence=int(match[1] or 1))
