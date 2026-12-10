"""Liga as notas de um vault Markdown: temas e palavras-chave (decididos pelo Claude), MOCs e links entre notas.

Funciona em qualquer vault, com ou sem divisão em pastas. O julgamento fica no comando /ligar-notas (o Claude lê as
notas e decide); aqui só há a parte mecânica e verificável, configurada por `.vault-link.json` na raiz do vault.
Por padrão `apply` só simula; grava com --write, depois de um backup.
"""
from __future__ import annotations

import argparse
import fnmatch
import json
import math
import os
import re
import sys
import tarfile
import time
from collections import Counter
from dataclasses import asdict, dataclass, field, fields
from datetime import datetime, timezone
from pathlib import Path

from .config import VAULT
from .notes_meta import END, START, drop_block, ensure_title, get_block, has_title, read_meta, set_meta, set_related
from .render import slugify
from .sync import _atomic_write

CONFIG_NAME = ".vault-link.json"
_FM = re.compile(r"\A---\n(.*?)\n---(?:\n|\Z)", re.S)


@dataclass
class Config:
    # quais notas entram: vazio = o vault inteiro (menos pastas ocultas, MOCs e symlinks)
    pastas: list[str] = field(default_factory=list)
    excluir: list[str] = field(default_factory=list)            # pastas (relativas ao vault) a ignorar
    excluir_arquivos: list[str] = field(default_factory=list)   # padrões fnmatch no nome do arquivo
    # temas
    temas: list[str] = field(default_factory=list)              # lista fixa opcional; os já usados nas notas valem sempre
    temas_livres: bool = True                                   # False: só temas conhecidos
    tema_vazio: str | None = "sem-conteudo"                     # tema das notas sem conteúdo (não vão para o Claude)
    # o que o script cria
    criar_titulos: bool = True                                  # insere "# título" nas notas que não têm
    moc_dir: str = "Temas"
    moc_nome: str = "Tema — {tema}"                             # nome do arquivo do MOC
    moc_titulo: str = "Tema — {tema}"                           # título (H1) de um MOC novo
    moc_secao: str = "Notas"                                    # seção que o script mantém dentro do MOC
    moc_tag: str = "tipo/tema"
    symlinks_dir: str | None = None                             # ex.: "themes" cria themes/<tema>/ com symlinks
    relacionadas_em: str = "propriedade"                        # "propriedade" (front matter) ou "corpo" (seção no fim da nota)
    prop_relacionadas: str = "relacionadas"                     # nome da propriedade
    secao_relacionadas: str = "Relacionadas"                    # título da seção, no modo "corpo"
    # nomes de propriedades e tags
    prop_tema: str = "tema"
    prop_palavras: str = "palavras-chave"
    tag_tema: str = "tema"
    tag_palavra: str = "kw"
    # classificação automática (`vault-link auto`; com auto=true, também depois de cada sync)
    auto: bool = False
    auto_model: str = "haiku"
    auto_limit: int = 100                                       # máximo de notas por execução
    # regras de ligação
    k: int = 4
    min_score: float = 2.0
    min_shared: int = 2
    # leitura
    excerpt_chars: int = 1200
    excerpt_ignorar: list[str] = field(default_factory=list)    # regex de linhas a ignorar no trecho enviado ao Claude
    campos_data: list[str] = field(default_factory=lambda: ["data", "date", "created"])
    backup_dir: str = "~/.local/state/vault-link/backups"

    @classmethod
    def carregar(cls, vault: Path, arquivo: Path | None = None) -> "Config":
        f = Path(arquivo) if arquivo else vault / CONFIG_NAME
        if not f.exists():
            return cls()
        data = json.loads(f.read_text())
        bad = sorted(set(data) - {x.name for x in fields(cls)})
        if bad:
            raise ValueError(f"opção desconhecida em {f}: {', '.join(bad)}")
        return cls(**data)


