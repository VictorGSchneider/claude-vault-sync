"""Metadados que o comando de ligação acrescenta às notas e que o sync deve preservar.

Funciona com qualquer nota Markdown: cria o front matter se faltar, aceita `tags:` em lista, inline ou texto
e deixa intactas as demais propriedades.
"""
import re

from .render import slugify

START = "<!-- vault-link:start -->"
END = "<!-- vault-link:end -->"
_FM = re.compile(r"\A---\n(.*?)\n---(?:\n|\Z)", re.S)
_ITEM = re.compile(r"^\s*-(?:\s+|$)")


def read_meta(text: str, prop_tema: str = "tema", prop_palavras: str = "palavras-chave") -> tuple[str | None, list[str]]:
    m = _FM.match(text)
    if not m:
        return None, []
    fm = m.group(1)
    t = re.search(rf"^{re.escape(prop_tema)}: (.+)$", fm, re.M)
    k = re.search(rf"^{re.escape(prop_palavras)}: \[(.*)\]$", fm, re.M)
    kws = [x.strip() for x in k.group(1).split(",") if x.strip()] if k else []
    return (t.group(1).strip() if t else None), kws


def _clean_keywords(kws: list[str]) -> list[str]:
    out: list[str] = []
    for k in kws:
        s = slugify(k)
        if s != "sem-titulo" and s not in out:
            out.append(s)
    return out


def _tag_items(inline: str) -> list[str]:
    v = inline.strip().strip("[]")
    parts = v.split(",") if "," in v else v.split()
    return [p.strip().strip("'\"").lstrip("#") for p in parts if p.strip().strip("'\"").lstrip("#")]


def set_meta(text: str, tema: str | None = None, kws: list[str] | None = None, *, prop_tema: str = "tema",
             prop_palavras: str = "palavras-chave", tag_tema: str = "tema", tag_palavra: str = "kw") -> str:
    m = _FM.match(text)
    cur_t, cur_k = read_meta(text, prop_tema, prop_palavras)
    tema = tema or cur_t
    kws = _clean_keywords(cur_k if kws is None else kws)
    if not tema and not kws:
        return text
    own_tags = ([f"{tag_tema}/{tema}"] if tema else []) + [f"{tag_palavra}/{k}" for k in kws]
    head = ([f"{prop_tema}: {tema}"] if tema else []) + ([f"{prop_palavras}: [{', '.join(kws)}]"] if kws else [])
    lines = m.group(1).split("\n") if m else []
    rest = text[m.end():] if m else text
    out: list[str] = []
    placed = False
    i = 0
    while i < len(lines):
        ln = lines[i]
        if ln.startswith((f"{prop_tema}: ", f"{prop_palavras}: ")):
            i += 1
            continue
        tm = re.match(r"^tags:\s*(.*)$", ln)
        if tm and not placed:
            items = _tag_items(tm.group(1)) if tm.group(1).strip() else []
            i += 1
            while i < len(lines) and _ITEM.match(lines[i]):
                items += _tag_items(re.sub(r"^\s*-\s*", "", lines[i]))
                i += 1
            keep = [t for t in items if not t.startswith((f"{tag_tema}/", f"{tag_palavra}/"))]
            out += ["tags:"] + [f"  - {t}" for t in own_tags + keep]
            placed = True
            continue
        out.append(ln)
        i += 1
    if not placed and own_tags:
        out = ["tags:", *[f"  - {t}" for t in own_tags], *out]
    return "---\n" + "\n".join(head + out) + "\n---\n" + rest


def has_title(text: str) -> bool:
    """Tem título se o front matter traz `title:` ou se a primeira linha do corpo é `# …`."""
    m = _FM.match(text)
    if m and re.search(r"^title:\s*\S", m.group(1), re.M):
        return True
    body = text[m.end():] if m else text
    first = next((ln for ln in body.split("\n") if ln.strip()), "")
    return bool(re.match(r"^# \S", first))


def ensure_title(text: str, titulo: str) -> str:
    if has_title(text) or not titulo.strip():
        return text
    m = _FM.match(text)
    cut = m.end() if m else 0
    return text[:cut] + f"# {titulo.strip()}\n\n" + text[cut:]


def get_block(text: str) -> str:
    a, b = text.find(START), text.find(END)
    return text[a : b + len(END)] if 0 <= a < b else ""


def keep_meta(old: str, new: str) -> str:
    """Reaplica em `new` (nota regerada) o tema, as palavras-chave e o bloco de links que `old` tinha."""
    t, k = read_meta(old)
    out = set_meta(new, t, k) if (t or k) else new
    block = get_block(old)
    if block and START not in out:
        out = out.rstrip("\n") + "\n\n" + block + "\n"
    return out
