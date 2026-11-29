"""Native checks for explicitly selected, trusted publication source."""

import csv
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tomllib

from .model import MANIFEST, decode, digest, encoded, keys, put, raw, require

LEAN_VERSION = "4.36.0"
LEAN_COMMIT = "611c117bfaf7b7ae1cfcf246ce6fba31e8f509e9"
TEX_INPUT = re.compile(r"\\(input|include|bibliography|includegraphics)(?:\[[^\]]*\])?\s*\{([^{}]+)\}")
TEX_BLOCK = re.compile(r"\\(?:write18|openin|openout|read|directlua|immediate|usepackage|RequirePackage|includeonly)\b")
TEX_CLASS = re.compile(r"\\documentclass\s*\{([^{}]+)\}")
TEX_STYLE = re.compile(r"\\bibliographystyle\s*\{([^{}]+)\}")
TEX_LABEL = re.compile(r"\\label\s*\{([^{}]+)\}")
TEX_REFS = re.compile(r"\\(?:ref|pageref)\s*\{([^{}]+)\}")
TEX_CITES = re.compile(r"\\cite\s*\{([^{}]+)\}")


def env():
    kept = ("PATH", "HOME", "USERPROFILE", "SYSTEMROOT", "WINDIR", "PATHEXT", "TMP", "TEMP",
            "TMPDIR", "APPDATA", "LOCALAPPDATA", "PROGRAMDATA", "XDG_CACHE_HOME", "LANG",
            "SSL_CERT_FILE", "SSL_CERT_DIR", "HTTPS_PROXY", "HTTP_PROXY", "NO_PROXY",
            "https_proxy", "http_proxy", "no_proxy")
    result = {k: os.environ[k] for k in kept if k in os.environ}
    result.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
                  GIT_TERMINAL_PROMPT="0", PYTHONNOUSERSITE="1", TZ="UTC")
    return result


def program(name, directory=None):
    found = shutil.which(name, path=str(directory)) if directory else shutil.which(name)
    require(found, f"native tool unavailable: {name}")
    return str(Path(found).absolute())


def run(args, cwd, log_dir, stem, timeout=180):
    process = subprocess.run(args, cwd=cwd, env=env(), capture_output=True,
                             timeout=timeout, check=False)
    transcript = process.stdout + process.stderr
    put(log_dir, f"{stem}.txt", transcript)
    out = transcript.decode("utf-8", errors="replace")
    require(process.returncode == 0, f"{stem} exited {process.returncode}; see {log_dir / (stem + '.txt')}\n{out[-2600:]}")
    return out


def clean_tex(data):
    source = data.decode("utf-8")
    return "\n".join(re.split(r"(?<!\\)%", line, maxsplit=1)[0] for line in source.splitlines())


def tex_contract(root, prefix, m):
    files = {entry["path"] for entry in m["artifacts"]}
    manuscript = sorted(p for p in files if p.startswith("manuscript/") and p.endswith(".tex"))
    shared = {f"rpt-shared/{item['path'][7:]}" for item in m["shared"]}
    tex_files = {x.removeprefix("manuscript/") for x in manuscript}
    tex_files |= shared
    if "computation" in m["profiles"]:
        tex_files.add("rpt-results/table.tex")
    labels, refs, cites = [], set(), set()
    main = clean_tex(raw(root, f"{prefix}/manuscript/main.tex"))
    require(TEX_CLASS.findall(main) == ["report" if m["kind"] == "thesis" else "article"] and
            TEX_STYLE.findall(main) == ["plain"], "unapproved LaTeX class or bibliography style")
    sources = [raw(root, f"{prefix}/{name}") for name in manuscript]
    sources += [raw(root, item["path"]) for item in m["shared"]]
    for data in sources:
        source = clean_tex(data)
        require(not TEX_BLOCK.search(source), "unsupported TeX command in trusted baseline")
        for action, name in TEX_INPUT.findall(source):
            if action == "bibliography":
                require(name == "references", "unapproved bibliography")
            else:
                require(action in {"input", "include"} and
                        (name in tex_files or name + ".tex" in tex_files),
                        f"unapproved TeX source dependency: {name}")
        labels += TEX_LABEL.findall(source)
        refs.update(TEX_REFS.findall(source))
        for group in TEX_CITES.findall(source):
            cites.update(name.strip() for name in group.split(","))
    require(len(labels) == len(set(labels)), "duplicate TeX label")
    require({c["label"] for c in m["claims"]} <= set(labels), "claim label absent from manuscript")
    require(refs <= set(labels), "unresolved manuscript reference")
    require(cites, "baseline manuscript requires a bibliography citation")
    bibliography = raw(root, f"{prefix}/manuscript/references.bib").decode("utf-8")
    require(not re.search(r"(?im)^\s*@preamble\b", bibliography), "unapproved bibliography preamble")
    known = re.findall(r"(?m)^@[A-Za-z]+\s*\{\s*([^,\s]+)\s*,", bibliography)
    require(len(known) == len(set(known)) and cites <= set(known), "unknown or duplicate bibliography key")
    return set(labels), cites


