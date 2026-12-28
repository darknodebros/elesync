# Contributing to EleSync

Thanks for helping. EleSync is a local-first AI workspace: a private vault of
Markdown files that approved assistants can share. Bug reports, docs fixes, and
focused pull requests are welcome.

By submitting a contribution, you agree that it is licensed under the
[Apache License 2.0](LICENSE), the same license as the project.

Please follow the [Code of Conduct](CODE_OF_CONDUCT.md). Security issues go to
[SECURITY.md](SECURITY.md), not a public GitHub issue.

## Development setup

EleSync requires Python 3.11 or newer. The repository uses
[uv](https://docs.astral.sh/uv/) and the committed `uv.lock`.

```bash
git clone https://github.com/darknodebros/elesync.git
cd elesync
uv sync --locked --extra dev --group ci --python 3.12
```

Activate the environment uv created (`.venv`), or prefix commands with
`uv run --locked`.

Editable installs also work:

```bash
python -m pip install -e ".[dev]"
```

Do not regenerate `uv.lock` unless you are intentionally changing dependencies.

CI pins uv 0.12.23, so use that version if you are changing dependencies and
regenerating the lockfile.

## Tests and lint

CI runs the suite with unittest on Python 3.11, 3.12, 3.13, and 3.14:

```bash
python -m unittest discover -s tests -v
```

Lint and type-check the same paths CI uses. These jobs run on Python 3.13:

```bash
ruff check elesync/ tests/ scripts/
ruff format --check elesync/ tests/ scripts/
mypy elesync/
```

Optional pre-commit hooks:

```bash
pre-commit install
pre-commit run --all-files
```

A useful local smoke check after CLI or dashboard changes:

```bash
SAMPLE_VAULT="$PWD/ele-sample-vault"
cp -R examples/sample_vault "$SAMPLE_VAULT"
ele --vault "$SAMPLE_VAULT" reindex
ele --vault "$SAMPLE_VAULT" search "Python"
ele --vault "$SAMPLE_VAULT" doctor
```

`--vault` is a global flag and comes before the subcommand.

## Pull requests

1. Open an issue first for large behaviour changes, so the approach can be
   discussed before a long patch.
2. Keep each pull request focused. Do not mix unrelated refactors with a fix.
3. Add or update tests when behaviour changes.
4. Update README, SETUP, or other docs when a user-facing command or screen
   changes.
5. Do not commit vault data, tokens, `.env` files, or personal exports.
6. Do not add core runtime dependencies without a clear reason in the PR.
7. Fill in the pull request template: what changed, how to verify it, and the
   checklist.

Maintainers review for correctness, privacy boundaries, and whether the change
keeps the vault local-first. Small, well-tested patches are the easiest to land.

## Where to ask

- Usage questions and bugs: [GitHub issues](https://github.com/darknodebros/elesync/issues)
- Security reports: **hello@elesync.dev** or the repository Security tab
