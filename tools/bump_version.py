"""Bump the version in one place and prepare the changelog and git commands.

    python tools/bump_version.py 0.3.1          # patch: bug fix, no new options
    python tools/bump_version.py 0.4.0          # minor: new features, backwards compatible
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    if len(sys.argv) != 2 or not re.fullmatch(r"\d+\.\d+\.\d+", sys.argv[1]):
        sys.exit("usage: bump_version.py MAJOR.MINOR.PATCH")
    new = sys.argv[1]
    init = ROOT / "flatee" / "__init__.py"
    old = re.search(r'__version__ = "([^"]+)"', init.read_text()).group(1)
    key = lambda v: tuple(int(x) for x in v.split("."))
    if key(new) <= key(old):
        sys.exit(f"{new} is not newer than {old}")
    init.write_text(init.read_text().replace(f'__version__ = "{old}"', f'__version__ = "{new}"'))
    log = ROOT / "CHANGELOG.md"
    text = log.read_text()
    if f"## {new}" not in text:
        marker = re.search(r"^## ", text, re.M)
        text = text[:marker.start()] + f"## {new}\n### Added\n- \n### Changed\n- \n### Fixed\n- \n\n" + text[marker.start():]
        log.write_text(text)
    print(f"{old} -> {new}. Fill in CHANGELOG.md, then:\n"
          f"  python -m pytest -q && python tools/benchmark.py --compare benchmarks/baseline.json\n"
          f"  git add -A && git commit -m \"release {new}: <summary in lower case>\"\n"
          f"  git tag -a v{new} -m \"flatee {new}\" && git push origin main --tags")


if __name__ == "__main__":
    main()
