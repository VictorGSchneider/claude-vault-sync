import json

from claude_vault_sync import linker
from claude_vault_sync.notes_meta import END, START, read_meta, set_meta


def mk(vault, name, title, body="Olá.", tema=None, kws=None, month="2026/05", origem="web"):
    d = vault / "conversations" / month
    d.mkdir(parents=True, exist_ok=True)
    text = (f"---\ntags:\n  - tipo/conversa\n  - origem/{origem}\ndata: {month[:4]}-{month[5:]}-01\n---\n# {title}\n\n"
            f"- **UUID:** {name}\n\n---\n\n## 👤 Humano  \n<sub>t</sub>\n\n{body}\n")
    if tema or kws:
        text = set_meta(text, tema, kws)
    (d / f"{name}.md").write_text(text)
    return f"conversations/{month}/{name}.md"


def themes(vault, *names):
    for n in names:
        (vault / "themes" / n).mkdir(parents=True, exist_ok=True)


def test_scan_lists_only_pending_with_excerpt_and_vocabulary(tmp_path):
    themes(tmp_path, "linux", "saude")
    done = mk(tmp_path, "a", "Pronta", tema="linux", kws=["docker"])
    only_tema = mk(tmp_path, "b", "Só tema", tema="linux")
    new = mk(tmp_path, "c", "Nova", body="Como configurar o firewall?")
    mk(tmp_path, "d", "Vazia", tema="sem-conteudo")
    (tmp_path / "conversations" / "Conversations Index.md").write_text("# idx\n")
    r = linker.scan(tmp_path)
    assert r["themes"] == ["linux", "saude"]
    assert {p["path"] for p in r["pendentes"]} == {only_tema, new}
    assert done not in {p["path"] for p in r["pendentes"]}
    nova = next(p for p in r["pendentes"] if p["path"] == new)
    assert nova["title"] == "Nova" and "firewall" in nova["excerpt"] and nova["origem"] == "web"
    assert r["vocabulario"] == {"docker": 1}


def test_apply_mapping_writes_and_validates(tmp_path):
    themes(tmp_path, "linux")
    ok = mk(tmp_path, "a", "A")
    bad_theme = mk(tmp_path, "b", "B")
    outside = "../fora.md"
    mapping = {ok: {"tema": "linux", "palavras": ["Docker", "firewall"]},
               bad_theme: {"tema": "inexistente", "palavras": ["x"]},
               outside: {"tema": "linux", "palavras": []},
               "conversations/2026/05/nao-existe.md": {"tema": "linux", "palavras": []}}
    r = linker.apply_mapping(tmp_path, mapping, dry_run=True)
    assert r["aplicadas"] == [ok] and len(r["rejeitadas"]) == 3
    assert read_meta((tmp_path / ok).read_text()) == (None, [])  # dry-run não grava
    linker.apply_mapping(tmp_path, mapping, dry_run=False)
    assert read_meta((tmp_path / ok).read_text()) == ("linux", ["docker", "firewall"])
    assert read_meta((tmp_path / bad_theme).read_text()) == (None, [])
    assert not (tmp_path.parent / "fora.md").exists()


def test_compute_links_by_rare_shared_keywords_and_theme(tmp_path):
    n1 = mk(tmp_path, "a", "A", tema="t", kws=["firewall", "portas", "geral"])
    n2 = mk(tmp_path, "b", "B", tema="t", kws=["firewall", "portas"])
    n3 = mk(tmp_path, "c", "C", tema="t", kws=["geral"])
    n4 = mk(tmp_path, "d", "D", tema="u", kws=["geral", "outra"])
    n5 = mk(tmp_path, "e", "E", tema="t", kws=["geral"])
    notes = linker.load_notes(tmp_path)
    links = linker.compute_links(notes, k=3, min_score=2.0)
    assert [r for r, _ in links[n1]] == [n2]            # só 'geral' compartilhado não basta
    assert [r for r, _ in links[n2]] == [n1]
    assert n3 not in links and n4 not in links and n5 not in links


def test_compute_links_skips_notes_without_keywords_and_respects_k(tmp_path):
    base = [mk(tmp_path, f"n{i}", f"N{i}", tema="t", kws=["raro", "outro"]) for i in range(5)]
    mk(tmp_path, "sem", "Sem", tema="t")
    links = linker.compute_links(linker.load_notes(tmp_path), k=2, min_score=0.1)
    assert all(len(v) <= 2 for v in links.values())
    assert set(links) == set(base)


def test_apply_links_is_idempotent_and_removes_stale_block(tmp_path):
    a = mk(tmp_path, "a", "A", tema="t", kws=["x", "y"])
    b = mk(tmp_path, "b", "B | com [pipe]", tema="t", kws=["x", "y"])
    notes = linker.load_notes(tmp_path)
    links = linker.compute_links(notes, min_score=0.1)
    r = linker.apply_links(tmp_path, notes, links, dry_run=False)
    assert r["alteradas"] == 2
    ta = (tmp_path / a).read_text()
    assert START in ta and END in ta and "## Relacionadas" in ta
    assert f"[[conversations/2026/05/b|B com pipe]]" in ta
    assert linker.apply_links(tmp_path, notes, links, dry_run=False)["alteradas"] == 0
    assert (tmp_path / a).read_text() == ta
    # sem relacionados: o bloco antigo sai
    r = linker.apply_links(tmp_path, notes, {}, dry_run=False)
    assert r["alteradas"] == 2 and START not in (tmp_path / a).read_text()
    assert (tmp_path / a).read_text().endswith("\n") and "\n\n\n" not in (tmp_path / a).read_text()[-5:]


