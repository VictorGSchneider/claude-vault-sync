from pathlib import Path

import pytest

from claude_vault_sync.memory_sync import project_name, run_memory_sync

FM = "---\nname: x\ndescription: d\nmetadata:\n  type: project\n---\n\nCorpo da memória.\n"


@pytest.fixture
def env(tmp_path):
    proj = tmp_path / "projects"
    mem = proj / "-home-user-Repos-app" / "memory"
    mem.mkdir(parents=True)
    (mem / "project_x.md").write_text(FM)
    (mem / "MEMORY.md").write_text("- [X](project_x.md) — nota\n")
    (proj / "-home-user-Documents-sem-memoria").mkdir()
    vault = tmp_path / "vault"
    vault.mkdir()
    return proj, vault


def dest(vault, name="Repos-app"):
    return vault / "memory" / "code" / name


HOME = Path("/home/user")


def test_project_name_mapping():
    assert project_name("-home-user", HOME) == "home"
    assert project_name("-home-user-Repos-app", HOME) == "Repos-app"
    assert project_name("-srv-outro-lugar", HOME) == "srv-outro-lugar"  # fora do HOME: só tira o '-' inicial


def test_mirrors_with_tags_fonte_and_preserves_body(env):
    proj, vault = env
    r = run_memory_sync(proj, vault, home=HOME)
    t = (dest(vault) / "project_x.md").read_text()
    assert r.new == 2 and t.startswith("---\n") and "Corpo da memória." in t
    assert "  - tipo/memoria" in t and "  - origem/code" in t
    assert "fonte: ~/.claude/projects/-home-user-Repos-app/memory/project_x.md" in t
    assert "name: x" in t and "metadata:\n  type: project" in t


def test_file_without_front_matter_gets_one(env):
    proj, vault = env
    run_memory_sync(proj, vault, home=HOME)
    t = (dest(vault) / "MEMORY.md").read_text()
    assert t.startswith("---\ntags:\n") and "- [X](project_x.md) — nota" in t


def test_second_run_is_noop_and_source_change_updates(env):
    proj, vault = env
    run_memory_sync(proj, vault, home=HOME)
    r2 = run_memory_sync(proj, vault, home=HOME)
    assert (r2.new, r2.updated, r2.skipped) == (0, 0, 2)
    (proj / "-home-user-Repos-app/memory/project_x.md").write_text(FM + "nova linha\n")
    r3 = run_memory_sync(proj, vault, home=HOME)
    assert (r3.updated, r3.skipped) == (1, 1)
    assert "nova linha" in (dest(vault) / "project_x.md").read_text()


def test_dry_run_writes_nothing(env):
    proj, vault = env
    r = run_memory_sync(proj, vault, dry_run=True, home=HOME)
    assert r.new == 2 and not (vault / "memory").exists()


def test_never_deletes_vault_file_when_source_disappears(env):
    proj, vault = env
    run_memory_sync(proj, vault, home=HOME)
    (proj / "-home-user-Repos-app/memory/project_x.md").unlink()
    run_memory_sync(proj, vault, home=HOME)
    assert (dest(vault) / "project_x.md").exists()
