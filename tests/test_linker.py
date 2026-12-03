import json
import os

import pytest

from claude_vault_sync import linker
from claude_vault_sync.notes_meta import END, START, read_meta, read_related, set_meta, set_related


def cfg(**kw):
    """Configuração equivalente à do vault do claude (conversas em pasta, themes/ e Theme Notes/)."""
    base = dict(pastas=["conversations"], symlinks_dir="themes", moc_dir="Theme Notes", moc_nome="Theme — {tema}",
                moc_titulo="Tema — {tema}", moc_secao="Conversas", temas_livres=False, excluir_arquivos=["*Index.md"],
                relacionadas_em="corpo")
    base.update(kw)
    return linker.Config(**base)


def mk(vault, name, title, body="Olá.", tema=None, kws=None, month="2026/05", origem="web"):
    d = vault / "conversations" / month
    d.mkdir(parents=True, exist_ok=True)
    text = (f"---\ntags:\n  - tipo/conversa\n  - origem/{origem}\ndata: {month[:4]}-{month[5:]}-01\n---\n# {title}\n\n"
            f"- **UUID:** {name}\n\n---\n\n## 👤 Humano  \n<sub>t</sub>\n\n{body}\n")
    if tema or kws:
        text = set_meta(text, tema, kws)
    (d / f"{name}.md").write_text(text)
    return f"conversations/{month}/{name}.md"


def plain(vault, rel, text):
    p = vault / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text)
    return rel


def themes(vault, *names):
    for n in names:
        (vault / "themes" / n).mkdir(parents=True, exist_ok=True)


# ---------- configuração ----------

def test_config_defaults_load_and_reject_unknown(tmp_path):
    assert linker.Config.carregar(tmp_path) == linker.Config()
    (tmp_path / ".vault-link.json").write_text(json.dumps({"moc_dir": "MOCs", "k": 2}))
    c = linker.Config.carregar(tmp_path)
    assert c.moc_dir == "MOCs" and c.k == 2 and c.min_shared == 2
    (tmp_path / ".vault-link.json").write_text(json.dumps({"moc_dirr": "x"}))
    with pytest.raises(ValueError, match="moc_dirr"):
        linker.Config.carregar(tmp_path)


def test_init_config_writes_once(tmp_path):
    assert linker.init_config(tmp_path, temas=["a", "b"]) is True
    assert json.loads((tmp_path / ".vault-link.json").read_text())["temas"] == ["a", "b"]
    assert linker.init_config(tmp_path, temas=["z"]) is False
    assert json.loads((tmp_path / ".vault-link.json").read_text())["temas"] == ["a", "b"]
    assert linker.init_config(tmp_path, temas=["z"], force=True) is True
    assert linker.Config.carregar(tmp_path).temas == ["z"]


def test_resolve_vault(tmp_path, monkeypatch):
    (tmp_path / "v" / ".obsidian").mkdir(parents=True)
    (tmp_path / "v" / "sub" / "fundo").mkdir(parents=True)
    monkeypatch.delenv("VAULT_LINK_VAULT", raising=False)
    monkeypatch.chdir(tmp_path / "v" / "sub" / "fundo")
    assert linker.resolve_vault(None) == tmp_path / "v"
    monkeypatch.setenv("VAULT_LINK_VAULT", str(tmp_path / "outro"))
    assert linker.resolve_vault(None) == tmp_path / "outro"
    assert linker.resolve_vault(tmp_path / "explicito") == tmp_path / "explicito"
    monkeypatch.delenv("VAULT_LINK_VAULT")
    monkeypatch.chdir(tmp_path)
    assert linker.resolve_vault(None) == linker.VAULT


# ---------- leitura das notas ----------

