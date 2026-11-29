"""Generate a neutral table and sum from an explicit numeric input."""

import csv
import json
from pathlib import Path
import re
import sys


def reproduce(input_file, config_file, out):
    config = json.loads(config_file.read_bytes())
    if config != {"method": "integer-square-sum", "scale": 2, "seed": None, "tolerance": 0,
                  "run": "toy-integer-v1"}:
        raise ValueError("unexpected arithmetic method, seed, configuration or tolerance")
    with input_file.open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames != ["item", "value"]:
            raise ValueError("invalid synthetic input header")
        rows = list(reader)
    if not 1 <= len(rows) <= 20:
        raise ValueError("invalid synthetic input count")
    seen, values = set(), []
    table = [r"\begin{tabular}{lr}", r"Item & Twice the square \\ \hline"]
    for row in rows:
        item, number = row["item"], row["value"]
        if set(row) != {"item", "value"} or not re.fullmatch("[A-Z]", item) or item in seen:
            raise ValueError("invalid toy item")
        if not re.fullmatch(r"[0-9]{1,4}", number):
            raise ValueError("invalid toy numeric value")
        value = config["scale"] * int(number) ** 2
        values.append(value)
        seen.add(item)
        table.append(f"{item} & {value} " + r"\\")
    table += [f"Total & {sum(values)} " + r"\\", r"\end{tabular}"]
    summary = {"items": len(values), "run": config["run"], "total": sum(values), "values": values}
    (out / "table.tex").write_bytes(("\n".join(table) + "\n").encode())
    (out / "summary.json").write_bytes((json.dumps(summary, sort_keys=True) + "\n").encode())


if __name__ == "__main__":
    if len(sys.argv) != 4:
        raise SystemExit("usage: run.py INPUT.csv CONFIG.json EXISTING-OUTPUT-DIRECTORY")
    reproduce(*(Path(name) for name in sys.argv[1:]))
