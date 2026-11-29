import json
from pathlib import Path
import sys

config, inputs, out = map(Path, sys.argv[1:])
scale = json.loads(config.read_bytes())["scale"]
values = []
for n in json.loads((inputs / "magnitudes.json").read_bytes()):
    # Sum the first n odd natural numbers instead of using multiplication for the square.
    values.append(scale * sum(range(1, 2 * n, 2)))
(out / "squares.json").write_bytes((json.dumps({"total": sum(values), "values": values}) + "\n").encode())
