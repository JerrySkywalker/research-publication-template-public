"""Exercise the independently selectable compatibility profiles on authored fixtures."""

import argparse
import os
from pathlib import Path
import shutil
import sys

from qualify_general import GeneralQualification, SOURCE
from fixtures2 import add_claim, install, role
from rptlib import contract2, lean2, model, tex2


def add_ams(q, *, local_class=False):
    pub = "P006" if local_class else "P005"
    prefix = f"papers/{pub}-ams-pairs"
    q.cli(f"ams-new-{pub}", q.instance, "new", pub, "ams-pairs", "--title", "Synthetic additive pairs")
    target = q.instance / prefix
    m = model.load_publication(q.instance, prefix)
    manuscript = target / "manuscript"
    shutil.copytree(SOURCE / "examples/ams/manuscript", manuscript, dirs_exist_ok=True)
    figure = manuscript / "figures/neutral.png"
    figure.parent.mkdir()
    shutil.copyfile(SOURCE / "examples/general/P001/manuscript/figures/steps.png", figure)

    main = manuscript / "main.tex"
    if local_class:
        source = main.read_text("utf-8").replace("[10pt,reqno]{amsart}", "{rptpair}")
        main.write_text(source, encoding="utf-8", newline="\n")
        model.put(manuscript, "rptpair.cls", b"\\ProvidesClass{rptpair}\n\\LoadClass[10pt,reqno]{amsart}\n\\endinput\n")
    plan = m["plans"]["manuscript"]
    plan.update({"class": "rptpair" if local_class else "amsart",
                 "packages": ["amssymb", "graphicx", "booktabs", "rptams"], "bib_style": "amsplain"})
    names = [path.relative_to(manuscript).as_posix() for path in manuscript.rglob("*") if path.is_file()]
    plan["files"] = sorted(set(names) - tex2.BASE)
    for name in plan["files"]:
        path = f"manuscript/{name}"
        m["artifacts"].append({"path": path, "role": role(path), "size": 0, "sha256": ""})
    m["claims"].clear()
    add_claim(m, "THM-001", "theorem", "thm:sample", "ordinary", ["manuscript/sections/body.tex"])
    q.write_manifest(target, m)
    q.cli(f"ams-record-{pub}", q.instance, "record", pub)
    assert shutil.which("lean", path=q.plain_path) is None and shutil.which("lake", path=q.plain_path) is None
    build = q.builds / f"ams-{pub}"
    q.cli(f"ams-{pub}", q.instance, "build", pub, "--profile", "manuscript",
          "--engine", q.engine, "--out", build, plain=True)
    receipt = model.decode((build / "BUILD-RECEIPT.json").read_bytes())
    record = receipt["profiles"]["manuscript"]
    assert record["status"] == "PASS"
    assert set(receipt["profiles"]) == {"manuscript"}
    labels = set(record["labels"])
    ams_auxiliary = {f"tocindent{depth}" for depth in range(-1, 4)}
    assert labels - ams_auxiliary == {
        "def:total", "lem:add", "thm:sample", "eq:total", "tab:pair", "fig:fixture", "sec:notation"
    }
    assert record["citations"] == ["knuth1984"]
    assert "figures/neutral.png" in record["observed_dependencies"]["local_sources"]
    assert "rptams.sty" in record["observed_dependencies"]["local_sources"]
    if local_class:
        assert "rptpair.cls" in record["observed_dependencies"]["local_sources"]
    return prefix


