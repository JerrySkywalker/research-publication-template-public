import csv
import json
from pathlib import Path
from statistics import mean
import sys

config, inputs, out = map(Path, sys.argv[1:])
assert json.loads(config.read_bytes()) == {"method": "group-means", "run": "mean-synthetic-v1", "seed": None}
with (inputs / "values.csv").open(encoding="utf-8", newline="") as stream:
    rows = list(csv.DictReader(stream))
values = [round(mean(float(r["value"]) for r in rows if r["sample"] == group), 8) for group in ("A", "B")]
data = {"units": "unitless", "values": values}
(out / "means.json").write_bytes((json.dumps(data, sort_keys=True) + "\n").encode())
lines = [r"\begin{tabular}{lr}", r"Group & Mean \\ \hline"] + [
    f"{key} & {number:.4f} " + r"\\" for key, number in zip(("A", "B"), values)
] + [r"\end{tabular}"]
(out / "table.tex").write_bytes(("\n".join(lines) + "\n").encode())
