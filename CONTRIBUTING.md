# Contributing to AQuant

Open an issue to discuss a proposed change. Use a feature branch and submit a focused pull request with a clear description of the change, rationale and test evidence.

## Development checks

Create a Python virtual environment and install development dependencies with `python -m pip install -e ".[dev]"`. Run `python -m pytest` before submitting changes.

Use synthetic or appropriately licensed data in tests. Never commit account data or credentials. Preserve the default paper-trading behavior and risk controls. Do not claim investment performance without reproducible methodology.

For terminal changes, run `npm ci` and `npm run build` in `web/`. Report the Python and Node versions and distinguish existing test failures from regressions.
