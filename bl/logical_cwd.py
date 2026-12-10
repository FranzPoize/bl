import os
from pathlib import Path


def logical_cwd() -> Path:
    cwd = Path.cwd()
    pwd = os.environ.get("PWD")

    if pwd:
        logical = Path(pwd)
        try:
            if logical.is_absolute() and logical.samefile(cwd):
                return logical
        except OSError:
            pass

    return cwd
