import asyncio
import atexit
import json
import logging
import logging.handlers
import queue
import subprocess
import sys
from pathlib import Path

from packaging.version import Version
from rich.console import Console

import bl
from bl.clean_project import clean_project, show_diffs
from bl.editable import current_repository, find_edit_spec, list_editable, make_editable, remove_editable
from bl.freezer import freeze_project
from bl.logical_cwd import logical_cwd
from bl.spec_parser import load_spec_file
from bl.spec_processor import process_project

err_console = Console(stderr=True)
out_console = Console()


class RichConsoleHandler(logging.Handler):
    def __init__(self, level=logging.NOTSET):
        super().__init__(level)
        self._console = out_console
        self._err_console = err_console

    def emit(self, record: logging.LogRecord) -> None:
        try:
            msg = self.format(record)
            level = record.levelno
            if level >= logging.CRITICAL:
                level_style = "bold red"
            elif level >= logging.ERROR:
                level_style = "red"
            elif level >= logging.WARNING:
                level_style = "yellow"
            elif level >= logging.INFO:
                level_style = "cyan"
            else:
                level_style = "dim"

            message = f"[{level_style}]{record.levelname}[/]: {msg}"
            if level >= logging.ERROR or level >= logging.DEBUG:
                self._err_console.print(message)
            else:
                self._console.print(message)
            if record.exc_info:
                self._console.print_exception()
        except Exception:
            self.handleError(record)


que = queue.Queue(-1)
queue_handler = logging.handlers.QueueHandler(que)
listener = logging.handlers.QueueListener(que, RichConsoleHandler())


def check_last_version() -> bool:
    pip_call = subprocess.run(
        [sys.executable, "-m", "pip", "index", "versions", "--json", "bl-odoo"], capture_output=True
    )
    pip_index_ok = pip_call.returncode == 0

    if not pip_index_ok:
        out_console.print("[red]Can't find pip[/]")
        return False

    pip_return_value = pip_call.stdout.decode().strip()

    try:
        json_pip_index = json.loads(pip_return_value)
    except Exception:
        out_console.print("[red]Can't check last version[/]")
        return False

    bl_last_version = json_pip_index["versions"][0]
    current_v = Version(bl.__version__)
    latest_v = Version(bl_last_version)

    if latest_v > current_v:
        msg = (
            "[red]Watch out ![/] There is a new bl version you should update "
            + f"(Yours is {bl.__version__} != Last is {bl_last_version})"
        )
        border_msg = "[red]" + "#" * (len(msg) - len("[red][/]")) + "[/]"
        out_console.print(f"{border_msg}\n{msg}\n{border_msg}\n\n")
        return False

    return True


def setup_logging(log_level: str) -> None:
    level = getattr(logging, log_level, logging.WARNING)
    root_logger = logging.getLogger()
    root_logger.handlers.clear()
    root_logger.setLevel(level)
    queue_handler.setFormatter(logging.Formatter("%(message)s"))
    root_logger.addHandler(queue_handler)
    listener.start()


@atexit.register
def stop_logging():
    listener.stop()


def run_bl_from_args(args, parser):

    level_name = args.log_level
    setup_logging(level_name)

    if args.command == "init":
        from copier import run_copy

        run_copy("https://github.com/akretion/docky-odoo-template-shared", args.destination)
        sys.exit(0)

    # This is because Path.cwd() returns the resolve symbolic link path
    # We need the unresolve symbolic link path to search for the spec.yaml
    # upward in the hierarchy
    edit_directory = logical_cwd()
    if args.config is None:
        args.config = find_edit_spec(edit_directory)
    args.config = args.config or Path("spec.yaml")

    try:
        project_spec = load_spec_file(
            args.config,
            args.frozen,
            args.workdir,
            args.config_override,
            args.repository,
        )
        if project_spec is None:
            sys.exit(1)

        if args.command == "freeze":
            asyncio.run(freeze_project(project_spec, args.frozen, concurrency=args.concurrency))
        elif args.command == "build":
            asyncio.run(
                process_project(
                    project_spec,
                    concurrency=args.concurrency,
                    use_bindfs=args.use_bindfs,
                )
            )
        elif args.command == "diff":
            asyncio.run(show_diffs(project_spec))
        elif args.command == "edit":
            repository_name = (
                current_repository(edit_directory, project_spec)
                if args.repository_name == Path(".")
                else args.repository_name
            )

            if args.remove:
                remove_editable(repository_name, args.config, args.workdir)
            elif args.list:
                list_editable(args.config, args.workdir)
            else:
                result = asyncio.run(make_editable(repository_name, args.config, args.workdir))
                if result is False:
                    sys.exit(1)
        elif args.command == "clean":
            ret = asyncio.run(
                clean_project(
                    project_spec,
                    remove=args.remove,
                    unlink=args.unlink,
                    force=args.force,
                    dry_run=args.dry_run,
                )
            )
            if ret != 0:
                sys.exit(1)
    except ValueError as exc:
        parser.error(str(exc))
        sys.exit(1)
    except Exception:
        sys.exit(1)