def test_load_notes_whole_vault_without_folders(tmp_path):
    plain(tmp_path, "Ideia solta.md", "só texto\n")
    plain(tmp_path, "pasta/sub/Outra.md", "---\ntitle: Título do FM\ndate: 2026-02-03\n---\ncorpo\n")
    plain(tmp_path, "2026-04-05 diário.md", "# Dia\n\ncorpo\n")
    plain(tmp_path, ".obsidian/x.md", "x")
    plain(tmp_path, ".oculta/y.md", "y")
    plain(tmp_path, "Temas/Tema — a.md", "# moc")
    (tmp_path / "link.md").symlink_to(tmp_path / "Ideia solta.md")
    os.utime(tmp_path / "Ideia solta.md", (1767225600, 1767225600))  # 2026-01-01
    notes = {n.rel: n for n in linker.load_notes(tmp_path, linker.Config())}
    assert set(notes) == {"Ideia solta.md", "pasta/sub/Outra.md", "2026-04-05 diário.md"}
    assert (notes["Ideia solta.md"].title, notes["Ideia solta.md"].date, notes["Ideia solta.md"].has_title) == ("Ideia solta", "2026-01-01", False)
    assert (notes["pasta/sub/Outra.md"].title, notes["pasta/sub/Outra.md"].date, notes["pasta/sub/Outra.md"].has_title) == ("Título do FM", "2026-02-03", True)
    assert (notes["2026-04-05 diário.md"].title, notes["2026-04-05 diário.md"].date) == ("Dia", "2026-04-05")


def test_load_notes_respects_pastas_excluir_and_files(tmp_path):
    plain(tmp_path, "a/n1.md", "# n1\n")
    plain(tmp_path, "b/n2.md", "# n2\n")
    plain(tmp_path, "b/privado/n3.md", "# n3\n")
    plain(tmp_path, "b/Index.md", "# idx\n")
    c = linker.Config(pastas=["b"], excluir=["b/privado"], excluir_arquivos=["*Index.md"])
    assert [n.rel for n in linker.load_notes(tmp_path, c)] == ["b/n2.md"]
    assert {n.rel for n in linker.load_notes(tmp_path, linker.Config())} == {"a/n1.md", "b/n2.md", "b/privado/n3.md", "b/Index.md"}


# ---------- scan ----------

def test_scan_lists_only_pending_with_excerpt_and_vocabulary(tmp_path):
    themes(tmp_path, "linux", "saude")
    done = mk(tmp_path, "a", "Pronta", tema="linux", kws=["docker"])
    only_tema = mk(tmp_path, "b", "Só tema", tema="linux")
    new = mk(tmp_path, "c", "Nova", body="Como configurar o firewall?")
    mk(tmp_path, "d", "Vazia", tema="sem-conteudo")
    (tmp_path / "conversations" / "Conversations Index.md").write_text("# idx\n")
    r = linker.scan(tmp_path, cfg(excerpt_ignorar=[r"^- \*\*", r"^<sub>"]))
    assert r["temas"] == ["linux", "saude"] and r["tema_vazio"] == "sem-conteudo" and r["temas_livres"] is False
    assert {p["path"] for p in r["pendentes"]} == {only_tema, new}
    assert done not in {p["path"] for p in r["pendentes"]}
    nova = next(p for p in r["pendentes"] if p["path"] == new)
    assert nova["title"] == "Nova" and nova["tem_titulo"] is True and nova["tema"] is None
    assert "firewall" in nova["excerpt"] and "UUID" not in nova["excerpt"] and "<sub>" not in nova["excerpt"]
    assert r["vocabulario"] == {"docker": 1}


def test_scan_flags_missing_titles_and_known_themes_from_notes(tmp_path):
    plain(tmp_path, "sem titulo.md", "---\ntema: ideias\npalavras-chave: [x]\ntags:\n  - tema/ideias\n  - kw/x\n---\ncorpo\n")
    plain(tmp_path, "completa.md", "---\ntema: viagens\npalavras-chave: [y]\n---\n# Completa\n")
    r = linker.scan(tmp_path, linker.Config())
    assert [p["path"] for p in r["pendentes"]] == ["sem titulo.md"]
    assert r["pendentes"][0]["tem_titulo"] is False and r["pendentes"][0]["tema"] == "ideias"
    assert r["temas"] == ["ideias", "viagens"]  # temas já em uso, sem nenhuma pasta themes/
    assert linker.scan(tmp_path, linker.Config(criar_titulos=False))["pendentes"] == []