def build_tex(work, evidence, m, labels, cites, engine, *, recorder=False):
    cwd = work / "manuscript"
    require(engine in {"pdflatex", "tectonic"}, "unrecognized native TeX engine")
    tex = program(engine)
    version = run([tex, "--version"], cwd, evidence, "tex-version").splitlines()[0]
    if engine == "tectonic":
        args = [tex, "--untrusted", "--keep-logs", "--keep-intermediates"]
        if recorder:
            args += ["--makefile-rules", "rpt-deps.mk"]
        args += ["main.tex"]
        run(args, cwd, evidence, "tex", timeout=300)
        bibliography = "Tectonic integrated BibTeX"
    else:
        bibtex = program("bibtex")
        bibliography = run([bibtex, "--version"], cwd, evidence, "bibtex-version").splitlines()[0]
        args = [tex, "--disable-installer", "-no-shell-escape", "-interaction=nonstopmode",
                "-halt-on-error", "-file-line-error", "-recorder", "main.tex"]
        run(args, cwd, evidence, "tex-first")
        run([bibtex, "main"], cwd, evidence, "bibtex")
        run(args, cwd, evidence, "tex-second")
        run(args, cwd, evidence, "tex-final")
    aux = (cwd / "main.aux").read_text(encoding="utf-8", errors="replace")
    log = (cwd / "main.log").read_text(encoding="utf-8", errors="replace")
    observed_labels = set(re.findall(r"\\newlabel\{([^{}]+)\}", aux))
    observed_cites = set(re.findall(r"\\bibcite\{([^{}]+)\}", aux))
    require(labels <= observed_labels and cites <= observed_cites, "built manuscript lacks labels or citations")
    require(not re.search(r"undefined (?:references|citations)|(?:reference|citation) .{0,120} undefined|multiply defined",
                          log, re.I), "unresolved or duplicate compiled reference or citation")
    pdf = raw(cwd, "main.pdf")
    require(pdf.startswith(b"%PDF-") and pdf.rstrip().endswith(b"%%EOF"), "invalid engine PDF output")
    put(work, "manuscript.pdf", pdf)
    return {"status": "PASS", "engine": version, "bibliography": bibliography,
            "labels": sorted(observed_labels), "citations": sorted(observed_cites), "pdf_sha256": digest(pdf),
            "artifact_version": m["version"], "invocation": args[1:],
            "limit": "PDF bytes are identified individually. Byte-identical native rebuilds are not required."}


def lean_contract(formal):
    require(raw(formal, "lean-toolchain") == b"leanprover/lean4:v4.36.0\n", "Lean pin differs")
    config = tomllib.loads(raw(formal, "lakefile.toml").decode("utf-8"))
    require(config == {"name": "RPTProof", "version": "1.0.0", "defaultTargets": ["RPTProof"],
                       "lean_lib": [{"name": "RPTProof"}]}, "unapproved Lake configuration or dependency")
    lock = decode(raw(formal, "lake-manifest.json"))
    require(lock == {"version": "1.1.0", "packagesDir": ".lake/packages",
                     "packages": [], "name": "RPTProof", "lakeDir": ".lake",
                     "fixedToolchain": False}, "unapproved or stale Lake dependency lock")
    accepted = decode(raw(formal, "review/ACCEPTED.json"))
    keys(accepted, {"modules", "theorems", "axioms"}, "accepted Lean closure")
    require(accepted["modules"] == ["RPTProof", "RPTProof.Arithmetic"], "unapproved Lean module inventory")
    require(accepted["axioms"] == [], "unapproved Lean axiom policy")
    require(isinstance(accepted["theorems"], list) and accepted["theorems"] and
            len(set(accepted["theorems"])) == len(accepted["theorems"]),
            "invalid accepted declaration inventory")
    return accepted


def build_lean(work, evidence, m):
    cwd = work / "formal"
    accepted = lean_contract(cwd)
    declared = {c["target"] for c in m["claims"] if c["kind"] == "theorem"}
    require(declared == set(accepted["theorems"]), "Lean claim mapping differs from approved declarations")
    bin_dir = os.getenv("RPT_LEAN_BIN")
    lean, lake = program("lean", bin_dir), program("lake", bin_dir)
    version = run([lean, "--version"], cwd, evidence, "lean-version")
    require(f"version {LEAN_VERSION}" in version and LEAN_COMMIT in version, "unexpected native Lean version")
    lake_version = run([lake, "--version"], cwd, evidence, "lake-version").strip()
    require(f"Lean version {LEAN_VERSION}" in lake_version, "unexpected native Lake version")
    hashes = {name: digest(raw(cwd, name)) for name in ("lake-manifest.json", "lean-toolchain", "lakefile.toml")}
    run([lake, "build"], cwd, evidence, "lake-build", timeout=300)
    output = run([lake, "env", "lean", "review/StatementLock.lean"], cwd, evidence, "statement-lock", timeout=300)
    observed = sorted(set(re.findall(r"RPT-LOCK PASS (RPTProof\.[A-Za-z0-9_]+)", output)))
    require(observed == sorted(declared), "compiled Lean audit did not confirm all mapped claims")
    require(all(digest(raw(cwd, path)) == sha for path, sha in hashes.items()), "Lake changed a pinned input")
    return {"status": "PASS", "lean": version.strip(), "lake": lake_version, "hashes": hashes,
            "claims": observed, "modules": accepted["modules"], "allowed_axioms": accepted["axioms"],
            "limit": "Trusted source only. The compiled lock does not establish prose agreement or scientific validity."}


