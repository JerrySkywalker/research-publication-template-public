import json
from pathlib import Path
import sys

config, inputs, out = map(Path, sys.argv[1:])
data = json.loads(config.read_bytes())
values = [data["scale"] * n**2 for n in json.loads((inputs / "magnitudes.json").read_bytes())]
payload = {"values": values, "total": sum(values)}
(out / "squares.json").write_bytes((json.dumps(payload, sort_keys=True) + "\n").encode())