def test_scan_batches(tmp_path):
    for i in range(5):
        mk(tmp_path, f"n{i}", f"N{i}")
    r = linker.scan(tmp_path, cfg(), offset=2, limit=2)
    assert r["total_pendentes"] == 5 and r["offset"] == 2 and [p["title"] for p in r["pendentes"]] == ["N2", "N3"]


# ---------- mapa ----------

def test_apply_mapping_writes_and_validates(tmp_path):
    themes(tmp_path, "linux")
    ok = mk(tmp_path, "a", "A")
    bad_theme = mk(tmp_path, "b", "B")
    outside = "../fora.md"
    mapping = {ok: {"tema": "linux", "palavras": ["Docker", "firewall"]},
               bad_theme: {"tema": "inexistente", "palavras": ["x"]},
               outside: {"tema": "linux", "palavras": []},
               "conversations/2026/05/nao-existe.md": {"tema": "linux", "palavras": []}}
    r = linker.apply_mapping(tmp_path, mapping, cfg(), dry_run=True)
    assert r["aplicadas"] == [ok] and len(r["rejeitadas"]) == 3
    assert read_meta((tmp_path / ok).read_text()) == (None, [])  # dry-run não grava
    linker.apply_mapping(tmp_path, mapping, cfg(), dry_run=False)
    assert read_meta((tmp_path / ok).read_text()) == ("linux", ["docker", "firewall"])
    assert read_meta((tmp_path / bad_theme).read_text()) == (None, [])
    assert not (tmp_path.parent / "fora.md").exists()


def test_apply_mapping_rejects_notes_outside_scope(tmp_path):
    plain(tmp_path, "conversations/ok.md", "# ok\n")
    plain(tmp_path, "fora/n.md", "# n\n")
    plain(tmp_path, ".obsidian/n.md", "# n\n")
    plain(tmp_path, "Theme Notes/Theme — a.md", "# moc\n")
    m = {p: {"tema": "a", "palavras": []} for p in ("conversations/ok.md", "fora/n.md", ".obsidian/n.md", "Theme Notes/Theme — a.md")}
    r = linker.apply_mapping(tmp_path, m, cfg(temas_livres=True), dry_run=True)
    assert r["aplicadas"] == ["conversations/ok.md"] and len(r["rejeitadas"]) == 3


def test_apply_mapping_free_themes_titles_and_optional_tema(tmp_path):
    novo = plain(tmp_path, "novo.md", "texto sem nada\n")
    com_tema = plain(tmp_path, "com tema.md", set_meta("# T\n", "viagens", ["x"]))
    sem_tema = plain(tmp_path, "sem tema.md", "texto\n")
    m = {novo: {"tema": "Meu Tema Novo", "palavras": ["a b"], "titulo": "Título X"},
         com_tema: {"palavras": ["y"]},
         sem_tema: {"palavras": ["z"]}}
    r = linker.apply_mapping(tmp_path, m, linker.Config(), dry_run=False)
    assert r["aplicadas"] == [novo, com_tema] and [x[0] for x in r["rejeitadas"]] == [sem_tema]
    t = (tmp_path / novo).read_text()
    assert t == ("---\ntema: meu-tema-novo\npalavras-chave: [a-b]\ntags:\n  - tema/meu-tema-novo\n  - kw/a-b\n---\n"
                 "# Título X\n\ntexto sem nada\n")
    assert read_meta((tmp_path / com_tema).read_text()) == ("viagens", ["y"])
    linker.apply_mapping(tmp_path, {novo: {"tema": "x", "palavras": [], "titulo": "Outro"}}, linker.Config(criar_titulos=False), dry_run=False)
    assert "# Título X" in (tmp_path / novo).read_text() and "# Outro" not in (tmp_path / novo).read_text()


# ---------- links ----------

def test_compute_links_by_rare_shared_keywords_and_theme(tmp_path):
    n1 = mk(tmp_path, "a", "A", tema="t", kws=["firewall", "portas", "geral"])
    n2 = mk(tmp_path, "b", "B", tema="t", kws=["firewall", "portas"])
    n3 = mk(tmp_path, "c", "C", tema="t", kws=["geral"])
    n4 = mk(tmp_path, "d", "D", tema="u", kws=["geral", "outra"])
    n5 = mk(tmp_path, "e", "E", tema="t", kws=["geral"])
    notes = linker.load_notes(tmp_path, cfg())
    links = linker.compute_links(notes, k=3, min_score=2.0)
    assert [r for r, _ in links[n1]] == [n2]            # só 'geral' compartilhado não basta
    assert [r for r, _ in links[n2]] == [n1]
    assert n3 not in links and n4 not in links and n5 not in links


