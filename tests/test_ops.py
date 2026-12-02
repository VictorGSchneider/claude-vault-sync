from claude_vault_sync import ops


class Fake:
    def get_org_id(self):
        return "org"

    def list_conversations(self, org):
        return []

    def get_conversation(self, org, uuid):
        raise AssertionError("não deveria buscar")

    def list_projects(self, org):
        return []

    def get_memory(self, org, project_uuid=None):
        return {"memory": "**Work context**\n\nX", "controls": ["c1"], "controls_version": "v1", "updated_at": "2026-12-01T00:00:00+00:00"}


def test_do_sync_runs_conversations_and_web_memory(tmp_path):
    (tmp_path / "vault/conversations").mkdir(parents=True)
    r, m = ops.do_sync(50, False, tmp_path / "vault", tmp_path / "st.json", tmp_path / "s", client=Fake())
    assert r.new == 0 and m.new == 2
    assert (tmp_path / "vault/memory/web/conta/Memória.md").exists()
    assert (tmp_path / "vault/memory/web/conta/Controles.md").exists()
