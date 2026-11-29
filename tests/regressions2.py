"""Negative and lifecycle cases against the actual schema 2 adapters."""

from copy import deepcopy
from pathlib import Path
import zipfile
import zlib

from fixtures2 import ITEMS
from rptlib import archive, contract2, model


def append(target, name, data):
    path = target / name
    path.write_bytes(path.read_bytes() + data)


def tex_cases(q):
    for label, change, pattern in (
        ("missing-ref", b"\\ref{sec:absent}\n", "unresolved label"),
        ("missing-cite", b"\\cite{unknown}\n", "unresolved or duplicate bibliography"),
        ("missing-graphics", b"\\includegraphics{figures/absent.png}\n", "missing or undeclared graphics"),
        ("missing-input", b"\\input{unknown.tex}\n", "missing or undeclared TeX input"),
        ("undeclared-package", b"\\usepackage{notdeclared}\n", "undeclared TeX package"),
        ("forbidden-execution", b"\\write18{Synthetic marker}\n", "executable TeX construct"),
        ("duplicate-label", b"\\label{eq:double}\n", "duplicate TeX label"),
    ):
        root, target, _ = q.copy_case(label, "P001")
        append(target, "manuscript/sections/body.tex", change)
        q.snapshot(f"prepare-{label}", root, "P001")
        q.cli(f"T02-{label}", root, "validate", "P001", reject=pattern)
    root, target, _ = q.copy_case("image-metadata", "P001")
    image = target / "manuscript/figures/steps.png"
    data = image.read_bytes()
    payload = b"tEXtTitle\0unreviewed synthetic note"
    extra = (len(payload) - 4).to_bytes(4, "big") + payload + zlib.crc32(payload).to_bytes(4, "big")
    image.write_bytes(data[:-12] + extra + data[-12:])
    q.snapshot("prepare-image-metadata", root, "P001")
    q.cli("T09-deny-undeclared-image-metadata", root, "validate", "P001", reject="unreviewed or invalid PNG chunk")


def formal_cases(q):
    relative = "formal/GridNotes/Integer.lean"
    source = (q.instance / ITEMS["P004"][0] / relative).read_text("utf-8")
    head = source.split("theorem step", 1)[0]
    theorem = "theorem step (n : Nat) : twice (n + 1) = twice n + 2"
    proof = " := congrArg Nat.succ (Nat.succ_add n n)\n"
    close = "end GridNotes.Core\n"
    cases = {
        "generic-no-decl": (head + close, "accepted declaration missing"),
        "generic-direct-sorry": (head + theorem + " := by sorry\n" + close, "sorryAx"),
        "generic-indirect-sorry": (head + theorem.replace("step", "shadow") + " := by sorry\n" + theorem +
                                   " := shadow n\n" + close, "sorryAx"),
        "generic-unapproved-axiom": (head + theorem.replace("theorem step", "axiom assumptions") + "\n" +
                                     theorem + " := assumptions n\n" + close, "unapproved transitive axiom"),
        "generic-changed-type": (head + "theorem step (n : Nat) : twice n = twice n := rfl\n" + close,
                                 "locked statement or hypotheses changed"),
        "generic-changed-premise": (head + theorem.replace("(n : Nat)", "(n : Nat) (_h : n = 0)") + proof + close,
                                    "locked statement or hypotheses changed"),
        # Preserve the independently reviewed statement itself while changing its separately bound definition.
        "generic-changed-def": (head.replace("n + n", "n") +
                                "theorem step (n : Nat) : (n + 1) + (n + 1) = (n + n) + 2" + proof + close,
                                "locked definition changed"),
    }
    for name, (data, pattern) in cases.items():
        root, target, _ = q.copy_case(name, "P004")
        model.put(target, relative, data.encode())
        q.snapshot("prepare-" + name, root, "P004")
        q.build("T04-" + name, root, "P004", profile="formal", reject=pattern)
    root, target, m = q.copy_case("generic-draft-import", "P004")
    model.put(target, "formal/GridNotes/Draft.lean", b"def tailFixture : Nat := 3\n")
    append(target, "formal/GridNotes.lean", b"import GridNotes.Draft\n")
    m["artifacts"].append(q.entry("formal/GridNotes/Draft.lean", "formal-source"))
    q.write_manifest(target, m)
    q.snapshot("prepare-generic-draft-import", root, "P004")
    q.build("T04-generic-draft-import", root, "P004", profile="formal", reject="unapproved module")
    root, target, _ = q.copy_case("stale-generic-formal-lock", "P004")
    append(target, "formal/review/Expected.lean", b"\n-- Synthetic unreviewed update.\n")
    q.cli("T04-stale-expected-lock", root, "validate", "P004", reject="artifact digest differs")
    root, target, m = q.copy_case("wrong-generic-mapping", "P004")
    m["claims"][1]["target"] = "OtherNamespace.Missing"
    q.write_manifest(target, m)
    q.cli("T04-wrong-claim-mapping", root, "record", "P004", reject="formal plan/claim mapping differs")
    root, target, _ = q.copy_case("changed-public-pin", "P002")
    lock = target / "formal/lake-manifest.json"
    m = model.decode(lock.read_bytes())
    m["packages"][0]["rev"] = "0" * 40
    lock.write_bytes(model.encoded(m))
    q.snapshot("prepare-changed-public-pin", root, "P002")
    q.cli("T04-changed-public-pin", root, "validate", "P002", reject="unapproved or stale")
    root, _, _ = q.copy_case("missing-public-deps", "P002")
    current = q.env.pop("RPT_PUBLIC_LEAN_CACHE", None)
    try:
        q.build("T04-missing-public-deps", root, "P002", profile="formal", reject="public native Mathlib cache unavailable")
    finally:
        if current:
            q.env["RPT_PUBLIC_LEAN_CACHE"] = current


