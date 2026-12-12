# Versioning

Flatee uses [semantic versioning](https://semver.org). While the major number is 0, minor releases may change behaviour;
from 1.0.0 breaking changes need a new major version.

| Change | Bump | Examples |
|---|---|---|
| Bug fix, no new options, results only get more correct | patch `0.3.1` | crash fix, corner cap |
| New option, new command, new output field, better results | minor `0.4.0` | crease-aware cutting, new export |
| Anything that breaks existing files, commands or options | minor while 0.x (say so under **Changed**), major from 1.0 | renamed flag, removed field |

## Three things carry a version

1. **The package**: `flatee.__version__` is the only place to edit. `pyproject.toml` reads it, `flatee --version` prints it,
   and `pattern.json` records it in `meta.generator`.
2. **The pattern file format**: `version` in `pattern.json` (currently `1`). It stays `1` while changes only add fields.
   It becomes `2` only if a field is removed or changes meaning. The viewer warns about newer versions.
3. **The agent plan**: `plan.json` has no version yet; new ops are additive. A change to an existing op is a minor bump with a note in the skill.

`state.npz` files are not a public format: re-run `flatee analyze` after upgrading.

## Releasing

```bash
python tools/bump_version.py 0.4.0        # edits __init__.py, adds a CHANGELOG heading
# fill in CHANGELOG.md
python -m pytest -q
python tools/benchmark.py --compare benchmarks/baseline.json   # must not regress
git add -A && git commit -m "release 0.4.0: short summary in lower case"
git tag -a v0.4.0 -m "flatee 0.4.0" && git push origin main --tags
```

The `Release` workflow builds the wheel, viewer, skill and demo from the tag. After a release that improves results,
refresh the baseline: `python tools/benchmark.py -o benchmarks/baseline.json` and commit it.
A test checks that the newest CHANGELOG heading equals `flatee.__version__`, so a forgotten entry fails CI.
