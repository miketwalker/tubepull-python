# Releasing `tubepull` to PyPI

Releases are published by `.github/workflows/release.yml` when a `v*` tag is
pushed. The workflow uses PyPI trusted publishing (OIDC), so no API token is
stored in GitHub.

## One-time setup (owner)

1. **Create the GitHub environment.** In the repo, go to Settings → Environments → New environment and name it `pypi`. Optionally add yourself as a required reviewer so every publish waits for approval.
2. **Add a pending trusted publisher on PyPI.** The project doesn't exist yet, so sign in at https://pypi.org, open https://pypi.org/manage/account/publishing/ and add a new pending publisher:
   - PyPI Project Name: `tubepull`
   - Owner: `miketwalker`
   - Repository name: `tubepull-python`
   - Workflow name: `release.yml`
   - Environment name: `pypi`

   The first successful run creates the project and turns the pending publisher into a normal one.
3. Optional: do the same on https://test.pypi.org if you want a dry run there first.

## Cutting a release

1. Update `src/tubepull/_version.py` and move the `Unreleased` notes in `CHANGELOG.md` under the new version.
2. Commit to `main` and make sure CI is green.
3. Tag and push:

   ```bash
   git tag v0.1.0
   git push origin v0.1.0
   ```

The workflow checks that the tag matches `__version__`, runs the tests, builds the sdist and wheel, runs `twine check`, and publishes with `pypa/gh-action-pypi-publish`.

## Check the build locally

```bash
python -m pip install build twine
python -m build
twine check dist/*
```
