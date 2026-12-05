"""Approved native Lean Core and Mathlib plans with independent compiled checking."""

from dataclasses import dataclass
from pathlib import Path
import os
import re
import shutil
import tomllib

from . import contract2, model, profiles

IDENT = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,63}")
PUBLIC_ROOTS = ["Init", "Lean", "Std"]
# The pinned Mathlib import closure uses Lake.Config from the exact native toolchain.
MATHLIB_ROOTS = ["Lake", "Mathlib", "Aesop", "Batteries", "Cli", "ImportGraph", "LeanSearchClient",
                 "Plausible", "ProofWidgets", "Qq"]
STANDARD_AXIOMS = {"propext", "Classical.choice", "Quot.sound"}
LOCK_FILES = {"lean-toolchain", "lakefile.toml", "lake-manifest.json", "review/Expected.lean"}
BASE = Path(__file__).resolve().parent


@dataclass(frozen=True)
class NativeProfile:
    version: str
    commit: str
    lock_name: str | None = None
    bin_env: str = "RPT_LEAN_BIN"
    cache_env: str = "RPT_PUBLIC_LEAN_CACHE"


NATIVE_PROFILES = {
    "core": NativeProfile(profiles.LEAN_VERSION, profiles.LEAN_COMMIT),
    "mathlib-4.36.0": NativeProfile(profiles.LEAN_VERSION, profiles.LEAN_COMMIT, "lean-public-lock.json"),
    "mathlib-4.35.0": NativeProfile("4.35.0", "eb6cafb7290e8bd5f2937522d8d804f58f02bafc",
                                    "lean-public-lock-4.35.0.json", "RPT_LEAN_435_BIN", "RPT_PUBLIC_LEAN_435_CACHE"),
}


def identifiers(values, what, *, dotted=False):
    regexp = contract2.DECLARATION if dotted else IDENT
    model.require(isinstance(values, list) and len(values) == len(set(values)) and
                  all(isinstance(v, str) and regexp.fullmatch(v) for v in values),
                  f"invalid {what}")


def spec(plan):
    model.keys(plan, {"package", "library", "public", "modules", "claims", "definitions", "axioms"}, "formal plan")
    for field in ("package", "library"):
        model.require(isinstance(plan[field], str) and IDENT.fullmatch(plan[field]), f"invalid Lake {field}")
    model.require(isinstance(plan["public"], str) and plan["public"] in NATIVE_PROFILES,
                  "unknown or unreviewed Lean dependency family")
    lib = plan["library"]
    model.require(lib not in PUBLIC_ROOTS + MATHLIB_ROOTS + ["ExpectedEvidence", "Drafts", "Challenges"],
                  "library collides with reserved module root")
    modules = plan["modules"]
    model.require(isinstance(modules, list) and modules and modules[0] == lib, "accepted module root missing")
    identifiers(modules[1:], "accepted child modules", dotted=True)
    model.require(all(p.startswith(lib + ".") and not any(bit.lower() in {"draft", "drafts", "challenge", "challenges"}
                                                         for bit in p.split(".")) for p in modules[1:]),
                  "invalid or unaccepted module in plan")
    claims, definitions = plan["claims"], plan["definitions"]
    model.require(isinstance(claims, dict) and claims and isinstance(definitions, dict),
                  "a declaration and optional material definition locks must be specified")
    model.require(not claims.keys() & definitions.keys(), "duplicate declaration lock")
    for actual, expected in claims.items():
        model.keys(expected, {"kind", "expected"}, "claim lock")
        model.require(expected["kind"] in {"theorem", "definition"}, "unsupported declaration lock kind")
    names = list(claims) + list(definitions)
    identifiers(names, "actual declarations", dotted=True)
    model.require(all(n.startswith(lib + ".") for n in names), "declaration lies outside accepted library")
    expected = [r["expected"] for r in claims.values()] + list(definitions.values())
    identifiers(expected, "independent expected declarations", dotted=True)
    model.require(all(not n.startswith(lib + ".") for n in expected), "expected declarations must be independently authored")
    model.require(isinstance(plan["axioms"], list) and len(set(plan["axioms"])) == len(plan["axioms"]) and
                  set(plan["axioms"]) <= STANDARD_AXIOMS, "unreviewed or forbidden axiom policy")


