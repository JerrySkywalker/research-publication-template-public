"""Run the original rc.1 assertions through the candidate's explicit schema 1 route."""

import argparse
from pathlib import Path

from qualify import Qualification


class LegacyPath(Qualification):
    def cli(self, case, root, *args, **kwargs):
        if args and args[0] == "new":
            args += ("--schema", "1")
        return super().cli(case, root, *args, **kwargs)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=lambda s: Path(s).absolute())
    parser.add_argument("--engine", required=True)
    parser.add_argument("--plain-path", required=True)
    args = parser.parse_args()
    LegacyPath(args.out, args.engine, args.plain_path).run_all()