def computation_contract(cwd):
    lock = decode(raw(cwd, "computation/DEPENDENCIES.json"))
    require(lock == {"schema": 1, "engine": "python-stdlib", "minimum_python": "3.11",
                     "third_party": []}, "unapproved computational dependency")
    config = decode(raw(cwd, "computation/config.json"))
    require(config == {"method": "integer-square-sum", "scale": 2, "seed": None,
                       "tolerance": 0, "run": "toy-integer-v1"}, "unapproved method, configuration or tolerance")
    require(sys.version_info >= (3, 11), "unsupported Python runtime")
    return config


def build_computation(work, evidence):
    config = computation_contract(work)
    runtime = run([sys.executable, "-I", "--version"], work, evidence, "python-version").strip()
    output = work / "reproduced"
    output.mkdir()
    run([sys.executable, "-I", "computation/run.py", "computation/input.csv",
         "computation/config.json", "reproduced"], work, evidence, "computation")
    names = {"summary.json", "table.tex"}
    require({x.name for x in output.iterdir()} == names, "unexpected generated result inventory")
    results = {}
    for name in sorted(names):
        actual = raw(output, name)
        require(actual == raw(work, f"results/{name}"), f"reproduced bytes differ: {name}")
        results[name] = digest(actual)
    with (work / "computation/input.csv").open(encoding="utf-8", newline="") as stream:
        rows = list(csv.reader(stream))
    require(rows and rows[0] == ["item", "value"] and len(rows) > 1, "invalid input inventory")
    expected = [config["scale"] * int(row[1]) ** 2 for row in rows[1:]]
    summary = decode(raw(output, "summary.json"))
    require(summary == {"items": len(expected), "run": config["run"], "total": sum(expected),
                        "values": expected}, "independent numeric oracle disagrees")
    return {"status": "PASS", "run": config["run"], "runtime": runtime, "tolerance": 0,
            "source_sha256": digest(raw(work, "computation/run.py")),
            "input_sha256": digest(raw(work, "computation/input.csv")),
            "config_sha256": digest(raw(work, "computation/config.json")), "results": results,
            "limit": "A deterministic arithmetic exercise with no independent physical or scientific validation."}


def build(root, prefix, m, out, profile, engine):
    require(m["review"] in {"pending", "synthetic-engineering"}, "unsupported execution scope")
    labels, cites = tex_contract(root, prefix, m)
    out.mkdir()
    logs = out / "logs"
    logs.mkdir()
    for item in m["artifacts"]:
        path = item["path"]
        category = path.split("/", 1)[0]
        if category in {"manuscript", "results"} or (category == "formal" and profile in {"all", "formal"}) or (
            category == "computation" and profile in {"all", "computation"}
        ):
            data = raw(root, f"{prefix}/{path}")
            require(digest(data) == item["sha256"], f"artifact changed after validation: {path}")
            put(out, path, data)
            if category == "results" and path == "results/table.tex":
                put(out, "manuscript/rpt-results/table.tex", data)
    for item in m["shared"]:
        data = raw(root, item["path"])
        require(digest(data) == item["sha256"], "shared artifact changed after validation")
        put(out, f"manuscript/rpt-shared/{item['path'][7:]}", data)
    receipt = {"id": m["id"], "version": m["version"], "schema": 1,
               "manifest_sha256": digest(raw(root, f"{prefix}/{MANIFEST}")),
               "platform": sys.platform, "profiles": {}}
    if profile in {"all", "manuscript"}:
        receipt["profiles"]["manuscript"] = build_tex(out, logs, m, labels, cites, engine)
    for name, builder in (("formal", build_lean), ("computation", build_computation)):
        if profile in {name, "all"}:
            if name not in m["profiles"]:
                result = {"status": "N/A", "reason": "optional profile absent"}
            elif name == "formal":
                result = builder(out, logs, m)
            else:
                result = builder(out, logs)
            receipt["profiles"][name] = result
    put(out, "BUILD-RECEIPT.json", encoded(receipt))
    return receipt