def test_compute_links_skips_notes_without_keywords_and_respects_k(tmp_path):
    base = [mk(tmp_path, f"n{i}", f"N{i}", tema="t", kws=["raro", "outro"]) for i in range(5)]
    mk(tmp_path, "sem", "Sem", tema="t")
    links = linker.compute_links(linker.load_notes(tmp_path, cfg()), k=2, min_score=0.1)
    assert all(len(v) <= 2 for v in links.values())
    assert set(links) == set(base)


def test_compute_links_needs_two_shared_keywords(tmp_path):
    a = mk(tmp_path, "a", "A", tema="t", kws=["raro", "x1"])
    b = mk(tmp_path, "b", "B", tema="t", kws=["raro", "x2"])
    c = mk(tmp_path, "c", "C", tema="t", kws=["raro", "x1"])
    notes = linker.load_notes(tmp_path, cfg())
    links = linker.compute_links(notes, min_score=0.1)
    assert [r for r, _ in links[a]] == [c] and [r for r, _ in links[c]] == [a] and b not in links
    assert [r for r, _ in linker.compute_links(notes, min_score=0.1, min_shared=1)[a]][0] == c


def test_apply_links_is_idempotent_and_removes_stale_block(tmp_path):
    a = mk(tmp_path, "a", "A", tema="t", kws=["x", "y"])
    mk(tmp_path, "b", "B | com [pipe]", tema="t", kws=["x", "y"])
    notes = linker.load_notes(tmp_path, cfg())
    links = linker.compute_links(notes, min_score=0.1)
    r = linker.apply_links(tmp_path, notes, links, cfg(), dry_run=False)
    assert r["alteradas"] == 2
    ta = (tmp_path / a).read_text()
    assert START in ta and END in ta and "## Relacionadas" in ta
    assert "[[conversations/2026/05/b|B com pipe]]" in ta
    assert linker.apply_links(tmp_path, notes, links, cfg(), dry_run=False)["alteradas"] == 0
    assert (tmp_path / a).read_text() == ta
    r = linker.apply_links(tmp_path, notes, {}, cfg(), dry_run=False)  # sem relacionados: o bloco antigo sai
    assert r["alteradas"] == 2 and START not in (tmp_path / a).read_text()
    assert (tmp_path / a).read_text().endswith("\n") and "\n\n\n" not in (tmp_path / a).read_text()[-5:]


def test_apply_links_custom_section_title(tmp_path):
    a = mk(tmp_path, "a", "A", tema="t", kws=["x", "y"])
    mk(tmp_path, "b", "B", tema="t", kws=["x", "y"])
    c = cfg(secao_relacionadas="Veja também")
    notes = linker.load_notes(tmp_path, c)
    linker.apply_links(tmp_path, notes, linker.compute_links(notes, min_score=0.1), c, dry_run=False)
    assert "## Veja também\n" in (tmp_path / a).read_text() and "Relacionadas" not in (tmp_path / a).read_text()


# ---------- MOCs ----------

def test_build_mocs_replaces_only_conversas_section(tmp_path):
    themes(tmp_path, "t", "u")
    a = mk(tmp_path, "a", "Alfa", tema="t", month="2026/03")
    b = mk(tmp_path, "b", "Beta", tema="t", month="2026/04")
    moc_dir = tmp_path / "Theme Notes"
    moc_dir.mkdir()
    (moc_dir / "Theme — t.md").write_text(
        "---\ntags:\n  - tipo/tema\n---\n# Tema — t\n\n## Conversas\n\n- [[velho|Velho]]\n\n## Artifacts\n\n- [[art|Art]]\n")
    r = linker.build_mocs(tmp_path, cfg(), dry_run=False)
    t = (moc_dir / "Theme — t.md").read_text()
    assert "velho" not in t and "## Artifacts\n\n- [[art|Art]]" in t
    assert t.index("Alfa") < t.index("Beta") < t.index("## Artifacts")
    assert f"[[{a[:-3]}|Alfa]]" in t and f"[[{b[:-3]}|Beta]]" in t
    assert (moc_dir / "Theme — u.md").exists() is False  # tema sem notas não ganha MOC
    assert r["alterados"] == 1
    assert linker.build_mocs(tmp_path, cfg(), dry_run=False)["alterados"] == 0