def lock(plan, read):
    spec(plan)
    native = NATIVE_PROFILES[plan["public"]]
    model.require(read("lean-toolchain") == f"leanprover/lean4:v{native.version}\n".encode("ascii"),
                  "unqualified Lean toolchain")
    package, lib = plan["package"], plan["library"]
    cfg = {"name": package, "version": "1.0.0", "defaultTargets": [lib], "lean_lib": [{"name": lib}]}
    pinned = []
    if native.lock_name:
        pinned = model.decode((BASE / native.lock_name).read_bytes())
        first = pinned[0]
        cfg["require"] = [{"name": first["name"], "scope": first["scope"], "git": first["url"], "rev": first["rev"]}]
    model.require(tomllib.loads(read("lakefile.toml").decode("utf-8")) == cfg, "unapproved Lake configuration or root dependencies")
    lockfile = {"version": "1.3.0" if pinned else "1.1.0", "packagesDir": ".lake/packages", "packages": pinned,
                "name": package, "lakeDir": ".lake", "fixedToolchain": False}
    model.require(model.decode(read("lake-manifest.json")) == lockfile, "unapproved or stale materialized public dependency lock")
    return pinned


def files_for(root, prefix, m):
    plan = m["plans"]["formal"]
    spec(plan)
    files = {}
    for row in m["artifacts"]:
        name = row["path"]
        if not name.startswith("formal/"):
            continue
        relative = name.removeprefix("formal/")
        model.require(relative in LOCK_FILES or row["role"] == "formal-license" or
                      (row["role"] == "formal-source" and Path(relative).suffix == ".lean" and
                       (relative == plan["library"] + ".lean" or relative.startswith(plan["library"] + "/"))),
                      f"unreviewed formal file outside declared Lake project: {name}")
        data = model.raw(root, f"{prefix}/{name}")
        model.require(model.digest(data) == row["sha256"], f"changed formal input: {name}")
        files[relative] = data
    required = LOCK_FILES | {name.replace(".", "/") + ".lean" for name in plan["modules"]}
    model.require(required <= files.keys(), "missing declared formal lock or module")
    pinned = lock(plan, files.__getitem__)
    expected = files["review/Expected.lean"].decode("utf-8")
    expected_imports = re.findall(r"(?m)^\s*import\s+([A-Za-z0-9_.]+)", expected)
    roots = PUBLIC_ROOTS + (MATHLIB_ROOTS if pinned else [])
    model.require(all(name.split(".")[0] in roots for name in expected_imports) and
                  not re.search(r"\b(?:run_cmd|elab|macro|axiom|sorry|unsafe)\b", expected),
                  "unreviewed executable or publication-dependent expected declarations")
    return files, pinned


def canonical_origin(text):
    return text.strip().removesuffix("/").removesuffix(".git")


def verify_deps(pool, pinned, log, stage):
    model.plain(pool, directory=True)
    git = profiles.program("git")
    for row in pinned:
        path = pool / row["name"]
        model.plain(path, directory=True)
        model.require((path / ".git").is_dir() and not (path / ".git/objects/info/alternates").exists(),
                      f"public Git source missing or has alternates: {row['name']}")
        name = stage + "-" + row["name"]
        head = profiles.run([git, "rev-parse", "HEAD"], path, log, name + "-head").strip()
        origin = profiles.run([git, "config", "--get", "remote.origin.url"], path, log, name + "-origin").strip()
        status = profiles.run([git, "status", "--porcelain", "--untracked-files=normal"], path, log, name + "-status").strip()
        model.require(head == row["rev"] and canonical_origin(origin) == canonical_origin(row["url"]) and not status,
                      f"dirty, unpinned or private public source dependency: {row['name']}")


def quoted(names):
    return "[" + ", ".join("`" + name for name in names) + "]"


