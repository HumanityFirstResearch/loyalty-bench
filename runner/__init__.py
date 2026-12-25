"""Ask any of the sets of a model and score it by the rules that the sets state. Start at cli.py; README.md is the guide.

The engine (names, backends, reply policy) and common/ (the sets' own helpers) are folders beside this one or inside it, not
installed packages, so they are put on the import path here, once.
"""
import sys

if sys.version_info < (3, 10):          # before any line that an older Python cannot read
    raise SystemExit("This program needs Python 3.10 or newer, and this is Python %d.%d (%s). Install a newer one, for example from python.org, "
                     "and start the program with it, such as: python3.12 -m runner" % (*sys.version_info[:2], sys.executable))

from pathlib import Path  # noqa: E402

HERE = Path(__file__).resolve().parent
ROOT = HERE if (HERE / "common").is_dir() else HERE.parent
for folder in ("common", "engine"):
    if str(ROOT / folder) not in sys.path:
        sys.path.insert(0, str(ROOT / folder))
