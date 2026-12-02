from claude_vault_sync.notes_meta import END, START, get_block, keep_meta, read_meta, set_meta

BASE = "---\ntags:\n  - tipo/conversa\n  - origem/web\ndata: 2026-01-02\n---\n# Título\n\ncorpo\n"


def test_set_meta_adds_tema_keywords_and_tags():
    out = set_meta(BASE, "linux-e-sistemas", ["Docker", "Firewall de Rede"])
    assert out.startswith("---\ntema: linux-e-sistemas\npalavras-chave: [docker, firewall-de-rede]\ntags:\n")
    assert "  - tema/linux-e-sistemas\n  - kw/docker\n  - kw/firewall-de-rede\n  - tipo/conversa\n" in out
    assert out.endswith("# Título\n\ncorpo\n")
    assert read_meta(out) == ("linux-e-sistemas", ["docker", "firewall-de-rede"])


def test_set_meta_is_idempotent_and_replaces():
    once = set_meta(BASE, "a", ["x", "y"])
    assert set_meta(once, "a", ["x", "y"]) == once
    twice = set_meta(once, "b", ["z"])
    assert read_meta(twice) == ("b", ["z"])
    assert "tema/a" not in twice and "kw/x" not in twice


def test_set_meta_keeps_current_when_not_given():
    once = set_meta(BASE, "a", ["x"])
    assert read_meta(set_meta(once, None, ["w"])) == ("a", ["w"])
    assert read_meta(set_meta(once, "c", None)) == ("c", ["x"])


def test_set_meta_dedupes_and_drops_empty_keywords():
    assert read_meta(set_meta(BASE, "a", ["x", "X", "", "  ", "!!!"]))[1] == ["x"]


def test_read_meta_without_front_matter():
    assert read_meta("# só texto\n") == (None, [])
    assert set_meta("# só texto\n", "a", ["x"]) == "# só texto\n"


def test_keep_meta_restores_after_rewrite():
    old = set_meta(BASE, "a", ["x"]) + f"\n{START}\n## Relacionadas\n\n- [[n|N]]\n{END}\n"
    new = keep_meta(old, BASE.replace("corpo", "corpo novo"))
    assert read_meta(new) == ("a", ["x"])
    assert "corpo novo" in new and get_block(new) == get_block(old) and get_block(new)


def test_keep_meta_noop_without_metadata():
    assert keep_meta(BASE, BASE + "x") == BASE + "x"
