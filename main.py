"""Sandbox entrypoint for predicted-forex-week-01.

The grader runs this offline and scores the signed predicted.gg window
snapshot it reads itself; all this program has to do is hand over the
bind receipt, byte for byte, at /output/PREDICTED.json.
"""

import os
import shutil
import sys


def main() -> int:
    here = os.path.dirname(os.path.abspath(__file__))
    source = os.path.join(here, "PREDICTED.json")
    out_dir = "/output" if os.path.isdir("/output") else os.path.join(here, "output")
    os.makedirs(out_dir, exist_ok=True)
    # Copy raw bytes, never re-serialise: the receipt signature covers the
    # order as placed, and two grader runs must agree byte for byte.
    shutil.copyfile(source, os.path.join(out_dir, "PREDICTED.json"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
