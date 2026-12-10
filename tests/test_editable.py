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
@pytest.mark.parametrize("remotes", [("origin",), ("oca",), ("oca", "upstream")], ids=["origin", "oca", "multiple"])
async def test_make_editable_fetches_full_repo_removes_hook_and_writes_state(
    monkeypatch, tmp_path: Path, remotes
) -> None:
    workdir = tmp_path / "project" / "odoo"
    module_path = workdir / "external-src" / "test-repo"
    module_path.parent.mkdir(parents=True)
    remote, _, _ = _init_test_repo(tmp_path)
    _run_git(remote, "branch", "feature")
    depth_args = [] if remotes == ("origin",) else ["--depth=1"]
    _run_git(
        module_path.parent,
        "clone",
        "--origin",
        remotes[0],
        "--single-branch",
        *depth_args,
        "--filter=blob:none",
        remote.as_uri(),
        module_path.name,
    )
    pull_refspec = f"+refs/pull/*:refs/remotes/{remotes[0]}/pull/*"
    _run_git(module_path, "config", "--add", f"remote.{remotes[0]}.fetch", pull_refspec)
    _run_git(module_path, "switch", "-c", "merged")
    for remote_name in remotes[1:]:
        _run_git(module_path, "remote", "add", "-t", "main", remote_name, remote.as_uri())
        _run_git(module_path, "config", f"remote.{remote_name}.promisor", "true")
        _run_git(module_path, "config", f"remote.{remote_name}.partialclonefilter", "blob:none")
    _run_git(module_path, "sparse-checkout", "init", "--cone")
    hook = module_path / ".git" / "hooks" / "pre-commit"
    utils.add_locking_pre_commit("test-repo", module_path)
    spec = workdir / "spec.yaml"
    spec.write_text("test-repo: {}\n")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))

    await editable.make_editable("test-repo", spec, workdir)

    branches = _run_git(module_path, "for-each-ref", "--format=%(refname:short)", "refs/remotes").splitlines()
    assert _run_git(module_path, "rev-parse", "--is-shallow-repository") == "false"
    objects = _run_git(module_path, "rev-list", "--objects", "--all", "--missing=print")
    assert not any(line.startswith("?") for line in objects.splitlines())
    assert _run_git(module_path, "config", "--bool", "core.sparseCheckout") == "false"
    config_keys = _run_git(module_path, "config", "--local", "--name-only", "--list").splitlines()
    assert "extensions.partialclone" not in config_keys
    assert pull_refspec in _run_git(module_path, "config", "--get-all", f"remote.{remotes[0]}.fetch").splitlines()
    for remote_name in remotes:
        assert f"{remote_name}/feature" in branches
        assert f"remote.{remote_name}.partialclonefilter" not in config_keys
        assert f"remote.{remote_name}.promisor" not in config_keys
    assert not hook.exists()
    config = bl_config.load_config("project")
    assert config["editable"]["test-repo"] == "True"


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
