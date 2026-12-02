"""Metadados que o usuário (ou o comando /ligar-conversas) acrescenta às notas e que o sync deve preservar."""
import re

from .render import slugify

START = "<!-- vault-link:start -->"
END = "<!-- vault-link:end -->"
_FM = re.compile(r"\A---\n(.*?)\n---\n", re.S)
_OWN = ("tema: ", "palavras-chave: ")
_OWN_TAGS = ("  - tema/", "  - kw/")


def read_meta(text: str) -> tuple[str | None, list[str]]:
    m = _FM.match(text)
    if not m:
        return None, []
    fm = m.group(1)
    t = re.search(r"^tema: (.+)$", fm, re.M)
    k = re.search(r"^palavras-chave: \[(.*)\]$", fm, re.M)
    kws = [x.strip() for x in k.group(1).split(",") if x.strip()] if k else []
    return (t.group(1).strip() if t else None), kws


def _clean_keywords(kws: list[str]) -> list[str]:
    out: list[str] = []
    for k in kws:
        s = slugify(k)
        if s != "sem-titulo" and s not in out:
            out.append(s)
    return out


def set_meta(text: str, tema: str | None = None, kws: list[str] | None = None) -> str:
    m = _FM.match(text)
    if not m:
        return text
    cur_t, cur_k = read_meta(text)
    tema = tema or cur_t
    kws = _clean_keywords(cur_k if kws is None else kws)
    lines = [ln for ln in m.group(1).split("\n") if not ln.startswith(_OWN + _OWN_TAGS)]
    head = ([f"tema: {tema}"] if tema else []) + ([f"palavras-chave: [{', '.join(kws)}]"] if kws else [])
    tags = ([f"  - tema/{tema}"] if tema else []) + [f"  - kw/{k}" for k in kws]
    if "tags:" in lines:
        i = lines.index("tags:") + 1
        lines[i:i] = tags
    else:
        lines = ["tags:", *tags, *lines] if tags else lines
    return "---\n" + "\n".join(head + lines) + "\n---\n" + text[m.end():]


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
