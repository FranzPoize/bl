import argparse
from pathlib import Path

import argcomplete

from bl.logical_cwd import logical_cwd


def list_repo_folder(prefix="", parsed_args=None, **kwargs) -> list[str]:
    if parsed_args.remove:
        from bl.config import load_config
        from bl.editable import find_edit_spec
        from bl.spec_parser import load_spec_file

        if parsed_args.config is None:
            parsed_args.config = find_edit_spec(logical_cwd())

        project_spec = load_spec_file(parsed_args.config, None, parsed_args.workdir, [])
        project_config_file = load_config(project_spec.workdir.absolute().parent.stem)

        if "editable" not in project_config_file:
            return []

        return [repo for repo in project_config_file["editable"] if repo.startswith("prefix")]

    current_depth = 0
    directory_stack = [logical_cwd()]
    directory_stack_index = 0
    while current_depth < 10:
        current_depth += 1
        current_directory_stack_size = len(directory_stack)
        for i in range(current_directory_stack_size - directory_stack_index):
            current_directory = directory_stack[directory_stack_index + i]

            if current_directory.stem == "external-src" and current_directory.is_dir():
                return [r.stem for r in current_directory.iterdir() if r.stem.startswith(prefix)]

            directory_stack += [
                c for c in list(current_directory.iterdir()) if c.is_dir() and not c.stem.startswith(".")
            ]

        directory_stack_index = current_directory_stack_size


def run():
    parser = argparse.ArgumentParser(
        description="Process a project specification.", formatter_class=argparse.ArgumentDefaultsHelpFormatter
    )

    # Main Parser
    parent_parser = argparse.ArgumentParser(add_help=False)
    parent_parser.add_argument(
        "-c", "--config", type=Path, help="Path to the project specification file.", default="spec.yaml"
    )
    parent_parser.add_argument("-z", "--frozen", type=Path, help="Path to the frozen specification file.")
    parent_parser.add_argument(
        "-o",
        "--config-override",
        type=Path,
        action="append",
        help="Path to an override config to extend the project specification. "
        "Can be used multiple times, applied in order.",
    )
    parent_parser.add_argument("-j", "--concurrency", type=int, default=28, help="Number of concurrent tasks.")
    parent_parser.add_argument(
        "-b",
        "--use-bindfs",
        action="store_true",
        help="Use bindfs instead of creating symlinks (must have user_allow_other in /etc/fuse.conf).",
    )
    parent_parser.add_argument("-w", "--workdir", type=Path, help="Working directory. Defaults to config directory.")
    parent_parser.add_argument(
        "--log-level",
        type=str.upper,
        choices=["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"],
        default="WARNING",
        help="Logging level.",
    )
    parent_parser.add_argument("-r", "--repository", type=str, help="Force update of only this repository")

    # Adds Subcommands
    sub = parser.add_subparsers(help="subcommand help", dest="command")
    sub.add_parser("build", parents=[parent_parser], help="build help")
    sub.add_parser("freeze", parents=[parent_parser], help="freeze help")
    sub.add_parser("diff", parents=[parent_parser], help="Show diff for all dirty repos")
    edit_parser = sub.add_parser("edit", parents=[parent_parser], help="Make a repo editable")
    init_parser = sub.add_parser("init", parents=[parent_parser], help="Initialize a project from a template")

    # Edit Parser
    edit_parser.set_defaults(config=None)
    edit_parser.add_argument(
        "repository_name", nargs="?", type=Path, help="Repository name, or '.' for the current repository"
    ).completer = list_repo_folder
    edit_parser.add_argument(
        "--remove",
        action="store_true",
        help="Remove the saved editable status; the next build will manage the repo again.",
    )
    edit_parser.add_argument(
        "--list",
        action="store_true",
        help="Show the list of editable repositories for this project.",
    )

    # Init Parser
    init_parser.add_argument("destination", type=Path, nargs="?", default=Path("."), help="Destination directory")

    # Clean Parser
    clean_parser = sub.add_parser("clean", parents=[parent_parser], help="Clean src and external-src in workdir")
    clean_parser.add_argument(
        "--remove",
        action="store_true",
        help="Delete src and external-src.",
    )
    clean_parser.add_argument(
        "--unlink",
        action="store_true",
        help="Clean the links directory.",
    )
    clean_parser.add_argument(
        "--force",
        action="store_true",
        help="Remove confirmation prompts.",
    )
    clean_parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Just output dirty repo.",
    )

    argcomplete.autocomplete(parser)
    args = parser.parse_args()

    if args.command == "edit" and not args.repository_name and not args.list:
        edit_parser.error("<repository_name> required without --list")

    from bl.commands import run_bl_from_args

    run_bl_from_args(args, parser)


if __name__ == "__main__":
    run()