def reject_ams_changes(q, prefix, wrapper):
    manuscript = q.instance / prefix / "manuscript"
    cases = [
        ("main.tex", b"10pt,reqno", b"unknownoption", "unqualified amsart class option"),
        ("main.tex", b"bibliographystyle{amsplain}", b"bibliographystyle{unknown}", "actual TeX declarations differ"),
        ("sections/body.tex", b"cite{knuth1984}", b"cite{unknown}", "unresolved or duplicate bibliography key"),
        ("sections/body.tex", b"ref{fig:fixture}", b"ref{fig:missing}", "unresolved label or claim"),
        ("preamble.tex", b"\\theoremstyle", b"\\input{../outside.tex}\n\\theoremstyle", "missing or undeclared TeX input"),
        ("preamble.tex", b"\\theoremstyle", b"\\immediate\\write18{forbidden}\n\\theoremstyle", "unsupported executable TeX"),
    ]
    for number, (name, before, after, error) in enumerate(cases, 1):
        path = manuscript / name
        original = path.read_bytes()
        assert original.count(before) >= 1
        try:
            path.write_bytes(original.replace(before, after, 1))
            q.cli(f"ams-record-negative-{number}", q.instance, "record", "P005")
            q.cli(f"ams-reject-{number}", q.instance, "validate", "P005", reject=error)
        finally:
            path.write_bytes(original)
            q.cli(f"ams-restore-{number}", q.instance, "record", "P005")

    local = q.instance / wrapper / "manuscript/rptpair.cls"
    original = local.read_bytes()
    try:
        local.write_bytes(original.replace(b"\\LoadClass", b"\\PassOptionsToClass{twoside}{amsart}\n\\LoadClass", 1))
        q.cli("ams-record-forwarded-option", q.instance, "record", "P006")
        q.cli("ams-reject-forwarded-option", q.instance, "validate", "P006", reject="undeclared forwarded amsart options")
    finally:
        local.write_bytes(original)
        q.cli("ams-restore-forwarded-option", q.instance, "record", "P006")


def recorded_receipt_revision(q, prefix):
    root, pub = q.instance, "P005"
    target = root / prefix
    m = model.load_publication(root, prefix)
    receipt = model.encoded({"fixture": "recorded-only", "native_tool": "Lean 4.36.0",
                             "output_sha256": model.digest(b"neutral synthetic output")})
    m["external"] = [{"id": "neutral-receipt", "role": "proof",
                      "uri": "https://example.org/authored-fixture/receipt.json",
                      "version": "1" * 40, "sha256": model.digest(receipt), "size": len(receipt),
                      "access": "public-recorded", "locator": "Fixture.Addition",
                      "limits": "Synthetic locator. Receipt bytes modeled locally. No independent reproduction."}]
    m["states"]["formal"] = "PARTIAL"
    add_claim(m, "THM-002", "theorem", "sec:notation", "recorded", ["external:neutral-receipt"],
              "external:neutral-receipt")
    review = "evidence/EDITORIAL.json"
    digest = contract2.subject(m)
    model.put(target, review, model.encoded({"schema": 2, "subject_sha256": digest, "dimension": "manuscript",
              "decision": "REVIEWED", "authority": "independent-human-record", "reference": "Synthetic test fixture"}))
    m["artifacts"].append(q.entry(review, "authority"))
    m["states"]["manuscript"] = "REVIEWED"
    m["bindings"]["manuscript"] = {"subject_sha256": digest, "evidence": review}
    q.write_manifest(target, m)
    q.cli("external-recorded-synthetic-only", root, "record", pub)
    q.cli("external-recorded-valid", root, "validate", pub)
    m = model.load_publication(root, prefix)
    assert m["states"]["formal"] == "PARTIAL" and m["states"]["manuscript"] == "REVIEWED"
    m["external"][0]["access"] = "public-unavailable"
    m["external"][0]["limits"] = "Synthetic revision. External access no longer recorded."
    q.write_manifest(target, m)
    q.cli("external-revision-rejects-stale-review", root, "validate", pub, reject="stale manuscript binding")
    q.cli("external-revision-record", root, "record", pub)
    revised = model.load_publication(root, prefix)
    assert revised["stale"] == ["manuscript"] and revised["states"]["manuscript"] == "DRAFT"
    assert revised["states"]["formal"] == "PARTIAL" and revised["states"]["disclosure"] == "PENDING"
    assert revised["states"]["venue"] == "NOT_SUBMITTED" and not revised["bindings"]
    q.cli("external-revised-recorded-valid", root, "validate", pub)


