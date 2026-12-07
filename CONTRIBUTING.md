# Contributing to PageGlyph

Thanks for helping make local translation better.

## Good first contributions

- OCR fixtures for a language you know (generated text or public-domain scans).
- Translation quality comparisons between local models.
- Browser extension UX, accessibility and Firefox testing.
- Documentation, licence audits, packaging.

## Development setup

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev,macos]"    # Linux: ".[dev]"
pytest -q
ruff check . && ruff format --check .
```

Optional real-model checks:

```bash
pytest -m integration
pageglyph doctor
```

## Process

1. Discuss non-trivial changes in an issue.
2. Add or update an OpenSpec proposal under `openspec/changes/` for behaviour
   changes; update capability specs.
3. Keep commits focused; include tests.
4. Run `pytest`, `ruff check`, `ruff format --check`, and the extension checks if
   relevant.
5. Open a PR describing behaviour, licences of any new dependency/model, and
   measurements for performance claims.

## Code style

- Python: Ruff formatting, 100-column soft limit, type hints on public APIs.
- No secrets, personal data, client documents or API keys in commits, tests or
  logs. Use generated fixtures.
- Prefer small modules and dependency injection (`Pipeline(ocr=..., translator=...)`)
  so tests do not need real models.

## Licensing

- Project licence: Apache-2.0.
- New runtime dependencies must be Apache-2.0/MIT/BSD/ISC/OFL-compatible.
- Do not copy GPL/AGPL code or restricted model weights.
- If you add attribution obligations, update `NOTICE`.
- By contributing you agree your contribution is licensed under Apache-2.0.

## Reporting bugs

Include OS, Python version, `pageglyph doctor` output (redact paths if needed),
the endpoint/CLI command, and a minimal generated reproduction. Do not attach
private documents.

## Community

Be respectful. See `CODE_OF_CONDUCT.md`.
