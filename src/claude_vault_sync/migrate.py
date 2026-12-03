"""Migra notas para o formato atual: propriedades no front matter, horário local e nomes com a data local."""
import json
import re
import tarfile
import time
from pathlib import Path

from .notes_meta import drop_block, get_block, set_props, set_related
from .render import local_iso
from .sync import INDEX_NAME, _atomic_write, _notes, regroup_index

_OLD = re.compile(
    r"\A(?P<fm>---\n.*?\n---\n)(?P<h1># [^\n]*\n\n)"
    r"- \*\*Criada:\*\* (?P<c>\S+)\n- \*\*Atualizada:\*\* (?P<u>\S+)\n- \*\*UUID:\*\* (?P<id>\S+)\n\n",
    re.S,
)
_SUB = re.compile(r"^<sub>(\d{4}-\d\d-\d\dT[\d:.]+Z)</sub>$", re.M)
_CRIADA = re.compile(r"^criada: (\d{4})-(\d\d)-(\d\d)T", re.M)
_NAME = re.compile(r"^(\d{4}-\d\d-\d\d)(_.*)$")


def migrate_text(text: str, related_as_property: bool = True, prop_relacionadas: str = "relacionadas") -> str:
    m = _OLD.match(text)
    if m:
        origem = re.search(r"origem/(\w+)", m.group("fm"))
        props = {**({"origem": origem.group(1)} if origem else {}), "criada": local_iso(m.group("c")),
                 "atualizada": local_iso(m.group("u")), "uuid": m.group("id")}
        text = set_props(m.group("fm") + m.group("h1") + text[m.end():], props)
    c = _CRIADA.search(text)
    if c:  # data e tag de mês seguem o dia local de `criada`
        y, mo, d = c.groups()
        text = set_props(text, {"data": f"{y}-{mo}-{d}"})
        text = re.sub(r"^(\s*- )data/\d{4}/\d\d$", rf"\g<1>data/{y}/{mo}", text, count=1, flags=re.M)
    text = _SUB.sub(lambda s: f"<sub>{local_iso(s.group(1))}</sub>", text)
    block = get_block(text)
    if block and related_as_property:
        links = [lk.replace('"', "'") for lk in re.findall(r"^- (\[\[.+\]\])\s*$", block, re.M)]
        text = set_related(drop_block(text, block), links or None, prop_relacionadas)
    return text


def _renames(vault: Path, texts: dict[Path, str]) -> dict[Path, Path]:
    """Notas cujo prefixo de data (ou pasta de mês) não bate com `criada` -> novo caminho."""
    out: dict[Path, Path] = {}
    for p, t in texts.items():
        c, n = _CRIADA.search(t), _NAME.match(p.name)
        if not (c and n):
            continue
        y, mo, d = c.groups()
        new = vault / "conversations" / y / mo / f"{y}-{mo}-{d}{n.group(2)}"
        if new != p:
            out[p] = new
    return out


def migrate_vault(vault: Path, dry_run: bool = True, state_file: Path | None = None, **kw) -> dict:
    vault = Path(vault)
    notes = _notes(vault)
    texts = {p: migrate_text(p.read_text(), **kw) for p in notes}
    changed = sum(texts[p] != p.read_text() for p in notes)
    ren = {o: n for o, n in _renames(vault, texts).items() if not n.exists()}  # colisão: não sobrescreve
    stems = {o.stem: n.stem for o, n in ren.items()}
    paths = {o.relative_to(vault).with_suffix("").as_posix(): n.relative_to(vault).with_suffix("").as_posix() for o, n in ren.items()}
    result = {"alteradas": changed, "total": len(notes), "renomeadas": len(ren)}
    if dry_run:
        return result
    for p in notes:
        if texts[p] != p.read_text():
            _atomic_write(p, texts[p])
    if ren:  # referências primeiro (idempotente): se algo falhar, os arquivos ainda não mudaram e dá para repetir
        _rewrite_references(vault, stems, paths)
    for o, n in ren.items():
        n.parent.mkdir(parents=True, exist_ok=True)
        o.rename(n)
        att = vault / "attachments" / o.stem
        if att.is_dir() and not (vault / "attachments" / n.stem).exists():
            att.rename(vault / "attachments" / n.stem)
    if ren:
        _fix_attachment_dates(vault, stems)
        _fix_state(state_file, paths)
    return result


def _rewrite_references(vault: Path, stems: dict[str, str], paths: dict[str, str]) -> None:
    for p in vault.rglob("*.md"):
        if ".obsidian" in p.parts or p.is_symlink() or not p.is_file():
            continue
        t = old = p.read_text()
        for o, n in paths.items():
            t = t.replace(o, n)
            if p.name == INDEX_NAME:  # o índice usa o caminho relativo a conversations/
                t = t.replace(o.removeprefix("conversations/"), n.removeprefix("conversations/"))
        for o, n in stems.items():
            t = t.replace(o, n)
        if p.name == INDEX_NAME:
            for n in stems.values():
                t = re.sub(rf"^- \d{{4}}-\d\d-\d\d( — \[.*\]\(.*{re.escape(n)}\.md\))", rf"- {n[:10]}\1", t, flags=re.M)
            t = regroup_index(t)
        if t != old:
            _atomic_write(p, t)


def _fix_attachment_dates(vault: Path, stems: dict[str, str]) -> None:
    for new in stems.values():
        y, mo, d = re.match(r"(\d{4})-(\d\d)-(\d\d)", new).groups()
        for p in (vault / "attachments" / new).glob("*.md"):
            t = p.read_text()
            t2 = re.sub(r"^data: .*$", f"data: {y}-{mo}-{d}", t, count=1, flags=re.M)
            t2 = re.sub(r"^(\s*- )data/\d{4}/\d\d$", rf"\g<1>data/{y}/{mo}", t2, count=1, flags=re.M)
            if t2 != t:
                _atomic_write(p, t2)


def _fix_state(state_file: Path | None, paths: dict[str, str]) -> None:
    if not state_file or not Path(state_file).is_file():
        return
    f = Path(state_file)
    data = json.loads(f.read_text())
    for e in data.get("conversations", {}).values():
        key = e.get("path", "").removesuffix(".md")
        if key in paths:
            e["path"] = paths[key] + ".md"
    _atomic_write(f, json.dumps(data, ensure_ascii=False, indent=1))


def backup_conversations(vault: Path, dest: Path) -> Path:
    dest.mkdir(parents=True, exist_ok=True)
    out = dest / f"vault-antes-migracao-{time.strftime('%Y%m%d-%H%M%S')}.tar.gz"
    with tarfile.open(out, "w:gz") as tar:
        for d in ("conversations", "attachments", "Theme Notes"):
            if (Path(vault) / d).exists():
                tar.add(Path(vault) / d, arcname=f"{Path(vault).name}/{d}")
    return out
