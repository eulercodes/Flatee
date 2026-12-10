# One-time GitHub setup

1. Create `eulercodes/Flatee`, push this folder to `main`.
2. **Settings → Pages → Source: GitHub Actions.** The `Pages` workflow publishes the viewer to https://eulercodes.github.io/Flatee/.
3. **Settings → General → Social preview → Upload** `assets/social-preview.png` (1280×640). GitHub has no API for this.
4. Add topics: `garment`, `pattern-making`, `mesh`, `lscm`, `3d`, `python`.
5. Release: `git tag v0.1.0 && git push --tags`. The `Release` workflow attaches the wheel, sdist, viewer zip, skill zip and demo data.
