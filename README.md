# bl
[![CI](https://github.com/FranzPoize/bl/actions/workflows/ci-publish.yml/badge.svg)](https://github.com/FranzPoize/bl/actions/workflows/ci-publish.yml) [![codecov](https://codecov.io/github/FranzPoize/bl/graph/badge.svg?token=JWD4KU0PEN)](https://codecov.io/github/FranzPoize/bl)

## Why BL

Because `ak` is a bit slow and I was tired of waiting around

## Install

You need Python >= 3.12.

`pipx install bl-odoo`

## Completions

BL ships completion scripts for Bash, Fish and Zsh. When installed with pipx 1.16 or later,
Bash (with bash-completion enabled) and Fish load the scripts from the default pipx locations.
For Zsh, add the following line to `~/.zshrc` before the call to `compinit`.
[How pipx exposes shell completions](https://pipx.pypa.io/stable/how-to/shell-completions.html)

```zsh
fpath+=("$(pipx environment --value PIPX_COMPLETION_DIR)/zsh/site-functions")
```

Open a new shell in your project root. Type `bl edit serv` and press Tab. If
`odoo/external-src/server-tools` exists, `server-tools` appears among the matches.

## Usage

Run BL from the directory containing `spec.yaml` or from a project root containing
`odoo/spec.yaml`. Place options after the subcommand. For example, `bl diff -r server-tools`
shows changes for the `server-tools` entry in the project spec.

BL no longer checks PyPI on startup. When upgrading, remove `-N` or
`--no-check-version` from existing scripts.

| Option | Purpose |
| --- | --- |
| `-c, --config PATH` | Select the project spec. |
| `-z, --frozen PATH` | Select the frozen spec file. The default filename is `frozen.yaml`. |
| `-o, --config-override PATH` | Apply an override file. Repeat the option to apply several files in order. |
| `-r, --repository NAME` | Load only the named repository from the spec. Use its top-level YAML key. |
| `-j, --concurrency N` | Run up to this many tasks concurrently. The default is 28. |
| `-b, --use-bindfs` | Use bindfs for module links. This requires `user_allow_other` in `/etc/fuse.conf`. |
| `-w, --workdir PATH` | Use this working directory. The default is the directory containing the spec. |
| `--log-level LEVEL` | Choose `DEBUG`, `INFO`, `WARNING`, `ERROR` or `CRITICAL`. The default is `WARNING`. |

Per-project config is stored in `$XDG_CONFIG_HOME/bl/<project>/config.ini`.
Git commands run without terminal prompts, so credentials for private repos must already be configured.

### Build

```bash
bl build
bl build -r server-tools
```

Build prepares the repositories and module links defined in the spec. Use `-r` to
select one repository. BL adds a pre-commit hook to managed repositories to guard
against accidental commits. Later builds skip the Git update for repositories
recorded as editable.

A build can currently reach 100% and exit with status 1 while collecting
repository results. This also affects single-repository builds.

#### How it looks
<img width="1683" height="756" alt="bl_build" src="https://github.com/user-attachments/assets/22fc1565-3a54-4f57-9b85-a11263b9b536" />

### Freeze

```bash
bl freeze
bl freeze -r server-tools -z server-tools.frozen.yaml
```

Freeze records the commit IDs of the Git refs listed in the spec. The first
command writes `frozen.yaml` in the project workdir. The second writes a separate
file containing only `server-tools`, preserving the full project's freeze file.

### Diff

```bash
bl diff
bl diff -r server-tools
```

Show staged and unstaged diffs across the repositories in the spec, or select
one repository with `-r`.

### Edit

```bash
bl edit server-tools
bl edit .
bl edit --list
```

Use `bl edit NAME` before committing locally. BL disables sparse checkout,
refetches from all configured remotes, removes its locking hook and records the
repository as editable in the per-project config. Use `bl edit --list` to print
the repository names saved there, one per line.

From inside a checkout, `bl edit .` selects the repository containing the current
directory, including repositories with a custom `target_folder`. BL first checks
`odoo/spec.yaml` under the current directory, then looks for `spec.yaml` in the
current directory and up to seven parents. Use `-c` to select a spec explicitly.

To remove a saved editable entry and see which entries remain, use both flags together.

```bash
bl edit server-tools --remove --list
```

In the current implementation, `--remove` on its own
continues into the operation that makes the repository editable again.

### Clean

```bash
bl clean --dry-run
bl clean -r server-tools --dry-run
```

By default, BL checks repositories for local changes and asks before resetting
dirty checkouts with `git reset --hard`. Use `-r` to limit this check to one
repository.

- `--remove` deletes the workdir's `src` and `external-src` directories.
- `--unlink` clears the contents of the workdir's `links` directory.
- `--force` skips the directory deletion prompts.
- `--dry-run` previews the cleanup.

Both `--remove` and `--unlink` act on the whole workdir even when `-r` is set.

### Init

```bash
bl init [DESTINATION]
```

#### What does it do
Initializes a new project from the [docky-odoo-template-shared](https://github.com/akretion/docky-odoo-template-shared) template using [Copier](https://copier.readthedocs.io/).

#### Params
* `DESTINATION` destination directory (default: current directory)

## Odoo is taking a really long time to clone

Yes !

You can add a locales entry to your odoo repo in `spec.yaml` like so:
```yaml
odoo:
  modules:
    - account
    ...
  remotes:
    odoo: https://github.com/odoo/odoo
  merges:
    - odoo 14.0
  locales:
    - fr
    - en
```
It will only download the french and english translation instead of all of them
- without locales: 849MB and 40 seconds fresh build
- with locales fr, en: 169MB and 27 seconds fresh build

⚠️ WARNING: you must list all the odoo modules you need if you use the locales property

Repo specs can also set `editable: true` when you want BL to treat it as editable from the start (default is false):

```yaml
folder_name:
  editable: true
  modules:
    ...
```

## I have warnings about patch globs

There is a new property to handle `git am <patch_glob>` (the old one still works but I hope to remove it at some point)

Before:
```yaml
folder_name:
  modules:
    ...
  remotes:
    ...
  merges:
    ...
  shell_command_after:
    - git am ../../patches/patch_folder/*
```
After:
```yaml
folder_name:
  modules:
    ...
  remotes:
    ...
  merges:
    ...
  patch_globs:
    - ../../patches/patch_folder/*
```

## Benchmarks

### Ak benchmarks
#### Fresh install
<img width="1462" height="347" alt="ak_bench_cold" src="https://github.com/user-attachments/assets/e29cd3d9-831c-43c1-8f29-e040ebee5740" />

#### Already cloned once
<img width="1419" height="356" alt="ak_bench_hot" src="https://github.com/user-attachments/assets/47b5756e-efe1-4272-82b7-e160f73af1be" />

### Bl benchmarks
#### Fresh install
<img width="1335" height="343" alt="bl_bench_cold" src="https://github.com/user-attachments/assets/a64ba1c4-17bd-4017-acfd-5749df505f50" />

#### Already cloned once
<img width="1373" height="342" alt="bl_bench_hot" src="https://github.com/user-attachments/assets/b11e60c2-368b-496c-bc88-f5a765f44bfe" />

### Results
|Type| AK | BL |
|----|----|----|
|Cold| ~100s | 2 - 10x faster |
|Hot| 3-20s | 2 - 10x faster |
