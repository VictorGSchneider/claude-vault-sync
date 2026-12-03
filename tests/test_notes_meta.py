from claude_vault_sync.notes_meta import (END, START, ensure_title, get_block, has_title, keep_meta, read_meta, read_related,
                                          set_meta, set_props, set_related)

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


def test_set_meta_creates_front_matter_when_missing():
    out = set_meta("# só texto\n", "a", ["x y"])
    assert out == "---\ntema: a\npalavras-chave: [x-y]\ntags:\n  - tema/a\n  - kw/x-y\n---\n# só texto\n"
    assert set_meta("# só texto\n") == "# só texto\n"  # nada a gravar, nada criado


def test_set_meta_handles_inline_and_string_tags():
    for line in ("tags: [velha, outra]", "tags: velha, outra", "tags: velha outra", "tags: '#velha', outra"):
        out = set_meta(f"---\n{line}\ntitle: T\n---\ncorpo\n", "a", ["x"])
        assert "tags:\n  - tema/a\n  - kw/x\n  - velha\n  - outra\n" in out, line
        assert "title: T\n" in out and out.endswith("---\ncorpo\n")


def test_set_meta_handles_unindented_list_and_front_matter_without_tags():
    out = set_meta("---\ntags:\n- velha\n- tema/antigo\n---\nc\n", "a", [])
    assert "tags:\n  - tema/a\n  - velha\n" in out and "antigo" not in out
    out = set_meta("---\ntitle: T\n---\nc\n", "a", ["x"])
    assert out == "---\ntema: a\npalavras-chave: [x]\ntags:\n  - tema/a\n  - kw/x\ntitle: T\n---\nc\n"


def test_set_meta_custom_names():
    out = set_meta(BASE, "a", ["x"], prop_tema="topic", prop_palavras="keywords", tag_tema="t", tag_palavra="k")
    assert "topic: a\nkeywords: [x]\n" in out and "  - t/a\n  - k/x\n" in out
    assert read_meta(out, "topic", "keywords") == ("a", ["x"])
    assert set_meta(out, "b", ["y"], prop_tema="topic", prop_palavras="keywords", tag_tema="t", tag_palavra="k").count("t/") == 1


def test_has_title_and_ensure_title():
    assert has_title("# T\n\ncorpo") and has_title("---\ntags:\n  - a\n---\n\n# T\n")
    assert has_title("---\ntitle: T\n---\ncorpo\n")
    assert not has_title("corpo\n# depois\n") and not has_title("---\ntags: []\n---\ncorpo\n")
    assert ensure_title("corpo\n", "Meu título") == "# Meu título\n\ncorpo\n"
    assert ensure_title("---\ntags: []\n---\ncorpo\n", "T") == "---\ntags: []\n---\n# T\n\ncorpo\n"
    assert ensure_title("# Já tem\n", "T") == "# Já tem\n"


def test_keep_meta_restores_after_rewrite():
    old = set_meta(BASE, "a", ["x"]) + f"\n{START}\n## Relacionadas\n\n- [[n|N]]\n{END}\n"
    new = keep_meta(old, BASE.replace("corpo", "corpo novo"))
    assert read_meta(new) == ("a", ["x"])
    assert "corpo novo" in new and get_block(new) == get_block(old) and get_block(new)


def test_keep_meta_noop_without_metadata():
    assert keep_meta(BASE, BASE + "x") == BASE + "x"


def test_set_props_adds_and_replaces_scalars():
    out = set_props(BASE, {"criada": "2026-01-02T00:04:05", "uuid": "abc"})
    assert "data: 2026-01-02\ncriada: 2026-01-02T00:04:05\nuuid: abc\n---\n# Título" in out
    again = set_props(out, {"uuid": "xyz", "criada": "2026-01-02T00:04:05"})
    assert again.count("uuid:") == 1 and "uuid: xyz" in again and again.count("criada:") == 1
    assert set_props(again, {"uuid": "xyz"}) == again
    assert set_props("# sem fm\n", {"a": "1"}) == "---\na: 1\n---\n# sem fm\n"
    assert set_props(BASE, {}) == BASE


