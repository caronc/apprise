# Apprise Development Guide

This guide covers the day-to-day commands for working on Apprise: running it
from source, testing, linting, translations, the man page and packages.

See [CONTRIBUTING.md](./CONTRIBUTING.md) for how to submit a change. This guide
is also on the
[Apprise documentation site](https://appriseit.com/contributing/core/).

---

## Getting Started

You need Python 3.9 or newer, `git` and [tox](https://tox.wiki/). Tox creates
an environment for each task and installs what it needs.

```bash
git clone https://github.com/caronc/apprise.git
cd apprise
python -m pip install tox
```

If you use [uv](https://docs.astral.sh/uv/), install tox this way instead.
Every `tox` command below works the same:

```bash
uv tool install tox --with tox-uv
```

Run `tox list` to see every task available.

### Working Without Tox

You can also install everything into one environment and call each tool
directly. This starts faster when you run the same command often:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e '.[dev,all-plugins]'
```

With uv, `uv sync` does the same in one step. Then use these in place of `tox`:

| With tox | Without tox |
| -------- | ----------- |
| `tox -e apprise -- <options>` | `apprise <options>` |
| `tox -e qa` | `pytest -n auto --maxprocesses=8 --cov=apprise` |
| `tox -e test -- -k email` | `pytest -k email` |
| `tox -e lint` | `ruff check .` and `ruff format --check .` |
| `tox -e format` | `ruff check . --fix` and `ruff format .` |
| `tox -e checkdone` | `./bin/checkdone.sh` |
| `tox -e i18n-status` | `python packaging/i18n_status.py` |
| `tox -e compile` | `pybabel compile --domain=apprise -d apprise/i18n` |

### Extra Requirements

A few tasks need something extra:

| Task | Also needs |
| ---- | ---------- |
| Refreshing translations (`i18n`) | GNU gettext (`msguniq`, `msgattrib`, `msgfmt`) |
| Rebuilding the man page (`man`) | Docker with Compose |
| Building RPMs (`build-el9-rpm` and similar) | Docker with Compose |

---

## Trying Your Changes

Run the `apprise` command straight from your copy of the code:

```bash
tox -e apprise -- -vv -t "Title" -b "Body" \
    "mailto://user:pass@example.com"
```

---

## Running Tests

| Command | What it does |
| ------- | ------------ |
| `tox -e qa` | All tests, with every optional plugin library, plus coverage |
| `tox -e minimal` | All tests, without the optional libraries, plus coverage |
| `tox -e test` | All tests, without coverage |

Anything after `--` is passed to `pytest`:

```bash
# Only run the tests that match a name
tox -e qa -- -k email

# Run in one process, so print() and debuggers work
tox -e qa -- -n 0 -k email
```

Tests run across up to 8 CPU cores by default.

### Other Python Versions

Containers are available for Python 3.9 to 3.12:

```bash
docker compose run --rm test.py39 bash
```

Use `test.py310`, `test.py311` or `test.py312` for the others. The scripts
described in [bin/README.md](./bin/README.md) work inside them.

---

## Linting and Formatting

Apprise uses [Ruff](https://docs.astral.sh/ruff/), configured in
`pyproject.toml`.

```bash
tox -e lint    # report problems, change nothing
tox -e format  # fix what can be fixed automatically
```

---

## Checking Everything Before a Pull Request

This runs the lint checks and the full test suite:

```bash
tox -e checkdone
```

GitHub then runs these on your pull request:

- Tests on each supported Python version, and on Windows and macOS
- Lint checks, when a Python file changed
- RPM builds for EL9 and EL10

---

## Adding a Plugin

The [plugin guide](https://appriseit.com/library/plugin/) explains how to
write one. A new plugin also touches these files:

- `apprise/plugins/<name>.py`: the plugin
- `tests/test_plugin_<name>.py`: its tests, using `AppriseURLTester`
- `README.md`: a row in the table of services
- `pyproject.toml`: the service name in `keywords`
- `packaging/redhat/python-apprise.spec`: the service name in
  `common_description`
- `apprise/i18n/`: any new label (see [Translations](#translations))

If it needs an extra Python library, add that library to `all-plugins` in
`pyproject.toml` and to `all-plugin-requirements.txt`.

A plugin that sends to more than one target must call `mark_delivered()`
after each success, so a retry does not notify the same target twice.

The service page itself lives in the
[apprise-docs](https://github.com/caronc/apprise-docs) repository.

---

## Translations

Labels people read, such as the name of a plugin setting, are wrapped in
`_()` in the code. Each language keeps its translations in
`apprise/i18n/<language>/LC_MESSAGES/apprise.po`.

**Every label must be translated in every language, or the tests fail.**
Reuse the wording of an existing label where you can, since it is already
translated.

### Adding a New Label

1. See what is missing, and in which file:
   ```bash
   tox -e i18n-status
   ```
2. Add the label to each `apprise.po` file listed, next to similar entries:
   ```text
   msgid "Webhook Token"
   msgstr "Jeton du webhook"
   ```
3. Run `tox -e i18n-status` again until every language reads `complete`.
4. Build the files Apprise loads, to try them out:
   ```bash
   tox -e compile
   ```

Good to know:

- Only commit the `.po` files. The compiled `.mo` files are ignored by git.
- `tox -e i18n` adds missing labels to every language for you. It also
  updates the source line numbers in all of them, which makes for a very
  large change to review. Adding a few labels by hand is easier to review.

### Improving a Translation

1. Open `apprise/i18n/<language>/LC_MESSAGES/apprise.po` for your language.
2. Fill in the `msgstr ""` under each `msgid` you want to translate. Leave
   the `msgid` lines alone; they are the English source text.
3. Remove any `#, fuzzy` comment once you have confirmed the translation
   below it. A fuzzy entry is a machine guess and Apprise ignores it.
4. Run `tox -e i18n-status` to check your work, and `tox -e compile` to try it
   out.

### Starting a New Language

To start a brand new language, let Babel create the catalog for you so its
header carries the right `Language`, `Language-Team`, and `Plural-Forms`
values for that language. This needs GNU gettext installed:

```bash
tox -e i18n            # build apprise/i18n/apprise.pot first
pybabel init --domain=apprise -i apprise/i18n/apprise.pot \
    -d apprise/i18n -l <language>
```

Name the directory after the language code, such as `de` or `ja`. A region
may be added when a language needs one (`pt_BR`), and Apprise falls back to
the plain language when no catalog exists for the region. Then translate it
the same way as above.

Only text a person reads gets translated. Anything a program reads, such as
a status code or a key in a JSON response, stays in English.

---

## Man Page

Update the man page when you add or change an `apprise` command line option.

1. Edit `packaging/man/apprise.md`. Never edit the generated files.
2. Rebuild it:
   ```bash
   tox -e man
   ```
3. Commit `apprise.md` with the two files it generates, `apprise.1` and
   `apprise.1.html`.

Preview the result with `man ./packaging/man/apprise.1`.

---

## Using VS Code

1. Open the repo: `code .`
2. Press `Ctrl+Shift+P -> Python: Select Interpreter`
3. Choose the one in `.venv`, if you created it above
4. Press `Ctrl+Shift+P -> Python: Discover Tests`

`.vscode/settings.json` is pre-configured with:

- pytest as the test runner
- ruff for linting
- PYTHONPATH set to project root

---

## Building Packages

### Python Packages

Build the source package and wheel into `dist/`, with translations included:

```bash
tox -e build
```

If you changed `pyproject.toml` or the RPM spec file, check them with:

```bash
tox -e validate
```

### RPM Packages

Each command builds inside a container and places the result in `dist/rpm/`:

```bash
tox -e clean            # start fresh
tox -e build-el9-rpm    # Red Hat, Rocky and Alma Linux 9
tox -e build-el10-rpm   # Red Hat, Rocky and Alma Linux 10
tox -e build-f45-rpm    # Fedora 45
tox -e build-rawhide-rpm
```

Run `tox -e clean` before each build. When `dist/rpm/` already exists, the
build reuses the earlier source package and leaves out your latest changes.

See [packaging/README.md](./packaging/README.md) for the distributions
Apprise supports.
