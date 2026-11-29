"""Bounded native stdlib computation and independently authored oracle protocol."""

from decimal import Decimal, InvalidOperation, localcontext
import json
from pathlib import Path
import platform
import re
import sys

from . import contract2, model, profiles

TOOL_FILES = {"computation/run.py": "compute-source", "computation/oracle.py": "compute-source",
              "computation/config.json": "compute-input", "computation/DEPENDENCIES.json": "compute-lock"}


def tolerance(value):
    model.require(isinstance(value, str) and re.fullmatch(r"(?:0|[1-9][0-9]{0,3})(?:\.[0-9]{1,12})?", value),
                  "invalid nonfinite or negative tolerance")
    return Decimal(value)


def policy(plan):
    model.keys(plan, {"method", "run", "adapter", "inputs", "outputs", "seed", "limits"}, "computation plan")
    for key in ("method", "run"):
        model.require(isinstance(plan[key], str) and contract2.TOKEN.fullmatch(plan[key]), f"invalid {key} identity")
    model.require(plan["adapter"] == "python-stdlib-v2", "unsupported computation adapter")
    model.require(plan["seed"] is None or type(plan["seed"]) is int and 0 <= plan["seed"] <= 2**32 - 1,
                  "invalid deterministic seed")
    contract2.safe_text(plan["limits"], "computation limits")
    model.require(isinstance(plan["inputs"], list) and plan["inputs"] and len(set(plan["inputs"])) == len(plan["inputs"]),
                  "invalid computation input inventory")
    for path in plan["inputs"]:
        model.require(model.portable(path).parts[:2] == ("computation", "inputs"), "input must be a declared local data path")
    outputs = plan["outputs"]
    model.require(isinstance(outputs, dict) and outputs, "missing computation result declarations")
    for name, rules in outputs.items():
        model.require(len(model.portable(name).parts) == 1, "result path is not a portable output file")
        model.keys(rules, {"comparison", "absolute_tolerance", "units", "count"}, "result comparison")
        limit = tolerance(rules["absolute_tolerance"])
        mode = rules["comparison"]
        model.require((mode == "exact" and limit == 0 and rules["units"] == "" and rules["count"] is None) or
                      (mode == "numeric-json" and Path(name).suffix == ".json" and
                       type(rules["count"]) is int and 1 <= rules["count"] <= 2000 and
                       isinstance(rules["units"], str) and contract2.TOKEN.fullmatch(rules["units"])),
                      "invalid computation output shape, units or policy")


def read_inputs(root, prefix, m):
    plan = m["plans"]["computation"]
    policy(plan)
    roles = TOOL_FILES | {name: "compute-input" for name in plan["inputs"]}
    roles |= {f"results/{name}": "compute-result" for name in plan["outputs"]}
    actual = {item["path"]: item["role"] for item in m["artifacts"]
              if item["path"].split("/", 1)[0] in {"computation", "results"}}
    model.require(actual == roles, "declared result or input inventory differs from adapter plan")
    result = {}
    seals = {row["path"]: row["sha256"] for row in m["artifacts"]}
    for name in roles:
        data = model.raw(root, f"{prefix}/{name}")
        model.require(model.digest(data) == seals[name], f"changed computation input: {name}")
        result[name] = data
    dep = model.decode(result["computation/DEPENDENCIES.json"])
    model.keys(dep, {"schema", "engine", "minimum_python", "third_party"}, "computation dependency lock")
    min_py = dep["minimum_python"]
    model.require(dep["schema"] == 2 and dep["engine"] == "CPython" and dep["third_party"] == [] and
                  isinstance(min_py, str) and re.fullmatch(r"3\.(?:11|12|13|14)", min_py),
                  "unapproved or unsupported computation environment lock")
    config = model.decode(result["computation/config.json"])
    model.require(isinstance(config, dict) and config.get("method") == plan["method"] and config.get("run") == plan["run"]
                  and "seed" in config and config["seed"] == plan["seed"],
                  "method, run identity or seed differs from the declared configuration")
    return result, dep


def decode_numbers(data, rules):
    try:
        value = json.loads(data.decode("utf-8"), object_pairs_hook=model.unique_object,
                           parse_constant=model.forbidden_constant, parse_float=Decimal, parse_int=Decimal)
    except InvalidOperation as exc:
        raise model.Invalid("nonfinite numeric result") from exc
    model.keys(value, {"units", "values"}, "numeric result")
    entries = value["values"]
    model.require(value["units"] == rules["units"] and isinstance(entries, list) and len(entries) == rules["count"] and
                  all(isinstance(x, Decimal) and x.is_finite() and -40 <= x.as_tuple().exponent <= 30 and
                      len(x.as_tuple().digits) <= 60 and x.copy_abs() <= Decimal("1e30") for x in entries),
                  "nonfinite or mismatched numeric result shape/units")
    return entries


def compare(a, b, rules, what):
    if rules["comparison"] == "exact":
        model.require(a == b, f"{what} exact result bytes differ")
        return "0"
    observed = decode_numbers(a, rules)
    expected = decode_numbers(b, rules)
    with localcontext() as ctx:
        ctx.prec = 100
        worst = max(abs(x - y) for x, y in zip(observed, expected, strict=True))
    model.require(worst <= tolerance(rules["absolute_tolerance"]), f"{what} numeric result exceeds tolerance")
    return str(worst)


def build(root, prefix, m, work, log):
    plan = m["plans"]["computation"]
    files, lock = read_inputs(root, prefix, m)
    model.require(platform.python_implementation() == "CPython" and
                  sys.version_info[:2] >= tuple(map(int, lock["minimum_python"].split("."))),
                  "native Python does not meet the declared reviewed lock")
    stage = work / "trusted-numeric"
    for path, data in files.items():
        if not path.startswith("results/"):
            model.put(stage, path, data)
    runtime = profiles.run([sys.executable, "-I", "-S", "--version"], stage, log, "numeric-runtime").strip()
    matches = {}
    for action in ("run", "oracle"):
        out = work / f"numeric-{action}"
        out.mkdir()
        profiles.run([sys.executable, "-I", "-S", "-B", f"computation/{action}.py",
                      str(stage / "computation/config.json"), str(stage / "computation/inputs"), str(out)],
                     stage, log, f"numeric-{action}")
        model.require({p.name for p in out.iterdir()} == plan["outputs"].keys(),
                      f"{action} result inventory is missing or unexpected")
        matches[action] = {n: model.raw(out, n) for n in plan["outputs"]}
    summary = {}
    for name, rules in sorted(plan["outputs"].items()):
        result = matches["run"][name]
        expected = matches["oracle"][name]
        sealed = files[f"results/{name}"]
        summary[name] = {
            "published_sha256": model.digest(sealed), "generated_sha256": model.digest(result),
            "oracle_sha256": model.digest(expected), "comparison": rules,
            "archive_error": compare(result, sealed, rules, "sealed archive"),
            "oracle_error": compare(result, expected, rules, "independent oracle"),
        }
    model.require(all(model.raw(stage, p) == data for p, data in files.items() if not p.startswith("results/")),
                  "compute source, input or config changed during execution")
    return {"status": "PASS", "method": plan["method"], "run": plan["run"], "seed": plan["seed"], "runtime": runtime,
            "inputs_sha256": {p: model.digest(data) for p, data in sorted(files.items()) if not p.startswith("results/")},
            "results": summary, "limit": plan["limits"]}