def compute_cases(q):
    edits = (
        ("wrong-oracle", "computation/oracle.py", b'\n(out / "means.json").write_text('
         b'\'{"units":"unitless","values":[0,0]}\',encoding="utf-8")\n', "independent oracle numeric result exceeds tolerance"),
        ("nonfinite-oracle", "computation/oracle.py", b'\n(out / "means.json").write_text('
         b'\'{"units":"unitless","values":[NaN,0]}\',encoding="utf-8")\n', "invalid JSON constant"),
        ("wrong-output", "computation/run.py", b'\n(out / "means.json").unlink()\n', "result inventory"),
    )
    for name, path, data, pattern in edits:
        root, target, _ = q.copy_case(name, "P003")
        append(target, path, data)
        q.snapshot("prepare-" + name, root, "P003")
        q.build("T06-" + name, root, "P003", profile="computation", reject=pattern)
    root, target, m = q.copy_case("bad-tolerance", "P003")
    m["plans"]["computation"]["outputs"]["means.json"]["absolute_tolerance"] = "-1"
    q.write_manifest(target, m)
    q.snapshot("prepare-bad-tolerance", root, "P003")
    q.cli("T06-invalid-tolerance", root, "validate", "P003", reject="nonfinite or negative tolerance")
    for name, path, mutate, pattern in (
        ("bad-numeric-deps", "computation/DEPENDENCIES.json", lambda d: d.update(third_party=["unapproved"]), "unapproved or unsupported computation environment lock"),
        ("wrong-method", "computation/config.json", lambda d: d.update(method="wrong"), "method, run identity or seed"),
        ("bad-result-shape", "results/means.json", lambda d: d.update(units="another-unit"), "numeric result shape/units"),
    ):
        root, target, _ = q.copy_case(name, "P003")
        file = target / path
        d = model.decode(file.read_bytes())
        mutate(d)
        file.write_bytes(model.encoded(d))
        q.snapshot("prepare-" + name, root, "P003")
        q.build("T06-" + name, root, "P003", profile="computation", reject=pattern)
    root, target, _ = q.copy_case("stale-new-input", "P003")
    append(target, "computation/inputs/values.csv", b"A,9.1\n")
    q.cli("T06-stale-input", root, "validate", "P003", reject="artifact digest differs")


