# Contributing to ha-acwd

This guide covers setting up a local development environment and submitting changes.

## Prerequisites

- **Python 3.14**, required by the test framework (`pytest-homeassistant-custom-component`)

Check your Python version:

```bash
python3 --version
```

If you need Python 3.14, install it via [pyenv](https://github.com/pyenv/pyenv), your system package manager, or [python.org](https://www.python.org/downloads/).

This repo includes a `.python-version` file, so with pyenv installed, running `pyenv install 3.14` is enough. pyenv selects 3.14 whenever you're in the project directory.

## Development Setup

### 1. Fork and clone

Fork the repository on GitHub, then clone your fork (replace `YOUR_USERNAME` with your GitHub username):

```bash
git clone https://github.com/YOUR_USERNAME/ha-acwd.git
cd ha-acwd
```

### 2. Create a virtual environment

Use a virtual environment to keep project dependencies separate from your system Python:

```bash
python3 -m venv .venv
```

Activate it:

```bash
# Linux / macOS
source .venv/bin/activate

# Windows (cmd)
.venv\Scripts\activate.bat

# Windows (PowerShell)
.venv\Scripts\Activate.ps1
```

Your terminal prompt should now show `(.venv)`. You'll need to activate it each time you open a new terminal.

### 3. Install dependencies

```bash
pip install -r requirements.txt -r requirements-test.txt
```

This installs the runtime dependency (`beautifulsoup4`) and the test dependencies (`pytest-homeassistant-custom-component`, `pytest-mock`, `freezegun`).

## Running Tests

All test configuration lives in `pyproject.toml`, so no extra flags are needed:

```bash
pytest
```

This runs the full suite with coverage reporting. To run a specific test file:

```bash
pytest tests/test_acwd_api.py -v
```

To run only the unit tests (no network, no HA core):

```bash
pytest -m unit
```

See [TESTING.md](TESTING.md) for details on the integration test script (`test_login.py`) that tests against the live ACWD portal.

## Mutation testing (optional)

```bash
pip install --group mutation                                    # needs pip 25.1 or newer
mutmut run --max-children 4 'custom_components.acwd.helpers.*'  # one module
mutmut results                                                  # what survived
mutmut show MUTANT_NAME                                         # one of those names, and its exact change
```

Scope it to a module while you work on that module. A whole-tree `mutmut run` takes much longer, though results are cached, so a later run picks up where the last one stopped. `mutants/` is the working copy mutmut builds; it is gitignored and safe to delete.

Pass `--max-children` with a number below your core count. It defaults to one worker per core, and every worker is a forked copy of a process that has already imported Home Assistant and the test suite, so a default run can leave a laptop or WSL session unresponsive until it finishes. Half your cores is a reasonable ceiling, and prefixing the command with `nice -n 19` keeps the rest of your shell usable.

A mutant that breaks a loop can grow a worker's memory until mutmut's timeout stops it. On Linux or WSL with systemd, cap the run so the kernel kills the runaway worker instead:

```bash
systemd-run --user --scope -p MemoryMax=10G -p MemorySwapMax=0 -p OOMPolicy=continue nice -n 19 mutmut run --max-children 4
```

A surviving mutant names a change to the source that no test objects to. Sometimes that means a missing assertion, sometimes the line doesn't matter.

Configuration lives in `pyproject.toml` under `[tool.mutmut]`.

## Linting and Formatting

This project uses [Ruff](https://docs.astral.sh/ruff/) for linting and formatting. Install it in your virtual environment, then run both before submitting a PR:

```bash
pip install ruff
python -m ruff check --fix .
python -m ruff format .
```

Ruff configuration is in `pyproject.toml`.

To run the same checks on every commit (Ruff plus whitespace, YAML and JSON checks), install [pre-commit](https://pre-commit.com/):

```bash
pip install pre-commit
pre-commit install
```

This step is optional. pre-commit.ci runs these hooks on every pull request and pushes any fixes to your branch.

## Submitting Changes

1. **Create a branch** off `main` for your changes:

   ```bash
   git checkout -b your-branch-name
   ```

2. **Make your changes** and verify they pass:

   ```bash
   pytest
   python -m ruff check --fix .
   python -m ruff format .
   ```

3. **Commit** with a descriptive message using [conventional commit](https://www.conventionalcommits.org/) format:

   ```text
   feat: add support for quarterly billing data
   fix: handle missing hourly records gracefully
   refactor: extract meter discovery into helper
   ```

4. **Push** and open a pull request against `main`.

## Project Structure

```text
custom_components/acwd/
├── __init__.py        # Integration setup and services
├── acwd_api.py        # ACWD portal API client (web scraping)
├── config_flow.py     # Configuration UI flow
├── const.py           # Constants and unit conversions
├── coordinator.py     # Update coordinator, session keepalive, imports
├── cost.py            # Hourly water cost statistic
├── entity.py          # Base entity shared by the sensors
├── helpers.py         # Shared utilities (parsing, timezone)
├── sensor.py          # Sensor entities (billing cycle data)
├── statistics.py      # Statistics import (hourly/daily data)
└── manifest.json      # Integration metadata

tests/
├── conftest.py        # Shared fixtures
├── test_init.py       # Coordinator, services, setup/unload
├── test_acwd_api.py   # API client login, data fetching
├── test_helpers.py    # Date/time parsing, API response parsing
├── test_sensor.py     # Sensor entities, billing data
├── test_statistics.py # Hourly statistics import, baselines
└── ...
```

## Code Style

- Use lazy `%s` formatting for logging (not f-strings) per ruff rule G004
- Use constants from `const.py` instead of magic strings
- Use helpers from `helpers.py` for date/time parsing and API response handling
- Always log out in `finally` blocks when using the API client
