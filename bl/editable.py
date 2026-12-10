from pathlib import Path

from rich.console import Console

from bl.config import get_config_file, load_config, write_config
from bl.spec_parser import load_spec_file
from bl.types import ProjectSpec
from bl.utils import get_module_path, remove_locking_pre_commit, run_git

console = Console()


# TODO(franz): This is confusing with find_spec_file
# I kinda know why but I don't think this is good
# the spec resolution and workdir resolution should be done once
def find_edit_spec(directory: Path) -> Path:
    """Find the nearest spec in this directory or its first seven parents."""
    spec = directory / "odoo" / "spec.yaml"
    if spec.is_file():
        return spec

    for parent in (directory, *directory.parents[:7]):
        spec = parent / "spec.yaml"
        if spec.is_file():
            return spec
    raise ValueError(f"No spec.yaml found in {directory} or its first seven parent directories")


def current_repository(directory: Path, project_spec: ProjectSpec) -> str:
    """Match a directory to the most specific repository path in the spec."""
    directory = directory.resolve()
    matches = []

    for name, repo in project_spec.repos.items():
        repo_path = get_module_path(project_spec.workdir, name, repo).resolve()
        if directory.is_relative_to(repo_path):
            matches.append((len(repo_path.parts), name))
    if not matches:
        raise ValueError(f"Current directory {directory} is not inside a repository listed in the spec")

    depth = max(depth for depth, name in matches)
    names = [name for match_depth, name in matches if match_depth == depth]

    if len(names) > 1:
        raise ValueError(f"Current directory matches multiple repositories in the spec: {', '.join(names)}")
    return names[0]


def list_editable(spec: Path, workdir: Path):
    project_spec = load_spec_file(spec, None, workdir, [])
    project_config_file = load_config(project_spec.workdir.absolute().parent.stem)

    if "editable" not in project_config_file:
        return []

    for p in project_config_file["editable"]:
        console.print(p)


def remove_editable(repository_name: str, spec: Path, workdir: Path) -> bool:
    """Remove a repository's persisted editable status.

    The checkout itself is intentionally left untouched. A subsequent build
    will see the repository as managed again and restore the managed state.
    """
    project_spec = load_spec_file(spec, None, workdir, [])
    project_name = project_spec.workdir.absolute().parent.stem
    project_config_file_path = get_config_file(project_name)
    project_config_file = load_config(project_name)
    repository_name = str(repository_name)

    if "editable" not in project_config_file or repository_name not in project_config_file["editable"]:
        console.print(f"[yellow]Repo [bold]{repository_name}[/] is not marked editable[/]")
        return False

    del project_config_file["editable"][repository_name]
    if not project_config_file["editable"]:
        project_config_file.remove_section("editable")

    write_config(project_name, project_config_file)
    console.print(f"[green][yellow]{repository_name}[/] editable status removed from {project_config_file_path}[/]")
    return True


async def _prepare_editable_checkout(module_path: Path) -> tuple[int, str]:
    ret, out, err = await run_git("remote", cwd=module_path)
    if ret != 0:
        return ret, err
    remotes = out.splitlines()

    clone_settings = ["extensions.partialClone"]
    for remote in remotes:
        # Keep custom fetch mappings and add the all-branches mapping only once.
        refspec = f"+refs/heads/*:refs/remotes/{remote}/*"
        ret, _, err = await run_git(
            "config", "--fixed-value", "--replace-all", f"remote.{remote}.fetch", refspec, refspec, cwd=module_path
        )
        if ret != 0:
            return ret, err

        # With multiple remotes, fetch --all drops the depth and filter options.
        _, shallow, _ = await run_git("rev-parse", "--is-shallow-repository", cwd=module_path)
        depth_args = ["--unshallow"] if shallow.strip() == "true" else []
        ret, _, err = await run_git("fetch", "--refetch", "--no-filter", *depth_args, remote, cwd=module_path)
        if ret != 0:
            return ret, err
        clone_settings.extend([f"remote.{remote}.promisor", f"remote.{remote}.partialclonefilter"])

    ret, shallow, err = await run_git("rev-parse", "--is-shallow-repository", cwd=module_path)
    if ret != 0:
        return ret, err
    if shallow.strip() == "true":
        return 1, "The repository still has shallow history."

    ret, _, err = await run_git("sparse-checkout", "disable", cwd=module_path)
    if ret != 0:
        return ret, err
    for key in clone_settings:
        ret, _, err = await run_git("config", "--unset-all", key, cwd=module_path)
        if ret not in (0, 5):  # An absent config key is already clean.
            return ret, err
    return 0, ""


async def make_editable(repository_name: str, spec: Path, workdir: Path):
    project_spec = load_spec_file(spec, None, workdir, [])
    if str(repository_name) not in project_spec.repos:
        console.log(f"[red][yellow]{repository_name}[/] not in spec")
    module_path = get_module_path(
        project_spec.workdir,
        repository_name,
        project_spec.repos[str(repository_name)],
    )

    if not module_path.exists():
        console.err(f"[red]Repository {repository_name} does not exists[/]")

    ret, err = await _prepare_editable_checkout(module_path)
    if ret != 0:
        console.print(f"[red]Could not make {repository_name} editable:[/] {err}")
        return False

    console.print(f"[green]Repo [yellow]{repository_name}[/] fetched fully[/]")
    ret, out, err = await remove_locking_pre_commit(module_path)
    console.print(f"[green]Removed commit locking pre-commit in [yellow]{repository_name}[/][/]")

    project_name = project_spec.workdir.absolute().parent.stem
    project_config_file_path = get_config_file(project_name)
    project_config_file = load_config(project_name)

    if "editable" not in project_config_file:
        project_config_file["editable"] = {}

    project_config_file["editable"][str(repository_name)] = "True"

    write_config(project_name, project_config_file)

    console.print(f"[green][yellow]{repository_name}[/] dev status saved[/] in {project_config_file_path}")
