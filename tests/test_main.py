from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import AsyncMock, Mock

import copier
import pytest

import bl
import bl.__main__ as bl_main
from bl import commands
from tests.test_frozen_processor import _init_test_repo, _run_git


@pytest.fixture
def run_cli(monkeypatch):
    monkeypatch.setattr(commands, "setup_logging", lambda level: None)

    def run(*args):
        monkeypatch.setattr(sys, "argv", ["bl", *args])
        bl_main.run()

    return run


def test_check_last_version_queries_pip_and_warns_when_older(monkeypatch, capsys):
    def fake_run(args, *, capture_output):
        assert capture_output
        assert args == [sys.executable, "-m", "pip", "index", "versions", "--json", "bl-odoo"]
        return subprocess.CompletedProcess(args, 0, stdout=b'{"versions": ["9.9.9"]}')

    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.setattr(bl, "__version__", "0.0.1")

    assert commands.check_last_version() is False
    output = " ".join(capsys.readouterr().out.split())
    assert "Yours is 0.0.1" in output
    assert "Last is 9.9.9" in output


def test_init_copies_template_without_checking_version(monkeypatch, run_cli):
    copy = Mock()
    monkeypatch.setattr(copier, "run_copy", copy)
    monkeypatch.setattr(commands, "check_last_version", lambda: pytest.fail("Unexpected version check"))

    with pytest.raises(SystemExit) as exc:
        run_cli("init", "dest")

    assert exc.value.code == 0
    copy.assert_called_once_with("https://github.com/akretion/docky-odoo-template-shared", Path("dest"))


def test_run_dispatches_edit_command(monkeypatch, tmp_path: Path, run_cli):
    spec = tmp_path / "spec.yaml"
    spec.write_text("test-repo: {}\n")
    make_editable = AsyncMock()
    monkeypatch.setattr(commands, "make_editable", make_editable)

    run_cli("edit", "test-repo", "-c", str(spec), "-w", str(tmp_path))

    make_editable.assert_awaited_once_with(Path("test-repo"), spec, tmp_path)


def test_edit_exits_with_failure_when_remote_cannot_be_fetched(monkeypatch, tmp_path, run_cli):
    workdir = tmp_path / "project" / "odoo"
    checkout = workdir / "external-src" / "test-repo"
    checkout.mkdir(parents=True)
    _run_git(checkout, "init", "-b", "main")
    _run_git(checkout, "remote", "add", "oca", (tmp_path / "missing-repo").as_uri())
    spec = workdir / "spec.yaml"
    spec.write_text("test-repo: {}\n")
    config_home = tmp_path / "config"
    monkeypatch.setenv("XDG_CONFIG_HOME", str(config_home))

    with pytest.raises(SystemExit) as exc:
        run_cli("edit", "test-repo", "-c", str(spec))

    assert exc.value.code == 1
    assert not (config_home / "bl" / "project" / "config.ini").exists()


@pytest.mark.parametrize(
    "relative_directory",
    ["external-src/test-repo", "external-src/test-repo/module", "external-src/test-repo/module/models/deep"],
)
def test_edit_dot_makes_containing_repo_editable(monkeypatch, tmp_path, relative_directory, run_cli):
    from bl import config as bl_config
    from bl import editable

    project = tmp_path / "project" / "odoo"
    directory = project / relative_directory
    directory.mkdir(parents=True)
    (project / "spec.yaml").write_text("test-repo: {}\nother-repo: {}\n")
    calls = []

    async def fake_run_git(*args, cwd):
        calls.append((args, cwd))
        return 0, "", ""

    async def fake_remove_hook(path):
        calls.append(("remove-hook", path))
        return 0, "", ""

    monkeypatch.chdir(directory)
    monkeypatch.setattr(editable, "run_git", fake_run_git)
    monkeypatch.setattr(editable, "remove_locking_pre_commit", fake_remove_hook)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))

    run_cli("edit", ".")

    assert calls
    assert all(path == project / "external-src" / "test-repo" for _, path in calls)
    assert ("remove-hook", project / "external-src" / "test-repo") in calls
    assert dict(bl_config.load_config("project")["editable"]) == {"test-repo": "True"}


