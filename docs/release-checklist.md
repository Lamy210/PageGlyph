# Release checklist

## Before tagging

- [ ] Version bumped in `server/src/pageglyph/__init__.py`, `pyproject.toml`
  and `extension/package.json`; extension `dist/` rebuilt.
- [ ] `CHANGELOG.md` has a dated entry for the release.
- [ ] `pytest -q`, `ruff check .`, `ruff format --check .` pass.
- [ ] `python scripts/quality_gate.py` passes.
- [ ] Extension lint, tests and build pass.
- [ ] `python scripts/check_licenses.py` passes.
- [ ] CI is green on Ubuntu and macOS (including integration where applicable).
- [ ] Every performance or quality claim links a dated record under
  `docs/benchmarks/` with a `condition` block; an unmeasured claim is not
  reported as an improvement.
- [ ] Cache-key or model-identity changes state whether old entries are
  unreachable and how rollback works.
- [ ] No site-specific URLs, customer documents, page screenshots, tokens or
  model weights are committed; fixtures are synthetic.
- [ ] Release notes contain no site-specific names or page identifiers.
- [ ] The running local server is restarted and `/api/v1/health` reports the new
  version after the release.

## Tag and publish

1. Commit `chore(release): <version>`.
2. `git tag -a v<version> -m "PageGlyph <version>"` and push the tag.
3. Publish GitHub release notes from the changelog.
4. Verify `pip install -U pageglyph` and the extension build for the tag.

## Rollback

- Revert the release commit and tag a patch, or restore the previous tag.
- Cache namespaces must not be rolled back into a known-collision scheme.