def authority_cases(q, records):
    root, target, m = q.copy_case("orthogonal-observation", "P004")
    observation = "evidence/OBSERVED.json"
    receipt = records["P004"]["build"] / "BUILD-RECEIPT.json"
    model.put(target, observation, receipt.read_bytes())
    m["artifacts"].append(q.entry(observation, "observation"))
    digest = contract2.subject(m)
    m["states"].update(formal="VERIFIED", computation="REPRODUCED")
    for dimension in ("formal", "computation"):
        m["bindings"][dimension] = {"subject_sha256": digest, "evidence": observation}
    q.write_manifest(target, m)
    m = q.snapshot("T07-observed-two-independent-states", root, "P004")
    assert (m["states"]["formal"], m["states"]["computation"], m["states"]["disclosure"],
            m["states"]["manuscript"], m["states"]["venue"]) == ("VERIFIED", "REPRODUCED", "PENDING", "DRAFT", "NOT_SUBMITTED")
    append(target, "manuscript/sections/body.tex", b"\nSynthetic revision text.\n")
    m = q.snapshot("T07-record-invalidates-stale-bindings", root, "P004")
    assert m["stale"] == ["computation", "formal"] and not m["bindings"]
    assert m["states"]["formal"] == "PARTIAL" and m["states"]["computation"] == "RECORDED"
    q.cli("T07-stale-readback", root, "validate", "P004")
    m["states"]["disclosure"] = "APPROVED"
    q.write_manifest(target, m)
    q.cli("T07-no-self-escalated-disclosure", root, "record", "P004", reject="disclosure binding")
    root, target, m = q.copy_case("recorded-unavailable", "P003")
    m["states"]["computation"] = "BLOCKED"
    q.write_manifest(target, m)
    q.snapshot("T05-honest-blocked-computation", root, "P003")
    q.cli("T05-blocked-with-recorded-limit", root, "validate", "P003")
    m["external"][0]["uri"] = "https://example.local/private.json"
    q.write_manifest(target, m)
    q.cli("T05-private-locator-denied", root, "record", "P003", reject="explicit public HTTPS path")


def archive_cases(q, records):
    selected = records["P001"]
    q.mark()
    forged = q.approvals / "forged-decision.json"
    original = model.decode(selected["decision"].read_bytes())
    fake = deepcopy(original)
    fake["test_fixture_decision"] = "synthetic-fixture-fabricated"
    forged.write_bytes(model.encoded(fake))
    q.cli("T08-forged-decision-digest", q.instance, "package", "P001", "--build", selected["build"],
          "--approval", forged, "--approval-sha256", selected["decision_sha"], "--out", q.bundles / "forged.zip",
          reject="fixture decision digest")
    old = q.approvals / "stale-decision.json"
    stale = deepcopy(original)
    stale["subject_sha256"] = "0" * 64
    old.write_bytes(model.encoded(stale))
    q.cli("T08-stale-decision-subject", q.instance, "package", "P001", "--build", selected["build"],
          "--approval", old, "--approval-sha256", model.digest(old.read_bytes()), "--out", q.bundles / "stale.zip",
          reject="fixture decision is stale")
    (q.instance / archive.STAGING).unlink()
    root, target, m = q.copy_case("changed-manifest-after-build", "P001")
    append(target, "manuscript/sections/appendix.tex", b"Changed synthetic prose.\n")
    q.snapshot("prepare-changed-subject", root, "P001")
    q.cli("T08-stale-observation", root, "propose", "P001", "--build", selected["build"],
          reject="different source manifest or subject")
    with zipfile.ZipFile(selected["bundle"]) as pack:
        data = {n: pack.read(n) for n in pack.namelist()}
    data["extra.txt"] = b"Unapproved synthetic addition\n"
    del data[archive.SUMS]
    data[archive.SUMS] = archive.checksums(data)
    name = q.bundles / "unexpected-extra.zip"
    name.write_bytes(archive.archive_bytes(data))
    q.cli("T09-rejected-extra-bundle-entry", q.out, "verify-package", "--archive", name,
          "--sha256", model.digest(name.read_bytes()), reject="unexpected or missing entry")


def exercise(q, evidence):
    tex_cases(q)
    compute_cases(q)
    authority_cases(q, evidence)
    archive_cases(q, evidence)
    formal_cases(q)