def test_build_mocs_replaces_only_conversas_section(tmp_path):
    themes(tmp_path, "t", "u")
    a = mk(tmp_path, "a", "Alfa", tema="t", month="2026/03")
    b = mk(tmp_path, "b", "Beta", tema="t", month="2026/04")
    moc_dir = tmp_path / "Theme Notes"
    moc_dir.mkdir()
    (moc_dir / "Theme — t.md").write_text(
        "---\ntags:\n  - tipo/tema\n---\n# Tema — t\n\n## Conversas\n\n- [[velho|Velho]]\n\n## Artifacts\n\n- [[art|Art]]\n")
    r = linker.build_mocs(tmp_path, dry_run=False)
    t = (moc_dir / "Theme — t.md").read_text()
    assert "velho" not in t and "## Artifacts\n\n- [[art|Art]]" in t
    assert t.index("Alfa") < t.index("Beta") < t.index("## Artifacts")
    assert f"[[{a[:-3]}|Alfa]]" in t and f"[[{b[:-3]}|Beta]]" in t
    assert (moc_dir / "Theme — u.md").exists() is False  # tema sem notas não ganha MOC
    assert r["alterados"] == 1
    assert linker.build_mocs(tmp_path, dry_run=False)["alterados"] == 0


def test_build_mocs_creates_missing(tmp_path):
    themes(tmp_path, "novo")
    mk(tmp_path, "a", "Alfa", tema="novo")
    linker.build_mocs(tmp_path, dry_run=False)
    t = (tmp_path / "Theme Notes" / "Theme — novo.md").read_text()
    assert t.startswith("---\ntags:\n  - tipo/tema\n---\n# Tema — novo\n") and "## Conversas" in t and "Alfa" in t


def test_sync_symlinks_adds_missing_and_removes_wrong_ones(tmp_path):
    themes(tmp_path, "t", "u")
    a = mk(tmp_path, "a", "A", tema="t")
    (tmp_path / "themes" / "u" / "a.md").symlink_to("../../" + a)           # tema antigo, agora errado
    (tmp_path / "themes" / "u" / "_memoria_x.md").symlink_to("../../x.md")   # prefixo _ nunca é mexido
    r = linker.sync_symlinks(tmp_path, dry_run=False)
    assert (tmp_path / "themes" / "t" / "a.md").is_symlink()
    assert not (tmp_path / "themes" / "u" / "a.md").is_symlink()
    assert (tmp_path / "themes" / "u" / "_memoria_x.md").is_symlink()
    assert r == {"criados": 1, "removidos": 1}
    assert (tmp_path / "themes" / "t" / "a.md").read_text() == (tmp_path / a).read_text()


def test_backup_creates_tarball(tmp_path):
    mk(tmp_path, "a", "A")
    dest = tmp_path / "out"
    p = linker.backup(tmp_path, dest)
    assert p.exists() and p.suffixes[-2:] == [".tar", ".gz"] and p.parent == dest


def test_cli_scan_prints_json_and_apply_defaults_to_dry_run(tmp_path, capsys):
    themes(tmp_path, "linux")
    a = mk(tmp_path, "a", "A")
    assert linker.main(["--vault", str(tmp_path), "scan"]) == 0
    assert json.loads(capsys.readouterr().out)["pendentes"][0]["path"] == a
    mp = tmp_path / "m.json"
    mp.write_text(json.dumps({a: {"tema": "linux", "palavras": ["x"]}}))
    assert linker.main(["--vault", str(tmp_path), "apply", "--mapa", str(mp)]) == 0
    assert "simulação" in capsys.readouterr().out
    assert read_meta((tmp_path / a).read_text()) == (None, [])


def test_scan_batches(tmp_path):
    themes(tmp_path, "t")
    for i in range(5):
        mk(tmp_path, f"n{i}", f"N{i}")
    r = linker.scan(tmp_path, offset=2, limit=2)
    assert r["total_pendentes"] == 5 and r["offset"] == 2 and [p["title"] for p in r["pendentes"]] == ["N2", "N3"]


def test_cli_dry_run_previews_mapping_without_writing(tmp_path, capsys):
    themes(tmp_path, "t")
    a = mk(tmp_path, "a", "A")
    b = mk(tmp_path, "b", "B")
    mp = tmp_path / "m.json"
    mp.write_text(json.dumps({a: {"tema": "t", "palavras": ["raro", "outro"]}, b: {"tema": "t", "palavras": ["raro", "outro"]}}))
    assert linker.main(["--vault", str(tmp_path), "apply", "--mapa", str(mp), "--min-score", "0.1"]) == 0
    out = capsys.readouterr().out
    assert "links: 2 notas" in out and "MOCs: 1" in out and "symlinks: +2" in out
    assert read_meta((tmp_path / a).read_text()) == (None, []) and not (tmp_path / "Theme Notes").exists()


def test_compute_links_needs_two_shared_keywords(tmp_path):
    a = mk(tmp_path, "a", "A", tema="t", kws=["raro", "x1"])
    b = mk(tmp_path, "b", "B", tema="t", kws=["raro", "x2"])
    c = mk(tmp_path, "c", "C", tema="t", kws=["raro", "x1"])
    links = linker.compute_links(linker.load_notes(tmp_path), min_score=0.1)
    assert [r for r, _ in links[a]] == [c] and [r for r, _ in links[c]] == [a] and b not in links
    assert [r for r, _ in linker.compute_links(linker.load_notes(tmp_path), min_score=0.1, min_shared=1)[a]][0] == c
