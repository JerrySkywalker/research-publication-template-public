from decimal import Decimal
import json
from pathlib import Path
import sys

config, inputs, out = map(Path, sys.argv[1:])
assert json.loads(config.read_bytes())["method"] == "group-means"
groups = {}
for row in (inputs / "values.csv").read_text("utf-8").splitlines()[1:]:
    name, value = row.split(",")
    total, n = groups.get(name, (Decimal(0), 0))
    groups[name] = (total + Decimal(value), n + 1)
values = [groups[key][0] / groups[key][1] for key in sorted(groups)]
means = ", ".join(str(x.quantize(Decimal("0.00000000000001"))) for x in values)
(out / "means.json").write_bytes(('{"units": "unitless", "values": [' + means + "]}\n").encode())
lines = [r"\begin{tabular}{lr}", r"Group & Mean \\ \hline"]
for key, number in zip(sorted(groups), values):
    lines.append(f"{key} & {number:.4f} " + r"\\")
(out / "table.tex").write_bytes(("\n".join([*lines, r"\end{tabular}"]) + "\n").encode())
