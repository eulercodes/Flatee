# Contributing

```bash
pip install -e ".[dev]"
ruff check . && pytest
python examples/make_demo.py && flatee run examples/demo_torso.stl -o /tmp/out
```

Keep changes small, add a test for behaviour changes, and run `python tools/make_assets.py` only if the demo output changes.
Be kind in issues and reviews; harassment is not tolerated.