def init_config(vault: Path, force: bool = False, **overrides) -> bool:
    path = vault / CONFIG_NAME
    if path.exists() and not force:
        return False
    vault.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(asdict(Config(**overrides)), ensure_ascii=False, indent=2) + "\n")
    return True


def resolve_vault(arg: Path | str | None) -> Path:
    if arg:
        return Path(arg).expanduser()
    if os.environ.get("VAULT_LINK_VAULT"):
        return Path(os.environ["VAULT_LINK_VAULT"]).expanduser()
    here = Path.cwd()
    for d in (here, *here.parents):
        if (d / ".obsidian").is_dir():
            return d
    return VAULT


@dataclass
class Note:
    rel: str
    title: str
    tema: str | None
    kws: list[str]
    origem: str
    date: str
    text: str
    has_title: bool = True


def _prefix(rel: str, folder: str) -> bool:
    f = folder.strip("/")
    return rel == f or rel.startswith(f + "/")


def _included(rel: str, cfg: Config) -> bool:
    parts = rel.split("/")
    if any(p.startswith(".") for p in parts):
        return False
    if any(e and _prefix(rel, e) for e in (*cfg.excluir, cfg.moc_dir, cfg.symlinks_dir or "")):
        return False
    if cfg.pastas and not any(rel.startswith(p.strip("/") + "/") for p in cfg.pastas):
        return False
    return not any(fnmatch.fnmatch(parts[-1], pat) for pat in cfg.excluir_arquivos)


def _title(text: str, stem: str) -> str:
    m = _FM.match(text)
    body = text[m.end():] if m else text
    h = re.search(r"^# (.+)$", body, re.M)
    if h:
        return h.group(1).strip()
    t = re.search(r"^title:\s*(.+)$", m.group(1), re.M) if m else None
    return t.group(1).strip().strip("'\"") if t else stem


def _date(text: str, p: Path, cfg: Config) -> str:
    m = _FM.match(text)
    if m:
        d = re.search(rf"^(?:{'|'.join(map(re.escape, cfg.campos_data))}):\s*['\"]?(\d{{4}}-\d{{2}}-\d{{2}})", m.group(1), re.M)
        if d:
            return d.group(1)
    f = re.match(r"\d{4}-\d{2}-\d{2}", p.name)
    return f.group(0) if f else datetime.fromtimestamp(p.stat().st_mtime, timezone.utc).strftime("%Y-%m-%d")


def load_notes(vault: Path, cfg: Config) -> list[Note]:
    notes = []
    for root, dirs, files in os.walk(vault):
        dirs[:] = sorted(d for d in dirs if not d.startswith("."))
        for name in sorted(files):
            p = Path(root) / name
            rel = p.relative_to(vault).as_posix()
            if not name.endswith(".md") or p.is_symlink() or not _included(rel, cfg):
                continue
            text = p.read_text()
            tema, kws = read_meta(text, cfg.prop_tema, cfg.prop_palavras)
            o = re.search(r"origem/(\w+)", text.split("\n---\n", 2)[0] if text.startswith("---") else "")
            notes.append(Note(rel, _title(text, p.stem), tema, kws, o.group(1) if o else "", _date(text, p, cfg), text,
                              has_title(text)))
    return sorted(notes, key=lambda n: n.rel)


def _theme_names(vault: Path, cfg: Config, notes: list[Note]) -> list[str]:
    names = set(cfg.temas) | {n.tema for n in notes if n.tema}
    if cfg.symlinks_dir and (vault / cfg.symlinks_dir).is_dir():
        names |= {p.name for p in (vault / cfg.symlinks_dir).iterdir() if p.is_dir()}
    names.discard(cfg.tema_vazio)
    return sorted(names)


def _excerpt(text: str, cfg: Config) -> str:
    m = _FM.match(text)
    body = text[m.end():] if m else text
    block = get_block(body)
    if block:
        body = body.replace(block, "")
    ign = [re.compile(r) for r in cfg.excerpt_ignorar]
    lines = [ln for ln in body.split("\n") if ln.strip() and not ln.startswith("# ") and not any(r.search(ln) for r in ign)]
    return re.sub(r"\s+", " ", " ".join(lines))[: cfg.excerpt_chars]