def test_build_mocs_creates_missing(tmp_path):
    themes(tmp_path, "novo")
    mk(tmp_path, "a", "Alfa", tema="novo")
    linker.build_mocs(tmp_path, cfg(), dry_run=False)
    t = (tmp_path / "Theme Notes" / "Theme — novo.md").read_text()
    assert t.startswith("---\ntags:\n  - tipo/tema\n---\n# Tema — novo\n") and "## Conversas" in t and "Alfa" in t


def test_build_mocs_creates_folder_and_uses_config_names(tmp_path):
    plain(tmp_path, "n1.md", set_meta("# Um\n", "ideias", ["a", "b"]))
    plain(tmp_path, "x/n2.md", set_meta("# Dois\n", "ideias", ["a", "b"]))
    c = linker.Config(moc_dir="Mapas/Temas", moc_nome="MOC {tema}", moc_titulo="MOC: {tema}", moc_secao="Notas", moc_tag="tipo/moc")
    assert linker.build_mocs(tmp_path, c, dry_run=True)["alterados"] == 1 and not (tmp_path / "Mapas").exists()
    linker.build_mocs(tmp_path, c, dry_run=False)
    t = (tmp_path / "Mapas/Temas/MOC ideias.md").read_text()
    assert t.startswith("---\ntags:\n  - tipo/moc\n---\n# MOC: ideias\n") and "## Notas\n\n" in t
    assert "[[n1|Um]]" in t and "[[x/n2|Dois]]" in t
    assert not any("MOC" in n.rel for n in linker.load_notes(tmp_path, c))  # MOC não vira nota do próprio vault


# ---------- symlinks ----------

def test_sync_symlinks_adds_missing_and_removes_wrong_ones(tmp_path):
    themes(tmp_path, "t", "u")
    a = mk(tmp_path, "a", "A", tema="t")
    (tmp_path / "themes" / "u" / "a.md").symlink_to("../../" + a)           # tema antigo, agora errado
    (tmp_path / "themes" / "u" / "_memoria_x.md").symlink_to("../../x.md")   # prefixo _ nunca é mexido
    r = linker.sync_symlinks(tmp_path, cfg(), dry_run=False)
    assert (tmp_path / "themes" / "t" / "a.md").is_symlink()
    assert not (tmp_path / "themes" / "u" / "a.md").is_symlink()
    assert (tmp_path / "themes" / "u" / "_memoria_x.md").is_symlink()
    assert r == {"criados": 1, "removidos": 1}
    assert (tmp_path / "themes" / "t" / "a.md").read_text() == (tmp_path / a).read_text()


def test_symlinks_disabled_by_default_and_created_when_enabled(tmp_path):
    plain(tmp_path, "a.md", set_meta("# A\n", "t", []))
    plain(tmp_path, "x/a.md", set_meta("# A2\n", "t", []))  # mesmo nome em outra pasta
    assert linker.sync_symlinks(tmp_path, linker.Config(), dry_run=False) == {"criados": 0, "removidos": 0}
    assert not (tmp_path / "themes").exists()
    c = linker.Config(symlinks_dir="Por tema")
    r = linker.sync_symlinks(tmp_path, c, dry_run=False)
    assert r == {"criados": 2, "removidos": 0}
    names = sorted(p.name for p in (tmp_path / "Por tema" / "t").iterdir())
    assert names == ["a.md", "x__a.md"] and all((tmp_path / "Por tema" / "t" / n).is_symlink() for n in names)
    assert linker.sync_symlinks(tmp_path, c, dry_run=False) == {"criados": 0, "removidos": 0}
    assert not any("Por tema" in n.rel for n in linker.load_notes(tmp_path, c))


