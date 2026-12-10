import pytest

from claude_vault_sync.web_memory import run_web_memory_sync

ACC = {"memory": "**Work context**\n\nTexto da conta.", "controls": ["Seja direto.", "Use PT-BR."],
       "controls_version": "v1:squire:aaa",
       "updated_at": "2026-11-29T20:40:51.870776+00:00"}
PROJ = {"memory": "**Purpose**\n\nMemória de exemplo.", "controls": ["Tom acolhedor."], "controls_version": "v1:squire:bbb", "updated_at": "2026-09-03T10:00:00+00:00"}
EMPTY = {"memory": "", "controls": [], "updated_at": None}


class Fake:
    def __init__(self, acc=ACC, projs=None):
        self.acc, self.projs = acc, projs or {}
        self.calls = []
        self.docs, self.instructions = {}, {}

    def list_projects(self, org):
        return [{"uuid": u, "name": n, "archived_at": None} for u, (n, _) in self.projs.items()]

    def get_project(self, org, project_uuid):
        return {"prompt_template": self.instructions.get(project_uuid, "")}

    def list_project_docs(self, org, project_uuid):
        return self.docs.get(project_uuid, [])

    def get_memory(self, org, project_uuid=None):
        self.calls.append(project_uuid)
        return self.acc if project_uuid is None else self.projs[project_uuid][1]


@pytest.fixture
def vault(tmp_path):
    return tmp_path


P1 = "11111111-aaaa-bbbb-cccc-000000000001"
P2 = "22222222-aaaa-bbbb-cccc-000000000002"


def test_account_memory_and_controls_written_with_tags_and_folders(vault):
    r = run_web_memory_sync(Fake(), "org", vault)
    base = vault / "memory/web/conta"
    mem, ctl = (base / "Memória.md").read_text(), (base / "Controles.md").read_text()
    assert r.new == 2
    for t in ("  - tipo/memoria", "  - origem/web", "  - memoria/conta", "  - memoria/conteudo"):
        assert t in mem
    assert "  - memoria/controles" in ctl and "memoria/conteudo" not in ctl
    assert "atualizada: 2026-11-29T20:40:51.870776+00:00" in mem
    assert "**Work context**\n\nTexto da conta." in mem
    assert "versao: v1:squire:aaa" in ctl and "atualizada:" not in ctl
    assert "## Controle 1\n\nSeja direto." in ctl and "## Controle 2\n\nUse PT-BR." in ctl


def test_project_notes_in_own_folder_with_project_tag(vault):
    run_web_memory_sync(Fake(projs={P1: ("Projeto Alfa", PROJ), P2: ("Projeto Vazio", EMPTY)}), "org", vault)
    d = vault / "memory/web/projetos/projeto-alfa"
    mem = (d / "Memória.md").read_text()
    assert "  - memoria/projeto" in mem and "  - projeto/projeto-alfa" in mem and "projeto: Projeto Alfa" in mem
    assert "Memória de exemplo." in mem and "Tom acolhedor." in (d / "Controles.md").read_text()
    assert not (vault / "memory/web/projetos/projeto-vazio").exists()  # sem memória nem controles


def test_second_run_noop_and_change_updates(vault):
    fake = Fake(projs={P1: ("Projeto Alfa", PROJ)})
    run_web_memory_sync(fake, "org", vault)
    r2 = run_web_memory_sync(fake, "org", vault)
    assert (r2.new, r2.updated, r2.skipped) == (0, 0, 4)
    fake.acc = dict(ACC, memory="**Work context**\n\nMudou.", updated_at="2026-12-02T00:00:00+00:00")
    r3 = run_web_memory_sync(fake, "org", vault)
    assert (r3.updated, r3.skipped) == (1, 3)
    assert "Mudou." in (vault / "memory/web/conta/Memória.md").read_text()


def test_dry_run_writes_nothing(vault):
    r = run_web_memory_sync(Fake(), "org", vault, dry_run=True)
    assert r.new == 2 and not (vault / "memory").exists()


def test_does_not_touch_legacy_export_files_or_delete(vault):
    legacy = vault / "memory/claude-legacy-memory.md"
    legacy.parent.mkdir(parents=True)
    legacy.write_text("export antigo")
    fake = Fake(projs={P1: ("Projeto Alfa", PROJ)})
    run_web_memory_sync(fake, "org", vault)
    fake.projs = {}
    run_web_memory_sync(fake, "org", vault)
    assert legacy.read_text() == "export antigo"
    assert (vault / "memory/web/projetos/projeto-alfa/Memória.md").exists()


def test_project_docs_and_instructions_are_synced_without_losing_note_metadata(vault):
    fake = Fake(projs={P1: ("Projeto Alfa", EMPTY)})
    fake.docs = {P1: [{"file_name": "Cidades Inteligentes.md", "content": "# Cidades\n"},
                      {"file_name": "vazio.md", "content": ""},
                      {"file_name": "../../fora", "content": "x"}]}
    fake.instructions = {P1: "Responda em PT-BR."}
    d = vault / "projects/projeto-alfa"
    (d / "knowledge").mkdir(parents=True)
    doc = d / "knowledge/cidades-inteligentes.md"
    doc.write_text("")
    run_web_memory_sync(fake, "org", vault)
    assert doc.read_text() == "# Cidades\n"
    assert "Responda em PT-BR." in (d / "Instruções.md").read_text()
    assert sorted(x.name for x in (d / "knowledge").iterdir()) == ["cidades-inteligentes.md", "fora.md"]
    doc.write_text("---\ntema: cidades\ntags:\n  - tema/cidades\n---\n# Cidades\n")
    run_web_memory_sync(fake, "org", vault)
    assert "tema: cidades" in doc.read_text()
    r = run_web_memory_sync(fake, "org", vault)
    assert r.updated == 0
