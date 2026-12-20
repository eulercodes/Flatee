# One-time GitHub setup

1. Create `eulercodes/Flatee`, push this folder to `main`.
2. **Settings → Pages → Source: GitHub Actions.** The `Pages` workflow publishes the viewer to https://eulercodes.github.io/Flatee/.
3. **Settings → General → Social preview → Upload** `assets/social-preview.png` (1280×640). GitHub has no API for this.
4. Add topics: `garment`, `pattern-making`, `mesh`, `lscm`, `3d`, `python`.
5. Release: `git tag v0.1.0 && git push --tags`. The `Release` workflow attaches the wheel, sdist, viewer zip, skill zip and demo data.

## Publishing to PyPI (optional)
The package name `flatee` must be free on https://pypi.org (check before the first release).
1. On PyPI: **Your projects → Publishing → Add a new pending publisher**: owner `eulercodes`, repository `Flatee`,
   workflow `release.yml`, environment `pypi`.
2. On GitHub: **Settings → Environments → New environment** called `pypi`.
3. **Settings → Secrets and variables → Actions → Variables → New repository variable** `PUBLISH_TO_PYPI` = `true`.
4. Push a tag (`git tag v0.11.0 && git push --tags`). The `pypi` job uploads the wheel and sdist with trusted publishing, no token needed.
Until step 3 is done the `pypi` job is skipped.