# ---------- backup ----------

def test_backup_creates_tarball_with_notes_and_generated_folders(tmp_path):
    import tarfile
    mk(tmp_path, "a", "A")
    plain(tmp_path, "Theme Notes/Theme — t.md", "# moc\n")
    plain(tmp_path, "fora/n.md", "# fora do escopo\n")
    dest = tmp_path / "out"
    p = linker.backup(tmp_path, cfg(), dest)
    assert p.exists() and p.suffixes[-2:] == [".tar", ".gz"] and p.parent == dest
    names = tarfile.open(p).getnames()
    assert any(n.endswith("conversations/2026/05/a.md") for n in names)
    assert any("Theme Notes" in n for n in names) and not any("fora" in n for n in names)


# ---------- CLI ----------

def write_cfg(vault, **kw):
    base = dict(pastas=["conversations"], symlinks_dir="themes", moc_dir="Theme Notes", moc_nome="Theme — {tema}",
                moc_titulo="Tema — {tema}", moc_secao="Conversas", temas_livres=False)
    base.update(kw)
    (vault / ".vault-link.json").write_text(json.dumps(base))


def test_cli_scan_prints_json_and_apply_defaults_to_dry_run(tmp_path, capsys):
    write_cfg(tmp_path)
    themes(tmp_path, "linux")
    a = mk(tmp_path, "a", "A")
    assert linker.main(["--vault", str(tmp_path), "scan"]) == 0
    assert json.loads(capsys.readouterr().out)["pendentes"][0]["path"] == a
    mp = tmp_path / "m.json"
    mp.write_text(json.dumps({a: {"tema": "linux", "palavras": ["x"]}}))
    assert linker.main(["--vault", str(tmp_path), "apply", "--mapa", str(mp)]) == 0
    assert "simulação" in capsys.readouterr().out
    assert read_meta((tmp_path / a).read_text()) == (None, [])


def test_cli_dry_run_previews_mapping_without_writing(tmp_path, capsys):
    write_cfg(tmp_path)
    themes(tmp_path, "t")
    a = mk(tmp_path, "a", "A")
    b = mk(tmp_path, "b", "B")
    mp = tmp_path / "m.json"
    mp.write_text(json.dumps({a: {"tema": "t", "palavras": ["raro", "outro"]}, b: {"tema": "t", "palavras": ["raro", "outro"]}}))
    assert linker.main(["--vault", str(tmp_path), "apply", "--mapa", str(mp), "--min-score", "0.1"]) == 0
    out = capsys.readouterr().out
    assert "links: 2 notas" in out and "MOCs: 1" in out and "symlinks: +2" in out
    assert read_meta((tmp_path / a).read_text()) == (None, []) and not (tmp_path / "Theme Notes").exists()


def test_cli_init_creates_config_and_end_to_end_on_vault_without_folders(tmp_path, capsys):
    v = tmp_path / "vault"
    v.mkdir()
    n1 = plain(v, "Docker.md", "Notas sobre docker e containers.\n")
    n2 = plain(v, "estudos/Compose.md", "# Compose\n\nDocker compose.\n")
    n3 = plain(v, "Receita.md", "Bolo de cenoura.\n")
    assert linker.main(["--vault", str(v), "init", "--temas", "tecnologia,cozinha"]) == 0
    assert linker.Config.carregar(v).temas == ["tecnologia", "cozinha"]
    mp = tmp_path / "m.json"
    mp.write_text(json.dumps({
        n1: {"tema": "tecnologia", "palavras": ["docker", "containers"], "titulo": "Docker"},
        n2: {"tema": "tecnologia", "palavras": ["docker", "containers"]},
        n3: {"tema": "cozinha", "palavras": ["bolo", "receita"], "titulo": "Receita de bolo"}}))
    bk = tmp_path / "bk"
    assert linker.main(["--vault", str(v), "apply", "--mapa", str(mp), "--min-score", "0.1", "--write", "--backup-dir", str(bk)]) == 0
    capsys.readouterr()
    t1 = (v / n1).read_text()
    assert t1.startswith("---\ntema: tecnologia\npalavras-chave: [docker, containers]\nrelacionadas:\n")
    assert "tags:\n  - tema/tecnologia\n  - kw/docker\n  - kw/containers\n---\n# Docker\n" in t1
    assert read_related(t1) == ["[[estudos/Compose|Compose]]"] and START not in t1
    assert (v / "Receita.md").read_text().count("# Receita de bolo") == 1 and "relacionadas" not in (v / "Receita.md").read_text()
    moc = (v / "Temas" / "Tema — tecnologia.md").read_text()
    assert "[[Docker|Docker]]" in moc and "[[estudos/Compose|Compose]]" in moc
    assert (v / "Temas" / "Tema — cozinha.md").exists() and not (v / "themes").exists()
    assert len(list(bk.glob("*.tar.gz"))) == 1
    assert linker.main(["--vault", str(v), "apply", "--min-score", "0.1"]) == 0
    out = capsys.readouterr().out
    assert "links: 0 notas" in out and "MOCs: 0" in out and linker.scan(v, linker.Config.carregar(v))["total_pendentes"] == 0