def audit_source(plan, pinned):
    source = (BASE / "lean-audit.template").read_text("utf-8")
    checks = [(actual, row["expected"], row["kind"] == "definition") for actual, row in plan["claims"].items()]
    checks += [(actual, expected, True) for actual, expected in plan["definitions"].items()]
    pairs = "[" + ", ".join(f"(`{actual}, `{expected}, {str(is_definition).lower()})"
                             for actual, expected, is_definition in checks) + "]"
    substitutions = {"@LIB@": plan["library"], "@MODULES@": quoted(plan["modules"]),
                     "@ROOTS@": quoted(PUBLIC_ROOTS + (MATHLIB_ROOTS if pinned else []) + ["ExpectedEvidence"]),
                     "@AXIOMS@": quoted(plan["axioms"]), "@CHECKS@": pairs}
    for before, after in substitutions.items():
        source = source.replace(before, after)
    return source.encode()


def build(root, prefix, m, work, log):
    plan = m["plans"]["formal"]
    files, pinned = files_for(root, prefix, m)
    native = NATIVE_PROFILES[plan["public"]]
    cwd = work / "formal"
    for name, data in files.items():
        model.put(cwd, name, data)
    bin_dir = os.getenv(native.bin_env)
    if native.bin_env != "RPT_LEAN_BIN":
        model.require(bin_dir, f"declared native Lean binary directory unavailable: {native.bin_env}")
    lean, lake = (profiles.program(tool, bin_dir) for tool in ("lean", "lake"))
    version = profiles.run([lean, "--version"], cwd, log, "lean-version").strip()
    lake_version = profiles.run([lake, "--version"], cwd, log, "lake-version").strip()
    model.require(native.commit in version and f"version {native.version}" in version and
                  f"Lean version {native.version}" in lake_version, "unqualified effective native Lean or Lake")
    if pinned:
        configured = os.getenv(native.cache_env)
        model.require(configured, "declared public native Mathlib cache unavailable")
        pool = Path(configured).absolute()
        verify_deps(pool, pinned, log, "public-cache")
        destination = cwd / ".lake/packages"
        destination.mkdir(parents=True)
        for row in pinned:
            name = row["name"]
            shutil.copytree(pool / name, destination / name, symlinks=True)
        verify_deps(destination, pinned, log, "materialized-pre")
    profiles.run([lake, "build"], cwd, log, "lake-build", timeout=900)
    effective = profiles.run([lake, "env", "lean", "--version"], cwd, log, "effective-lean-version").strip()
    model.require(effective == version, "Lake selected a different native Lean toolchain")
    cache = cwd / ".lake/build/lib/lean"
    model.plain(cache, directory=True)
    profiles.run([lake, "env", "lean", "-o", str(cache / "ExpectedEvidence.olean"), "review/Expected.lean"],
                 cwd, log, "independent-expected", timeout=300)
    model.put(cwd, "review/RptAudit.lean", audit_source(plan, pinned))
    text = profiles.run([lake, "env", "lean", "review/RptAudit.lean"], cwd, log, "compiled-lock", timeout=300)
    mapped = set(plan["claims"]) | set(plan["definitions"])
    observed = set(re.findall(r"(?m)RPT2-LOCK PASS ([A-Za-z0-9_.]+)", text))
    model.require(observed == mapped, "compiled independent audit output missing accepted claim or definition")
    model.require(all(model.digest(model.raw(cwd, name)) == model.digest(data) for name, data in files.items()),
                  "formal inputs changed during build")
    if pinned:
        verify_deps(cwd / ".lake/packages", pinned, log, "materialized-post")
    return {"status": "PASS", "lean": effective, "lake": lake_version, "package": plan["package"],
            "modules": plan["modules"], "claims": sorted(observed), "axioms": sorted(plan["axioms"]),
            "reported_axioms": re.findall(r"RPT2-AXIOMS ([A-Za-z0-9_.]+) ([^\r\n]+)", text),
            "input_sha256": {n: model.digest(files[n]) for n in sorted(files)},
            "public_deps": {row["name"]: row["rev"] for row in pinned},
            "limit": "Trusted native fixture. Actual prose agreement, science, and disclosure are separately reviewed."}
