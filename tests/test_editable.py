from __future__ import annotations

from pathlib import Path

import pytest

from bl import config as bl_config
from bl import editable, utils
from bl.types import ProjectSpec
from tests.test_frozen_processor import _init_test_repo, _run_git


@pytest.mark.asyncio
async def test_remove_locking_pre_commit_removes_bl_precommit_hook(monkeypatch, tmp_path: Path) -> None:
    module_path = tmp_path / "repo"
    hook = module_path / ".git" / "hooks" / "pre-commit"
    hook.parent.mkdir(parents=True)
    hook.write_text("#!/bin/sh\n# bl-precommit\n")

    async def fake_run(*args):
        assert args == ("grep", "bl-precommit", str(hook))
        return 0, f"{hook}:# bl-precommit\n", ""

    monkeypatch.setattr(utils, "run", fake_run)

    result = await editable.remove_locking_pre_commit(module_path)

    assert result == (0, f"{hook}:# bl-precommit\n", "")
    assert not hook.exists()


@pytest.mark.asyncio
async def test_make_editable_fetches_full_repo_removes_hook_and_writes_state(monkeypatch, tmp_path: Path) -> None:
    workdir = tmp_path / "project" / "odoo"
    module_path = workdir / "external-src" / "test-repo"
    module_path.parent.mkdir(parents=True)
    remote, _, _ = _init_test_repo(tmp_path)
    _run_git(remote, "branch", "feature")
    _run_git(module_path.parent, "clone", "--single-branch", "--filter=blob:none", remote.as_uri(), module_path.name)
    _run_git(module_path, "remote", "add", "upstream", remote.as_uri())
    _run_git(module_path, "sparse-checkout", "init", "--cone")
    hook = module_path / ".git" / "hooks" / "pre-commit"
    utils.add_locking_pre_commit("test-repo", module_path)
    spec = workdir / "spec.yaml"
    spec.write_text("test-repo: {}\n")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))

    await editable.make_editable("test-repo", spec, workdir)

    branches = _run_git(module_path, "for-each-ref", "--format=%(refname:short)", "refs/remotes").splitlines()
    assert "upstream/feature" in branches
    assert _run_git(module_path, "config", "--bool", "core.sparseCheckout") == "false"
    config_keys = _run_git(module_path, "config", "--local", "--name-only", "--list").splitlines()
    assert "extensions.partialclone" not in config_keys
    assert "remote.origin.partialclonefilter" not in config_keys
    assert not hook.exists()
    config = bl_config.load_config("project")
    assert config["editable"]["test-repo"] == "True"
    assert "origin/feature" in branches
    assert "remote.origin.promisor" not in config_keys


def test_remove_editable_deletes_only_requested_saved_status(monkeypatch, tmp_path: Path) -> None:
    workdir = tmp_path / "project" / "odoo"
    project_spec = ProjectSpec({}, workdir)

    monkeypatch.setattr(editable, "load_spec_file", lambda spec, frozen, wd, overrides: project_spec)
    monkeypatch.setattr(bl_config, "xdg_config_home", lambda: tmp_path / "xdg")

    config = bl_config.load_config("project")
    config["editable"] = {"test-repo": "True", "other-repo": "True"}
    bl_config.write_config("project", config)

    assert editable.remove_editable("test-repo", tmp_path / "spec.yaml", workdir) is True

    config = bl_config.load_config("project")
    assert "test-repo" not in config["editable"]
    assert config["editable"]["other-repo"] == "True"


def test_remove_editable_is_idempotent_and_removes_empty_section(monkeypatch, tmp_path: Path) -> None:
    workdir = tmp_path / "project" / "odoo"
    project_spec = ProjectSpec({}, workdir)

    monkeypatch.setattr(editable, "load_spec_file", lambda spec, frozen, wd, overrides: project_spec)
    monkeypatch.setattr(bl_config, "xdg_config_home", lambda: tmp_path / "xdg")

    config = bl_config.load_config("project")
    config["editable"] = {"test-repo": "True"}
    bl_config.write_config("project", config)

    assert editable.remove_editable("test-repo", tmp_path / "spec.yaml", workdir) is True
    assert "editable" not in bl_config.load_config("project")
    assert editable.remove_editable("test-repo", tmp_path / "spec.yaml", workdir) is False
