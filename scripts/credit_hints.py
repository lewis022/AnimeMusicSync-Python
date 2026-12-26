"""Hints for human review only. Never use relaxed keys to merge or write."""
import re
import unicodedata
from contracts import norm


def title_key(text):
    return norm(text) or "".join(unicodedata.normalize("NFKC", text).split())


def hints(title, artist):
    text = unicodedata.normalize("NFKC", title).strip()
    flags = []
    if re.search(r"(?i)\b(?:inst\.?|instrumental|off[ -]vocal)\b|カラオケ", text):
        flags.append("伴奏")
    if re.search(r"(?i)(?<![a-z])(?:tv|anime)[ .-]*(?:size|edit|ver|サイズ)|\bshort ver", text):
        flags.append("短版")
    if re.search(r"挿入歌|劇中歌", text):
        flags.append("用途冲突待查")
    if re.search(r"(?i)[(\[]\s*(?:live|cover|remix|acoustic|english ver)\b", text):
        flags.append("异版")
    base = text
    # Quoted drama + quoted song. Do not drop an arbitrary subtitle or cast.
    if re.match(r"(?i)^(?:TV|テレビ)アニメ", text):
        titles = re.findall("[「『]([^」』]+)[」』]", text)
        if len(titles) >= 2:
            base = titles[-1]
    base = re.sub(r"(?i)\s*\((?:TVアニメ|[『「]).*(?:テーマ|主題歌)\)$", "", base)
    if not flags:
        base = re.sub(r"(?i)\s*\((?:feat\.|with)\s+[^()]+\)$", "", base)
        base = re.sub(r"(?i)\s+feat\.\s+[^()]+$", "", base)
    # Bilingual display suffixes are leads only. Keep live/remix markers.
    if not flags:
        suffix = re.fullmatch(r"(.+?)\s+-\s+([A-Za-z][A-Za-z .!?']*)", base)
        if (suffix and re.search("[ぁ-龯]",suffix[1]) and
                not re.search(r"(?i)\b(live|cover|ver|version|mix|remix|instrumental|edit|acoustic|karaoke|demo|remaster(?:ed)?)\b",suffix[2])):
            base = suffix[1]
    name = re.sub(r"(?i)\(\s*cv\s*[:.]?\s*", "(", unicodedata.normalize("NFKC", artist))
    return title_key(base or text), norm(name), flags


def evidence(title, artist, other, performer):
    """Return the strength of a *lead*, never a catalog decision."""
    key, name, flags = hints(title, artist)
    candidate, credit, other_flags = hints(other, performer)
    if not key or key != candidate:
        return None
    return dict(exact_title=title_key(title) == title_key(other),
                artist_agrees=bool(name and name == credit),
                flags=sorted(set(flags+other_flags)))