def scan(vault: Path, cfg: Config, offset: int = 0, limit: int | None = None) -> dict:
    notes = load_notes(vault, cfg)
    vocab = Counter(k for n in notes for k in n.kws)
    pend = [{"path": n.rel, "title": n.title, "tem_titulo": n.has_title, "origem": n.origem, "date": n.date,
             "tema": n.tema, "excerpt": _excerpt(n.text, cfg)}
            for n in notes
            if n.tema != cfg.tema_vazio and (n.tema is None or not n.kws or (cfg.criar_titulos and not n.has_title))]
    return {"temas": _theme_names(vault, cfg, notes), "temas_livres": cfg.temas_livres, "tema_vazio": cfg.tema_vazio,
            "criar_titulos": cfg.criar_titulos, "vocabulario": dict(vocab.most_common(80)),
            "total_pendentes": len(pend), "offset": offset, "pendentes": pend[offset : offset + limit if limit else None]}


def apply_mapping(vault: Path, mapping: dict, cfg: Config, dry_run: bool = True) -> dict:
    notes = {n.rel: n for n in load_notes(vault, cfg)}
    known = set(_theme_names(vault, cfg, list(notes.values()))) | ({cfg.tema_vazio} if cfg.tema_vazio else set())
    done, rejected = [], []
    root = vault.resolve()
    for rel, v in mapping.items():
        v = v or {}
        try:
            real = (vault / rel).resolve().relative_to(root).as_posix()
        except ValueError:
            real = None
        if real is None or real not in notes:
            rejected.append((rel, "fora do escopo do vault ou inexistente"))
            continue
        tema = slugify(v["tema"]) if v.get("tema") else None
        if tema and not cfg.temas_livres and tema not in known:
            rejected.append((rel, f"tema desconhecido: {v['tema']}"))
        elif not tema and not notes[real].tema:
            rejected.append((rel, "tema ausente"))
        else:
            if not dry_run:
                p = vault / real
                text = set_meta(p.read_text(), tema, v.get("palavras"), prop_tema=cfg.prop_tema,
                                prop_palavras=cfg.prop_palavras, tag_tema=cfg.tag_tema, tag_palavra=cfg.tag_palavra)
                if cfg.criar_titulos and v.get("titulo"):
                    text = ensure_title(text, v["titulo"])
                _atomic_write(p, text)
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
    return f"[[{rel[:-3]}|{re.sub(r'\s+', ' ', re.sub(r'[|\[\]]', '', title)).strip()}]]"


def apply_links(vault: Path, notes: list[Note], links: dict, cfg: Config, dry_run: bool = True) -> dict:
    titles = {n.rel: n.title for n in notes}
    prop = cfg.relacionadas_em == "propriedade"
    changed = 0
    for n in notes:
        path = vault / n.rel
        text = path.read_text()
        rel = links.get(n.rel, [])
        old = get_block(text)
        if prop:  # migra o bloco antigo do corpo para a propriedade
            cur = drop_block(text, old) if old else text
            items = [_link(r, titles[r]).replace('"', "'").replace("\\", "/") for r, _ in rel]
            new = set_related(cur, items or None, cfg.prop_relacionadas)
        else:
            cur = set_related(text, None, cfg.prop_relacionadas)  # se o modo mudou, a propriedade sai
            old = get_block(cur)
            if rel:
                body = "\n".join(f"- {_link(r, titles[r])}" for r, _ in rel)
                block = f"{START}\n## {cfg.secao_relacionadas}\n\n{body}\n{END}"
                new = cur.replace(old, block) if old else cur.rstrip("\n") + "\n\n" + block + "\n"
            else:
                new = drop_block(cur, old) if old else cur
        if new != text:
            changed += 1
            if not dry_run:
                _atomic_write(path, new)
    return {"alteradas": changed}


