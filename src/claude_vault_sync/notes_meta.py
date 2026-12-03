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


def _unquote(v: str) -> str:
    return v.strip().strip("'\"")


def read_meta(text: str, prop_tema: str = "tema", prop_palavras: str = "palavras-chave") -> tuple[str | None, list[str]]:
    m = _FM.match(text)
    if not m:
        return None, []
    lines = m.group(1).split("\n")
    t = re.search(rf"^{re.escape(prop_tema)}: (.+)$", m.group(1), re.M)
    kws: list[str] = []
    for i, ln in enumerate(lines):
        if ln.startswith(prop_palavras + ":"):
            value = ln[len(prop_palavras) + 1:].strip()
            if value:  # em linha: [a, b] ou a, b
                kws = [_unquote(x) for x in value.strip("[]").split(",") if _unquote(x)]
            else:      # em lista (o Obsidian reescreve assim)
                for nxt in lines[i + 1:]:
                    if not _ITEM.match(nxt):
                        break
                    kws.append(_unquote(re.sub(r"^\s*-\s*", "", nxt)))
            break
    return (_unquote(t.group(1)) if t else None), [k for k in kws if k]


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
        if ln.startswith(f"{prop_tema}: "):
            i += 1
            continue
        if ln.startswith(prop_palavras + ":"):  # em linha ou em lista de várias linhas
            i += 1
            while i < len(lines) and _ITEM.match(lines[i]):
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


def _split_fm(text: str) -> tuple[list[str], str, bool]:
    m = _FM.match(text)
    return (m.group(1).split("\n"), text[m.end():], True) if m else ([], text, False)


def _join_fm(lines: list[str], rest: str) -> str:
    return "---\n" + "\n".join(lines) + "\n---\n" + rest


def set_props(text: str, props: dict[str, str]) -> str:
    """Grava propriedades escalares simples (`chave: valor`) no front matter, criando-o se faltar."""
    if not props:
        return text
    lines, rest, _ = _split_fm(text)
    for key, val in props.items():
        new = f"{key}: {val}"
        i = next((n for n, ln in enumerate(lines) if ln.startswith(f"{key}: ")), None)
        if i is None:
            lines.append(new)
        else:
            lines[i] = new
    return _join_fm(lines, rest)


def read_related(text: str, prop: str = "relacionadas") -> list[str]:
    lines, _, has = _split_fm(text)
    if not has or prop + ":" not in lines:
        return []
    out = []
    for ln in lines[lines.index(prop + ":") + 1:]:
        if not _ITEM.match(ln):
            break
        out.append(re.sub(r"^\s*-\s*", "", ln).strip().strip("\"'"))
    return out


def set_related(text: str, links: list[str] | None, prop: str = "relacionadas") -> str:
    """Grava a lista de links como propriedade (um `[[wikilink]]` por item); lista vazia remove a propriedade."""
    lines, rest, has = _split_fm(text)
    if not has and not links:
        return text
    kept, i = [], 0
    while i < len(lines):
        if lines[i] == prop + ":":
            i += 1
            while i < len(lines) and _ITEM.match(lines[i]):
                i += 1
            continue
        kept.append(lines[i])
        i += 1
    if links:
        block = [prop + ":"] + [f'  - "{lk}"' for lk in links]
        at = kept.index("tags:") if "tags:" in kept else len(kept)
        kept[at:at] = block
    return _join_fm(kept, rest)


def drop_block(text: str, block: str) -> str:
    """Remove o bloco entre marcas (e a linha em branco que o separava do resto)."""
    a = text.index(block)
    after = text[a + len(block):].strip("\n")
    return text[:a].rstrip("\n") + "\n" + (f"\n{after}\n" if after else "")


_START_LINE = re.compile(rf"^{re.escape(START)}[ \t]*$", re.M)
_END_LINE = re.compile(rf"^{re.escape(END)}[ \t]*$", re.M)


def get_block(text: str) -> str:
    """O bloco gerenciado: só vale com cada marcador sozinho na sua linha (conversas podem citar os marcadores)."""
    a = _START_LINE.search(text)
    b = _END_LINE.search(text, a.end()) if a else None
    return text[a.start() : b.end()] if a and b else ""


def keep_meta(old: str, new: str) -> str:
    """Reaplica em `new` (nota regerada) o tema, as palavras-chave e o bloco de links que `old` tinha."""
    t, k = read_meta(old)
    out = set_meta(new, t, k) if (t or k) else new
    block = get_block(old)
    if block and not get_block(out):
        out = out.rstrip("\n") + "\n\n" + block + "\n"
    related = read_related(old)
    if related and not read_related(out):
        out = set_related(out, related)
    return out