@pytest.mark.parametrize("explicit_config", [False, True])
def test_edit_dot_respects_target_folder_and_explicit_options(monkeypatch, tmp_path, explicit_config, run_cli):
    project = tmp_path / "project"
    directory = project / "custom" / "checkout" / "module"
    directory.mkdir(parents=True)
    spec = tmp_path / "custom.yaml" if explicit_config else project / "spec.yaml"
    spec.write_text("repo-alias:\n  target_folder: custom/checkout\n")
    calls = []

    async def fake_make_editable(*args):
        calls.append(args)

    argv = ["edit", "."]
    if explicit_config:
        # Even a nearer default spec must not override an explicit config.
        (directory / "spec.yaml").write_text("unrelated: {}\n")
        argv += ["-c", os.path.relpath(spec, directory), "-w", str(project)]
    monkeypatch.chdir(directory)
    monkeypatch.setattr(commands, "make_editable", fake_make_editable)

    run_cli(*argv)

    assert len(calls) == 1
    name, config, workdir = calls[0]
    assert name == "repo-alias"
    assert config.resolve() == spec
    assert workdir == (project if explicit_config else None)


@pytest.mark.parametrize("failure", ["missing-spec", "outside-repo", "nearest-spec"])
def test_edit_dot_reports_discovery_errors_without_editing(monkeypatch, tmp_path, capsys, failure, run_cli):
    project = tmp_path / "project"
    directory = project / "external-src" / "test-repo" / "module"
    if failure == "outside-repo":
        directory = project
    directory.mkdir(parents=True)
    if failure != "missing-spec":
        (project / "spec.yaml").write_text("test-repo: {}\n")
    if failure == "nearest-spec":
        (directory.parent / "spec.yaml").write_text("unrelated: {}\n")

    async def unexpected_edit(*args):
        pytest.fail("Discovery failure must not make any repository editable")

    monkeypatch.chdir(directory)
    monkeypatch.setattr(commands, "make_editable", unexpected_edit)

    if failure == "missing-spec":
        with pytest.raises(ValueError, match=r"No spec\.yaml found"):
            run_cli("edit", ".")
        return

    with pytest.raises(SystemExit) as exc:
        run_cli("edit", ".")

    assert exc.value.code == 2
    assert "not inside a repository" in capsys.readouterr().err


def test_edit_dot_finds_spec_through_shell_symlink_path(monkeypatch, tmp_path, run_cli):
    checkout = tmp_path / "store" / "repo"
    (checkout / "module").mkdir(parents=True)
    project = tmp_path / "project"
    (project / "external-src").mkdir(parents=True)
    link = project / "external-src" / "test-repo"
    link.symlink_to(checkout, target_is_directory=True)
    (project / "spec.yaml").write_text("test-repo: {}\n")
    calls = []

    async def fake_make_editable(*args):
        calls.append(args)

    monkeypatch.chdir(link / "module")
    monkeypatch.setenv("PWD", str(link / "module"))
    monkeypatch.setattr(commands, "make_editable", fake_make_editable)

    run_cli("edit", ".")

    assert calls == [("test-repo", project / "spec.yaml", None)]


def test_run_dispatches_remove_editable_command(monkeypatch, tmp_path: Path, run_cli):
    spec = tmp_path / "spec.yaml"
    spec.write_text("test-repo: {}\n")
    remove_editable = Mock()
    make_editable = AsyncMock()
    monkeypatch.setattr(commands, "remove_editable", remove_editable)
    monkeypatch.setattr(commands, "make_editable", make_editable)

    run_cli("edit", "test-repo", "--remove", "-c", str(spec), "-w", str(tmp_path))

    remove_editable.assert_called_once_with(Path("test-repo"), spec, tmp_path)
    make_editable.assert_not_awaited()


def test_edit_dot_removes_containing_repo_saved_status(monkeypatch, tmp_path: Path, run_cli):
    from bl import config as bl_config

    project = tmp_path / "project" / "odoo"
    remote, _, _ = _init_test_repo(tmp_path)
    checkout = project / "external-src" / "test-repo"
    checkout.parent.mkdir(parents=True)
    _run_git(checkout.parent, "clone", remote.as_uri(), checkout.name)
    directory = checkout / "module"
    directory.mkdir()
    (project / "spec.yaml").write_text("test-repo: {}\nother-repo: {}\n")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    config = bl_config.load_config("project")
    config["editable"] = {"test-repo": "True", "other-repo": "True"}
    bl_config.write_config("project", config)

    monkeypatch.chdir(directory)
    run_cli("edit", ".", "--remove")

    assert dict(bl_config.load_config("project")["editable"]) == {"other-repo": "True"}