def _moc_new(theme: str, cfg: Config) -> str:
    intro = f"Notas marcadas com `#{cfg.tag_tema}/{theme}`."
    if cfg.symlinks_dir:
        intro += f" Também aparecem em `{cfg.symlinks_dir}/{theme}/` como symlinks, para ver fora do Obsidian."
    return f"---\ntags:\n  - {cfg.moc_tag}\n---\n# {cfg.moc_titulo.format(tema=theme)}\n\n{intro}\n\n"


def build_mocs(vault: Path, cfg: Config, dry_run: bool = True, notes: list[Note] | None = None) -> dict:
    by: dict[str, list[Note]] = {}
    for n in notes if notes is not None else load_notes(vault, cfg):
        if n.tema:
            by.setdefault(n.tema, []).append(n)
    changed = 0
    for theme, ns in sorted(by.items()):
        ns.sort(key=lambda n: (n.date, n.title))
        section = f"## {cfg.moc_secao}\n\n" + "\n".join(f"- {_link(n.rel, n.title)}" for n in ns) + "\n"
        path = vault / cfg.moc_dir / f"{cfg.moc_nome.format(tema=theme)}.md"
        old = path.read_text() if path.exists() else _moc_new(theme, cfg)
        m = re.search(rf"^## {re.escape(cfg.moc_secao)}\n.*?(?=^## |\Z)", old, re.M | re.S)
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


def sync_symlinks(vault: Path, cfg: Config, dry_run: bool = True, notes: list[Note] | None = None) -> dict:
    created = removed = 0
    if not cfg.symlinks_dir:
        return {"criados": 0, "removidos": 0}
    notes = notes if notes is not None else load_notes(vault, cfg)
    base = vault / cfg.symlinks_dir
    in_use = {n.tema for n in notes if n.tema}
    existing = {p.name for p in base.iterdir() if p.is_dir()} if base.is_dir() else set()
    for theme in sorted(in_use | existing):
        d = base / theme
        wanted: dict[str, str] = {}
        for n in notes:
            if n.tema == theme:
                name = Path(n.rel).name
                wanted[name if name not in wanted else n.rel.replace("/", "__")] = n.rel
        if d.is_dir():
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
                    d.mkdir(parents=True, exist_ok=True)
                    link.symlink_to(os.path.relpath(vault / rel, d))
    return {"criados": created, "removidos": removed}


def backup(vault: Path, cfg: Config, dest: Path) -> Path:
    dest.mkdir(parents=True, exist_ok=True)
    out = dest / f"vault-antes-ligar-{time.strftime('%Y%m%d-%H%M%S')}.tar.gz"
    with tarfile.open(out, "w:gz") as tar:
        for n in load_notes(vault, cfg):
            tar.add(vault / n.rel, arcname=f"{vault.name}/{n.rel}")
        for name in (cfg.moc_dir, cfg.symlinks_dir):
            if name and (vault / name).exists():
                tar.add(vault / name, arcname=f"{vault.name}/{name}")
    return out


def apply_all(vault: Path, cfg: Config, mapping: dict, dry_run: bool = True, backup_dir: Path | None = None,
              k: int | None = None, min_score: float | None = None) -> dict:
    """Backup, temas/palavras do mapa, links, MOCs e symlinks. dry_run só conta."""
    saved = None if dry_run else backup(vault, cfg, backup_dir or Path(cfg.backup_dir).expanduser())
    r = apply_mapping(vault, mapping, cfg, dry_run=dry_run) if mapping else {"aplicadas": [], "rejeitadas": []}
    notes = load_notes(vault, cfg)
    if dry_run and mapping:  # a prévia considera o mapa como se já estivesse gravado
        ok = set(r["aplicadas"])
        for n in notes:
            v = mapping.get(n.rel) if n.rel in ok else None
            if v:
                n.tema = slugify(v["tema"]) if v.get("tema") else n.tema
                if v.get("palavras") is not None:
                    n.kws = read_meta(set_meta("---\ntags:\n---\n", "x", v["palavras"]))[1]
    links = compute_links(notes, k or cfg.k, min_score if min_score is not None else cfg.min_score, cfg.min_shared)
    return {**r, "backup": saved, "links": apply_links(vault, notes, links, cfg, dry_run=dry_run)["alteradas"],
            "mocs": build_mocs(vault, cfg, dry_run=dry_run, notes=notes)["alterados"],
            **sync_symlinks(vault, cfg, dry_run=dry_run, notes=notes)}