def add_lean_435(q):
    pub = "P007"
    prefix = "papers/P007-pair-logic"
    q.cli("lean-435-new", q.instance, "new", pub, "pair-logic", "--title", "Synthetic arithmetic evidence")
    target = q.instance / prefix
    formal = target / "formal"
    shutil.copytree(SOURCE / "examples/lean-435", formal)
    plan = {
        "package": "pairNotes", "library": "PairNotes", "public": "mathlib-4.35.0",
        "modules": ["PairNotes", "PairNotes.Addition"],
        "claims": {"PairNotes.commuteIncremented": {"kind": "theorem", "expected": "ReviewedPair.additionOrder"}},
        "definitions": {"PairNotes.increment": "ReviewedPair.successor"},
        "axioms": ["propext", "Classical.choice", "Quot.sound"],
    }
    pinned = model.decode((lean2.BASE / "lean-public-lock-4.35.0.json").read_bytes())
    mathlib = pinned[0]
    model.put(formal, "lean-toolchain", b"leanprover/lean4:v4.35.0\n")
    model.put(formal, "lakefile.toml", (
        'name = "pairNotes"\nversion = "1.0.0"\ndefaultTargets = ["PairNotes"]\n'
        '[[lean_lib]]\nname = "PairNotes"\n[[require]]\nname = "mathlib"\n'
        f'scope = "{mathlib["scope"]}"\ngit = "{mathlib["url"]}"\nrev = "{mathlib["rev"]}"\n'
    ).encode())
    model.put(formal, "lake-manifest.json", model.encoded({
        "version": "1.3.0", "packagesDir": ".lake/packages", "packages": pinned,
        "name": "pairNotes", "lakeDir": ".lake", "fixedToolchain": False,
    }))
    m = model.load_publication(q.instance, prefix)
    m["plans"]["formal"] = plan
    m["profiles"].append("formal")
    m["states"]["formal"] = "PARTIAL"
    body = target / "manuscript/sections/body.tex"
    model.put(body.parent, body.name, b"\\section{Arithmetic}\\label{sec:pair}\n"
              b"Adding one to the first integer and summing commutes with writing the second summand first. "
              b"This synthetic claim has separately checked Lean evidence. See \\cite{knuth1984}.\n")
    reference = target / "manuscript/references.bib"
    shutil.copyfile(SOURCE / "examples/ams/manuscript/references.bib", reference)
    m["claims"].clear()
    add_claim(m, "THM-001", "theorem", "sec:pair", "compiled",
              ["formal/PairNotes/Addition.lean", "formal/review/Expected.lean"], "PairNotes.commuteIncremented")
    for path in sorted(formal.rglob("*")):
        if path.is_file():
            name = path.relative_to(target).as_posix()
            m["artifacts"].append({"path": name, "role": role(name), "size": 0, "sha256": ""})
    q.write_manifest(target, m)
    q.cli("lean-435-record", q.instance, "record", pub)
    return prefix


def independent_lean(q):
    legacy = install(q, "P002")
    prefix = add_lean_435(q)
    other = model.raw(legacy, model.MANIFEST)
    build_435 = q.build("lean-435-native", q.instance, "P007", profile="formal")
    build_436 = q.build("lean-436-native-alongside", q.instance, "P002", profile="formal")
    native = []
    for version, build in (("4.35.0", build_435), ("4.36.0", build_436)):
        receipt = model.decode(model.raw(build, "BUILD-RECEIPT.json"))["profiles"]["formal"]
        assert receipt["status"] == "PASS" and f"version {version}" in receipt["lean"]
        assert receipt["public_deps"] and receipt["reported_axioms"]
        native.append(receipt["public_deps"])
    assert native[0].keys() == native[1].keys() and native[0] != native[1]

    formal = q.instance / prefix / "formal"
    for filename, from_text, to_text, message in (
        ("lean-toolchain", b"v4.35.0", b"v4.36.0", "unqualified Lean toolchain"),
        ("lakefile.toml", b"56a005855ea17e0b0958f73ec801ae140b0a1679",
         b"fc4f59e577feb1a4956671bc04ac18aaaf8cd842", "unapproved Lake configuration"),
        ("lake-manifest.json", b"56a005855ea17e0b0958f73ec801ae140b0a1679",
         b"fc4f59e577feb1a4956671bc04ac18aaaf8cd842", "unapproved or stale materialized public dependency lock"),
    ):
        path = formal / filename
        original = path.read_bytes()
        assert from_text in original
        try:
            path.write_bytes(original.replace(from_text, to_text, 1))
            q.cli(f"lean-435-record-invalid-{filename}", q.instance, "record", "P007")
            q.cli(f"lean-435-reject-{filename}", q.instance, "validate", "P007", reject=message)
        finally:
            path.write_bytes(original)
            q.cli(f"lean-435-restore-{filename}", q.instance, "record", "P007")

    for variable, alternate, error in (
        ("RPT_LEAN_435_BIN", "RPT_LEAN_BIN", "unqualified effective native Lean or Lake"),
        ("RPT_PUBLIC_LEAN_435_CACHE", "RPT_PUBLIC_LEAN_CACHE", "dirty, unpinned or private public source dependency"),
    ):
        original = q.env[variable]
        try:
            q.env[variable] = q.env[alternate]
            q.cli(f"lean-reject-{variable}", q.instance, "build", "P007", "--profile", "formal",
                  "--out", q.builds / f"reject-{variable}", reject=error)
        finally:
            q.env[variable] = original
    reject_transitive_lean_changes(q)
    assert model.raw(legacy, model.MANIFEST) == other