def test_set_related_roundtrip_and_removal():
    links = ["[[a/b|B]]", "[[c|C com espaço]]"]
    out = set_related(BASE, links)
    assert 'relacionadas:\n  - "[[a/b|B]]"\n  - "[[c|C com espaço]]"\ntags:\n' in out
    assert read_related(out) == links
    assert set_related(out, links) == out                      # idempotente
    assert read_related(set_related(out, ["[[x|X]]"])) == ["[[x|X]]"]
    cleared = set_related(out, [])
    assert "relacionadas" not in cleared and cleared == BASE
    assert set_related(BASE, []) == BASE
    assert read_related("# sem fm\n") == [] and set_related("# t\n", ["[[a|A]]"]).startswith('---\nrelacionadas:\n  - "[[a|A]]"\n---\n# t')


def test_set_related_custom_name_and_tags_untouched():
    out = set_related(set_meta(BASE, "a", ["x"]), ["[[n|N]]"], prop="see-also")
    assert read_related(out, "see-also") == ["[[n|N]]"] and read_related(out) == []
    assert read_meta(out) == ("a", ["x"]) and "  - tema/a\n  - kw/x\n  - tipo/conversa\n" in out


def test_keep_meta_restores_related_property():
    old = set_related(set_meta(BASE, "a", ["x"]), ["[[n|N]]"])
    new = keep_meta(old, BASE.replace("corpo", "novo"))
    assert read_related(new) == ["[[n|N]]"] and read_meta(new) == ("a", ["x"]) and "novo" in new
    assert keep_meta(old, set_related(BASE, ["[[z|Z]]"])).count("relacionadas:") == 1  # não duplica se a nota nova já tem


BLOCK = "---\ntema: a\npalavras-chave:\n  - x\n  - y\ntags:\n  - tipo/conversa\n---\ncorpo\n"


def test_keywords_in_block_form_are_read_and_replaced_cleanly():
    """O Obsidian reescreve listas do front matter em várias linhas; as duas formas têm que valer."""
    assert read_meta(BLOCK) == ("a", ["x", "y"])
    out = set_meta(BLOCK, "a", ["z"])
    assert read_meta(out) == ("a", ["z"]) and "  - x\n" not in out and "  - y\n" not in out and out.count("palavras-chave") == 1
    again = set_meta(BLOCK)  # sem argumentos: mantém o que já tem, em forma normalizada
    assert read_meta(again) == ("a", ["x", "y"]) and "palavras-chave: [x, y]\n" in again


def test_keywords_unquoted_comma_and_quoted_forms():
    assert read_meta("---\npalavras-chave: x, y\n---\n")[1] == ["x", "y"]
    assert read_meta('---\npalavras-chave:\n  - "x"\n  - \'y\'\n---\n')[1] == ["x", "y"]
    assert read_meta("---\npalavras-chave: []\n---\n")[1] == []


def test_keep_meta_survives_obsidian_reformatting():
    old = BLOCK + f"\n{START}\n## R\n{END}\n"
    new = keep_meta(old, "---\ntags:\n  - tipo/conversa\n---\n# T\n")
    assert read_meta(new) == ("a", ["x", "y"])


QUOTED = f'---\ntags: []\n---\n# T\n\nUm trecho de código: `START = "{START}"` e `END = "{END}"` na mesma conversa.\n\ncorpo\n'


def test_markers_quoted_inside_text_are_not_a_block():
    """Conversas sobre o próprio vault-link citam os marcadores; só vale marcador sozinho na linha."""
    assert get_block(QUOTED) == ""
    assert keep_meta(QUOTED, QUOTED + "x") == QUOTED + "x"
    both_on_one_line = f"# T\n\n{START} {END}\n"
    assert get_block(both_on_one_line) == ""


def test_real_block_on_own_lines_still_found_even_after_quoted_text():
    real = f"{START}\n## Relacionadas\n\n- [[a|A]]\n{END}"
    text = QUOTED + "\n" + real + "\n"
    assert get_block(text) == real