def test_apply_links_as_property_migrates_old_body_block_and_is_idempotent(tmp_path):
    c = cfg(relacionadas_em="propriedade")
    a = mk(tmp_path, "a", "A", tema="t", kws=["x", "y"])
    b = mk(tmp_path, "b", 'B "aspas" | [x]', tema="t", kws=["x", "y"])
    old = f"\n{START}\n## Relacionadas\n\n- [[velho|Velho]]\n{END}\n"
    (tmp_path / a).write_text((tmp_path / a).read_text() + old)
    notes = linker.load_notes(tmp_path, c)
    links = linker.compute_links(notes, min_score=0.1)
    assert linker.apply_links(tmp_path, notes, links, c, dry_run=True)["alteradas"] == 2
    assert START in (tmp_path / a).read_text()                       # simulação não grava
    assert linker.apply_links(tmp_path, notes, links, c, dry_run=False)["alteradas"] == 2
    ta, tb = (tmp_path / a).read_text(), (tmp_path / b).read_text()
    assert START not in ta and "Velho" not in ta and "## Relacionadas" not in ta
    assert read_related(ta) == ["[[conversations/2026/05/b|B 'aspas' x]]"]
    assert read_related(tb) == ["[[conversations/2026/05/a|A]]"] and '\\' not in tb.split("---")[1]
    assert linker.apply_links(tmp_path, notes, links, c, dry_run=False)["alteradas"] == 0
    assert read_meta(ta) == ("t", ["x", "y"])
    assert linker.apply_links(tmp_path, notes, {}, c, dry_run=False)["alteradas"] == 2   # sem vizinhos: propriedade some
    assert read_related((tmp_path / a).read_text()) == [] and "relacionadas" not in (tmp_path / a).read_text()


def test_apply_links_switching_back_to_body_removes_property(tmp_path):
    a = mk(tmp_path, "a", "A", tema="t", kws=["x", "y"])
    mk(tmp_path, "b", "B", tema="t", kws=["x", "y"])
    p = cfg(relacionadas_em="propriedade")
    notes = linker.load_notes(tmp_path, p)
    links = linker.compute_links(notes, min_score=0.1)
    linker.apply_links(tmp_path, notes, links, p, dry_run=False)
    assert read_related((tmp_path / a).read_text())
    c = cfg(relacionadas_em="corpo")
    linker.apply_links(tmp_path, linker.load_notes(tmp_path, c), links, c, dry_run=False)
    t = (tmp_path / a).read_text()
    assert read_related(t) == [] and START in t and "[[conversations/2026/05/b|B]]" in t


def test_apply_links_custom_property_name(tmp_path):
    a = mk(tmp_path, "a", "A", tema="t", kws=["x", "y"])
    mk(tmp_path, "b", "B", tema="t", kws=["x", "y"])
    c = cfg(relacionadas_em="propriedade", prop_relacionadas="veja-tambem")
    notes = linker.load_notes(tmp_path, c)
    linker.apply_links(tmp_path, notes, linker.compute_links(notes, min_score=0.1), c, dry_run=False)
    assert read_related((tmp_path / a).read_text(), "veja-tambem") == ["[[conversations/2026/05/b|B]]"]
