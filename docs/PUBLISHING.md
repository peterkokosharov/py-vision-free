# Publishing py-vision-free

Releases go to PyPI through Trusted Publishing (OpenID Connect): GitHub Actions proves
which repository and workflow is uploading, so no API token is stored anywhere.
The workflow is `.github/workflows/publish.yml`.

## One-time setup (maintainer)

1. On pypi.org, under "Publishing", add a **pending trusted publisher**: project
   `py-vision-free`, owner `peterkokosharov`, repository `py-vision-free`, workflow
   `publish.yml`, environment `pypi`.
2. On GitHub, repository settings, Environments: create `pypi` and add yourself as a
   required reviewer, so every upload waits for one click.

## Each release

1. Set the same version in `pyproject.toml` (`[project] version`) and in
   `src/py_vision_free/__init__.py` (`__version__`); add the section to `CHANGELOG.md`.
2. The `ci` workflow (build, `twine check`, import smoke test) is green on the commit.
3. Tag and push the tag: `git tag vX.Y.Z` then `git push origin vX.Y.Z`.
4. The workflow checks that the tag equals both versions, builds the sdist and wheel,
   runs `twine check --strict`, checks that the sdist holds the package, LICENSE, NOTICE.md,
   README, CHANGELOG and pyproject.toml and nothing from docs, tools, examples or
   C++ (`MANIFEST.in` prunes them), installs the wheel in a clean virtual environment and
   imports it, checks that no tools, examples or C++ files are in the wheel, and
   then waits for the `pypi` environment approval before uploading.
5. Check: `pip install py-vision-free==X.Y.Z` in a fresh virtual environment.