def _csv(s: str | None) -> list[str] | None:
    return [x.strip() for x in s.split(",") if x.strip()] if s else None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="vault-link")
    ap.add_argument("--vault", type=Path, help="pasta do vault (padrão: $VAULT_LINK_VAULT, ou o vault do diretório atual)")
    ap.add_argument("--config", type=Path, help=f"arquivo de configuração (padrão: <vault>/{CONFIG_NAME})")
    sub = ap.add_subparsers(dest="cmd", required=True)
    i = sub.add_parser("init", help=f"cria {CONFIG_NAME} com os padrões")
    i.add_argument("--temas", help="temas iniciais, separados por vírgula")
    i.add_argument("--pastas", help="restringe a estas pastas, separadas por vírgula (padrão: o vault inteiro)")
    i.add_argument("--force", action="store_true")
    sc = sub.add_parser("scan", help="imprime em JSON as notas pendentes (sem tema, sem palavras-chave ou sem título)")
    sc.add_argument("--offset", type=int, default=0)
    sc.add_argument("--limit", type=int, help="tamanho do lote (padrão: todas)")
    a = sub.add_parser("apply", help="aplica o mapa e atualiza MOCs, symlinks e links entre notas")
    a.add_argument("--mapa", type=Path, help='JSON {"<nota>": {"tema": "...", "palavras": ["..."], "titulo": "..."}}')
    a.add_argument("--write", action="store_true", help="grava (padrão: só simula)")
    a.add_argument("--k", type=int)
    a.add_argument("--min-score", type=float)
    a.add_argument("--backup-dir", type=Path)
    au = sub.add_parser("auto", help="classifica as notas pendentes com o `claude` local e grava (com backup)")
    au.add_argument("--limit", type=int)
    au.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)
    vault = resolve_vault(args.vault)
    if args.cmd == "init":
        over = {k: v for k, v in (("temas", _csv(args.temas)), ("pastas", _csv(args.pastas))) if v}
        made = init_config(vault, force=args.force, **over)
        print(f"{'criado' if made else 'já existe (use --force)'}: {vault / CONFIG_NAME}")
        return 0
    cfg = Config.carregar(vault, args.config)
    if args.cmd == "scan":
        print(json.dumps(scan(vault, cfg, args.offset, args.limit), ensure_ascii=False))
        return 0
    if args.cmd == "auto":
        from . import autotag
        rep = autotag.auto_tag(vault, cfg, limit=args.limit, dry_run=args.dry_run)
        print(autotag.summary(rep, args.dry_run))
        return 1 if rep["erro"] else 0
    dry = not args.write
    mapping = json.loads(args.mapa.read_text()) if args.mapa else {}
    r = apply_all(vault, cfg, mapping, dry_run=dry, backup_dir=args.backup_dir, k=args.k, min_score=args.min_score)
    if r["backup"]:
        print(f"backup: {r['backup']}")
    if args.mapa:
        print(f"temas/palavras-chave: {len(r['aplicadas'])} aplicadas, {len(r['rejeitadas'])} rejeitadas")
        for rel, why in r["rejeitadas"]:
            print(f"  rejeitada: {rel} — {why}")
    print(f"links: {r['links']} notas com 'Relacionadas' novas/alteradas")
    print(f"MOCs: {r['mocs']} criados/alterados")
    print(f"symlinks: +{r['criados']} / -{r['removidos']}")
    if dry:
        print("simulação: nada foi gravado (use --write)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
