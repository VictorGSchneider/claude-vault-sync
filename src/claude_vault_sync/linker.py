"""Liga as conversas do vault: temas e palavras-chave (decididos pelo Claude), MOCs, symlinks e links entre notas.

O julgamento fica no comando /ligar-conversas (o Claude lê as conversas); aqui só há a parte mecânica e verificável.
Por padrão `apply` só simula; grava com --write, depois de um backup.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
import tarfile
import time
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from .config import VAULT
from .notes_meta import END, START, get_block, read_meta, set_meta
from .sync import _atomic_write

EMPTY_THEME = "sem-conteudo"
BACKUP_DIR = Path.home() / "Documents/Claude"
_FM = re.compile(r"\A---\n.*?\n---\n", re.S)


@dataclass
class Note:
    rel: str
    title: str
    tema: str | None
    kws: list[str]
    origem: str
    date: str
    text: str


def _clean_title(title: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[|\[\]]", "", title)).strip()


def load_notes(vault: Path) -> list[Note]:
    notes = []
    for p in sorted((vault / "conversations").rglob("*.md")):
        if p.name.endswith("Index.md"):
            continue
        text = p.read_text()
        tema, kws = read_meta(text)
        t = re.search(r"^# (.+)$", text, re.M)
        o = re.search(r"origem/(\w+)", text.split("\n---\n", 2)[0] if text.startswith("---") else "")
        notes.append(Note(p.relative_to(vault).as_posix(), t.group(1).strip() if t else p.stem, tema, kws,
                          o.group(1) if o else "", p.name[:10], text))
    return notes


def _theme_names(vault: Path) -> list[str]:
    d = vault / "themes"
    return sorted(p.name for p in d.iterdir() if p.is_dir()) if d.is_dir() else []


def _excerpt(text: str, n: int = 1200) -> str:
    body = _FM.sub("", text, count=1)
    lines = [ln for ln in body.split("\n") if ln.strip() and not ln.startswith(("- **", "<sub>", "<details", "</details", "#"))
             and ln.strip() != "---" and START not in ln and END not in ln]
    return re.sub(r"\s+", " ", " ".join(lines))[:n]


def scan(vault: Path, offset: int = 0, limit: int | None = None) -> dict:
    notes = load_notes(vault)
    vocab = Counter(k for n in notes for k in n.kws)
    pend = [{"path": n.rel, "title": n.title, "origem": n.origem, "date": n.date, "tema": n.tema,
             "excerpt": _excerpt(n.text)}
            for n in notes if n.tema != EMPTY_THEME and (n.tema is None or not n.kws)]
    return {"themes": _theme_names(vault), "vocabulario": dict(vocab.most_common(80)), "total_pendentes": len(pend),
            "offset": offset, "pendentes": pend[offset : offset + limit if limit else None]}


def apply_mapping(vault: Path, mapping: dict, dry_run: bool = True) -> dict:
    themes = set(_theme_names(vault))
    root = (vault / "conversations").resolve()
    done, rejected = [], []
    for rel, v in mapping.items():
        p = (vault / rel).resolve()
        tema = (v or {}).get("tema")
        if root not in p.parents or p.suffix != ".md" or not p.is_file():
            rejected.append((rel, "caminho fora de conversations/ ou inexistente"))
        elif tema not in themes:
            rejected.append((rel, f"tema desconhecido: {tema}"))
        else:
            if not dry_run:
                _atomic_write(p, set_meta(p.read_text(), tema, v.get("palavras") or []))
            done.append(rel)
    return {"aplicadas": done, "rejeitadas": rejected}


def compute_links(notes: list[Note], k: int = 4, min_score: float = 2.0, min_shared: int = 2) -> dict[str, list[tuple[str, float]]]:
    ks = [n for n in notes if n.kws]
    df = Counter(w for n in ks for w in set(n.kws))
    idf = {w: math.log(len(ks) / c) for w, c in df.items()}
    out: dict[str, list[tuple[str, float]]] = {}
    for a in ks:
        cand = []
        for b in ks:
            shared = set(a.kws) & set(b.kws)
            if b is a or len(shared) < min_shared:  # uma palavra em comum é coincidência, não relação
                continue
            score = sum(idf[w] for w in shared) + (0.5 if a.tema and a.tema == b.tema else 0)
            if score >= min_score:
                cand.append((b.rel, round(score, 2), len(shared) / len(set(a.kws) | set(b.kws))))
        cand.sort(key=lambda x: (-x[1], -x[2], x[0]))  # desempate: proporção de palavras compartilhadas
        if cand:
            out[a.rel] = [(r, sc) for r, sc, _ in cand[:k]]
    return out


def _link(rel: str, title: str) -> str:
    return f"[[{rel[:-3]}|{_clean_title(title)}]]"


def apply_links(vault: Path, notes: list[Note], links: dict, dry_run: bool = True) -> dict:
    titles = {n.rel: n.title for n in notes}
    changed = 0
    for n in notes:
        path = vault / n.rel
        text = path.read_text()
        old = get_block(text)
        rel = links.get(n.rel, [])
        if rel:
            body = "\n".join(f"- {_link(r, titles[r])}" for r, _ in rel)
            block = f"{START}\n## Relacionadas\n\n{body}\n{END}"
            new = text.replace(old, block) if old else text.rstrip("\n") + "\n\n" + block + "\n"
        elif old:
            a = text.index(old)
            after = text[a + len(old):].strip("\n")
            new = text[:a].rstrip("\n") + "\n" + (f"\n{after}\n" if after else "")
        else:
            continue
        if new != text:
            changed += 1
            if not dry_run:
                _atomic_write(path, new)
    return {"alteradas": changed}


def _moc_new(theme: str) -> str:
    return (f"---\ntags:\n  - tipo/tema\n---\n# Tema — {theme}\n\n"
            f"Notas marcadas com `#tema/{theme}`. Também aparecem em `themes/{theme}/` como symlinks.\n\n")


def build_mocs(vault: Path, dry_run: bool = True, notes: list[Note] | None = None) -> dict:
    by: dict[str, list[Note]] = {}
    for n in notes if notes is not None else load_notes(vault):
        if n.tema:
            by.setdefault(n.tema, []).append(n)
    changed = 0
    for theme, ns in sorted(by.items()):
        ns.sort(key=lambda n: (n.date, n.title))
        section = "## Conversas\n\n" + "\n".join(f"- {_link(n.rel, n.title)}" for n in ns) + "\n"
        path = vault / "Theme Notes" / f"Theme — {theme}.md"
        old = path.read_text() if path.exists() else _moc_new(theme)
        m = re.search(r"^## Conversas\n.*?(?=^## |\Z)", old, re.M | re.S)
        if m:
            tail = "\n" if m.end() < len(old) else ""
            new = old[: m.start()] + section + tail + old[m.end():]
        else:
            new = old.rstrip("\n") + "\n\n" + section
        if not path.exists() or new != old:
            changed += 1
            if not dry_run:
                path.parent.mkdir(parents=True, exist_ok=True)
                _atomic_write(path, new)
    return {"alterados": changed}


def sync_symlinks(vault: Path, dry_run: bool = True, notes: list[Note] | None = None) -> dict:
    notes = notes if notes is not None else load_notes(vault)
    created = removed = 0
    for theme in _theme_names(vault):
        d = vault / "themes" / theme
        wanted = {Path(n.rel).name: n.rel for n in notes if n.tema == theme}
        for p in d.iterdir():
            if p.is_symlink() and not p.name.startswith("_") and p.name not in wanted:
                removed += 1
                if not dry_run:
                    p.unlink()
        for name, rel in wanted.items():
            link = d / name
            if not link.is_symlink() and not link.exists():
                created += 1
                if not dry_run:
                    link.symlink_to(os.path.relpath(vault / rel, d))
    return {"criados": created, "removidos": removed}


def backup(vault: Path, dest: Path) -> Path:
    dest.mkdir(parents=True, exist_ok=True)
    out = dest / f"vault-antes-ligar-{time.strftime('%Y%m%d-%H%M%S')}.tar.gz"
    with tarfile.open(out, "w:gz") as tar:
        for name in ("conversations", "Theme Notes", "themes"):
            if (vault / name).exists():
                tar.add(vault / name, arcname=f"{vault.name}/{name}")
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="vault-link")
    ap.add_argument("--vault", type=Path, default=VAULT)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sc = sub.add_parser("scan", help="imprime em JSON as notas pendentes (sem tema ou sem palavras-chave)")
    sc.add_argument("--offset", type=int, default=0)
    sc.add_argument("--limit", type=int, help="tamanho do lote (padrão: todas)")
    a = sub.add_parser("apply", help="aplica o mapa, atualiza MOCs, symlinks e links entre notas")
    a.add_argument("--mapa", type=Path, help='JSON {"<nota>": {"tema": "...", "palavras": ["..."]}}')
    a.add_argument("--write", action="store_true", help="grava (padrão: só simula)")
    a.add_argument("--k", type=int, default=4)
    a.add_argument("--min-score", type=float, default=2.0)
    a.add_argument("--backup-dir", type=Path, default=BACKUP_DIR)
    args = ap.parse_args(argv)
    vault = args.vault
    if args.cmd == "scan":
        print(json.dumps(scan(vault, args.offset, args.limit), ensure_ascii=False))
        return 0
    dry = not args.write
    if not dry:
        print(f"backup: {backup(vault, args.backup_dir)}")
    if args.mapa:
        mapping = json.loads(args.mapa.read_text())
        r = apply_mapping(vault, mapping, dry_run=dry)
        print(f"temas/palavras-chave: {len(r['aplicadas'])} aplicadas, {len(r['rejeitadas'])} rejeitadas")
        for rel, why in r["rejeitadas"]:
            print(f"  rejeitada: {rel} — {why}")
    notes = load_notes(vault)
    if dry and args.mapa:  # a prévia considera o mapa como se já estivesse gravado
        for n in notes:
            v = mapping.get(n.rel) if n.rel in set(r["aplicadas"]) else None
            if v:
                n.tema, n.kws = v["tema"], read_meta(set_meta("---\ntags:\n---\n", None, v.get("palavras") or []))[1]
    links = compute_links(notes, args.k, args.min_score)
    print(f"links: {apply_links(vault, notes, links, dry_run=dry)['alteradas']} notas com 'Relacionadas' novas/alteradas")
    print(f"MOCs: {build_mocs(vault, dry_run=dry, notes=notes)['alterados']} criados/alterados")
    s = sync_symlinks(vault, dry_run=dry, notes=notes)
    print(f"symlinks: +{s['criados']} / -{s['removidos']}")
    if dry:
        print("simulação: nada foi gravado (use --write)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