def reject_transitive_lean_changes(q):
    native_variable = "RPT_PUBLIC_LEAN_435_CACHE"
    source = q.env[native_variable]
    correct, older = Path(source), Path(q.env["RPT_PUBLIC_LEAN_CACHE"])
    pool = q.cases / "transitive-public-graph"
    pool.mkdir()
    for name in ("mathlib", "plausible"):
        shutil.copytree(correct / name, pool / name, ignore=shutil.ignore_patterns(".lake"))
    q.env[native_variable] = str(pool)
    try:
        # Keep the authentic Mathlib root and put the wrong version of its first transitive leaf beneath it.
        leaf = pool / "plausible"
        canary = leaf / "rpt-synthetic-dirty-leaf.txt"
        canary.write_bytes(b"Authored neutral fixture.\n")
        q.cli("lean-435-reject-dirty-leaf", q.instance, "build", "P007", "--profile", "formal",
              "--out", q.builds / "reject-dirty-leaf", reject="dirty, unpinned or private public source dependency: plausible")
        canary.unlink()
        wrong = q.git("lean-436-leaf-pin", older / "plausible", "rev-parse", "HEAD")
        q.git("lean-materialize-wrong-transitive-leaf", leaf, "fetch", "--update-shallow", "--depth", "1",
              str(older / "plausible"), wrong)
        q.git("lean-switch-disposable-leaf", leaf, "checkout", "--detach", "FETCH_HEAD")
        q.cli("lean-435-reject-wrong-leaf", q.instance, "build", "P007", "--profile", "formal",
              "--out", q.builds / "reject-wrong-leaf", reject="dirty, unpinned or private public source dependency: plausible")
    finally:
        q.env[native_variable] = source


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=lambda value: Path(value).absolute(), required=True)
    parser.add_argument("--engine", choices=["pdflatex", "tectonic"], required=True)
    parser.add_argument("--plain-path", required=True)
    parser.add_argument("--ams-only", action="store_true")
    args = parser.parse_args()
    q = GeneralQualification(args.out, args.engine, args.plain_path)
    for key in ("RPT_LEAN_435_BIN", "RPT_PUBLIC_LEAN_435_CACHE"):
        if key in os.environ:
            q.env[key] = os.environ[key]
    anchor = q.exact_source()
    prefix = add_ams(q)
    wrapper = add_ams(q, local_class=True)
    reject_ams_changes(q, prefix, wrapper)
    recorded_receipt_revision(q, prefix)
    if not args.ams_only:
        independent_lean(q)
    model.put(q.out, "COMPATIBILITY-QUALIFICATION.json", model.encoded({
        **anchor, "platform": sys.platform, "engine": args.engine, "ams_only": args.ams_only, "results": q.results,
    }))


if __name__ == "__main__":
    main()
