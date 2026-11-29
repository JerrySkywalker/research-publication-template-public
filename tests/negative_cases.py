"""Negative coverage and one combined positive case using disposable synthetic copies."""

import json
import os
import shutil
import zipfile

from rptlib import archive, model


def formal(q):
    source_path = "formal/RPTProof/Arithmetic.lean"
    _, target, _ = q.mutate("read-original-proof", "P001")
    original = (target / source_path).read_text("utf-8")
    head = original.split("theorem twice_succ", 1)[0]
    signature = "theorem twice_succ (n : Nat) : twice (n + 1) = twice n + 2"
    direct = " := congrArg Nat.succ (Nat.succ_add n n)\nend RPTProof\n"
    replacements = {
        "missing": (head + "end RPTProof\n", "missing accepted theorem"),
        "sorry-direct": (head + signature + " := by sorry\nend RPTProof\n", "sorryAx"),
        "sorry-transitive": (head + signature.replace("twice_succ", "hidden") +
                             " := by sorry\n" + signature + " := hidden n\nend RPTProof\n", "sorryAx"),
        "unapproved-axiom": (head + signature.replace("theorem twice_succ", "axiom assumption") +
                             "\n" + signature + " := assumption n\nend RPTProof\n", "unapproved transitive axioms"),
        "changed-statement": (head + "theorem twice_succ (n : Nat) : twice n = twice n := rfl\nend RPTProof\n",
                              "locked statement changed"),
        "changed-hypothesis": (head + signature.replace("(n : Nat)", "(n : Nat) (_h : n = 0)") + direct,
                               "locked statement changed"),
        "changed-definition": (head.replace("n + n", "n") +
                               "theorem twice_succ (n : Nat) : twice n = twice n := rfl\nend RPTProof\n",
                               "locked definition changed"),
    }
    for case, (replacement, expected) in replacements.items():
        root, target, m = q.mutate(case, "P001")
        model.put(target, source_path, replacement.encode())
        q.record(case, root, "P001", m)
        q.build(f"T04-{case}", root, "P001", profile="formal", reject=expected)
    root, target, m = q.mutate("draft-import", "P001")
    model.put(target, "formal/RPTProof/Draft.lean", b"def unpublishedFixture : Nat := 1\n")
    append(target / "formal/RPTProof.lean", b"import RPTProof.Draft\n")
    m["artifacts"].append(q.entry("formal/RPTProof/Draft.lean", "formal-source"))
    q.record("draft-import", root, "P001", m)
    q.build("T04-draft-import", root, "P001", profile="formal", reject="unexpected module in accepted import graph")
    for name, path in (("stale-lock", "formal/review/StatementLock.lean"),
                       ("stale-deps", "formal/lake-manifest.json")):
        root, target, _ = q.mutate(name, "P001")
        append(target / path, b"\n ")
        q.cli(f"T04-{name}", root, "validate", "P001", reject="artifact digest differs")
    root, _, m = q.mutate("wrong-declaration", "P001")
    m["claims"][-1]["target"] = "RPTProof.other"
    q.record("wrong-declaration", root, "P001", m)
    q.build("T04-wrong-declaration", root, "P001", profile="formal", reject="claim mapping differs")
    root, _, m = q.mutate("missing-label", "P001")
    m["claims"][-1]["label"] = "thm:absent"
    q.record("missing-label", root, "P001", m)
    q.cli("T04-missing-label", root, "validate", "P001", reject="claim label absent")
    root, target, m = q.mutate("added-Lake-dependency", "P001")
    append(target / "formal/lakefile.toml", b'\n[[require]]\nname = "unapproved"\n')
    q.record("added-Lake-dependency", root, "P001", m)
    q.cli("T04-unapproved-Lake-dependency", root, "validate", "P001", reject="unapproved Lake configuration")


def computation(q):
    edits = {
        "stale-input": ("computation/input.csv", b"item,value\nA,3\nB,3\nC,4\n", False, "artifact digest differs"),
        "changed-input": ("computation/input.csv", b"item,value\nA,3\nB,3\nC,4\n", True, "reproduced bytes differ"),
        "wrong-result": ("results/summary.json", b'{"total": 91}\n', True, "reproduced bytes differ"),
        "changed-tolerance": ("computation/config.json", b'{"tolerance": 1}\n', True, "configuration or tolerance"),
        "unapproved-dependency": ("computation/DEPENDENCIES.json", b'{"third_party": ["unapproved"]}\n',
                                  True, "unapproved computational dependency"),
    }
    for case, (path, data, record, expected) in edits.items():
        root, target, m = q.mutate(case, "P002")
        model.put(target, path, data)
        if record:
            q.record(case, root, "P002", m)
        q.build(f"T05-{case}", root, "P002", profile="computation", reject=expected)
    root, target, m = q.mutate("missing-result", "P002")
    (target / "results/table.tex").unlink()
    q.cli("T05-missing-result", root, "validate", "P002", reject="table.tex")
    root, target, m = q.mutate("missing-compute-binding", "P002")
    m["claims"][-1]["evidence"].remove("results/table.tex")
    model.put(target, model.MANIFEST, model.encoded(m))
    q.cli("T05-missing-compute-binding", root, "record", "P002", reject="incomplete computation claim mapping")


def metadata(q):
    edits = {
        "duplicate-claim": (lambda m: m["claims"].append(m["claims"][0]), "duplicate claim"),
        "invalid-id": (lambda m: m.update(id="bad"), "invalid publication ID"),
        "wrong-role": (lambda m: m["artifacts"][0].update(role="other"), "wrong role"),
        "invalid-version": (lambda m: m.update(version="4"), "invalid artifact version"),
        "undeclared-profile": (lambda m: m.update(profiles=[], tools={"manuscript": "latex-bibtex"}),
                               "undeclared profile"),
        "unmapped-formal-profile": (lambda m: m.update(claims=m["claims"][:1]), "profile/claim coverage"),
    }
    for case, (edit, expected) in edits.items():
        root, target, m = q.mutate(case, "P001")
        edit(m)
        model.put(target, model.MANIFEST, model.encoded(m))
        q.cli(f"T06-{case}", root, "record", "P001", reject=expected)
    root, target, m = q.mutate("duplicate-publication", "P001")
    dupe = root / "papers/P001-duplicate"
    shutil.copytree(target, dupe)
    m["slug"] = "duplicate"
    model.put(dupe, model.MANIFEST, model.encoded(m))
    q.cli("T06-duplicate-publication", root, "validate", reject="duplicate publication ID")
    root, target, m = q.mutate("duplicate-label", "P001")
    append(target / "manuscript/sections/body.tex", b"\n\\label{thm:twice}\n")
    q.record("duplicate-label", root, "P001", m)
    q.cli("T06-duplicate-label", root, "validate", reject="duplicate TeX label")
    root, target, _ = q.mutate("bad-fields", "P001")
    path = target / model.MANIFEST
    path.write_bytes(path.read_bytes().replace(b'{\n', b'{\n"schema": 1,\n', 1))
    q.cli("T06-duplicate-json-key", root, "validate", reject="duplicate JSON key")
    path.unlink()
    q.cli("T06-missing-manifest", root, "validate", reject="MANIFEST.yaml")
    root, target, m = q.mutate("combined-profiles", "P001")
    _, comp, _ = q.mutate("extra-computation-source", "P002")
    shutil.copytree(comp / "computation", target / "computation")
    q.install_computation(target, "P001", m)
    append(target / "manuscript/sections/body.tex",
           b"\n\\begin{table}[ht]\n\\input{rpt-results/table.tex}\n"
           b"\\caption{Synthetic combined result}\\label{tab:result}\n\\end{table}\n")
    q.record("combined-profiles", root, "P001", m)
    q.build("T06-combined-optional-profiles", root, "P001")


def disclosure(q, output, build):
    bundle, sha, approval = output
    base = model.decode(approval.read_bytes())
    edits = {
        "traversal": ("../outside.tex", "nonportable path"),
        "absolute": ("C:/outside.tex", "nonportable path"),
        "hidden-history": (".git/objects/xx", "nonportable path"),
        "windows-alias": ("hidden/CON.tex", "nonportable path"),
        "undeclared-file": ("papers/unrelated.tex", "approval differs"),
    }
    for case, (path, expected) in edits.items():
        altered = json.loads(json.dumps(base))
        altered["files"][0]["path"] = path
        no_bundle(q, case, build, altered, expected)
    for case, field, value, expected in (
        ("wrong-version", "version", "9.0.0", "wrong approval"),
        ("stale-approval", "sha256", "0" * 64, "approval differs"),
        ("wrong-mode", "mode", "100755", "unapproved mode"),
        ("missing-entry", "remove", "", "approval differs"),
    ):
        altered = json.loads(json.dumps(base))
        if field == "version":
            altered["version"] = value
        elif field == "remove":
            altered["files"].pop()
        else:
            altered["files"][0][field] = value
        no_bundle(q, case, build, altered, expected)
    root, target, m = q.mutate("denied-content", "P001")
    append(target / "README.md", b"RPT_DENY_CANARY: authored private marker\n")
    q.record("denied-content", root, "P001", m)
    q.cli("T08-denied-content", root, "propose", "P001", "--build", build,
          reject="restricted synthetic content")
    root, target, _ = q.mutate("link", "P001")
    shelf = target / "formal"
    saved = q.out / "unapproved-link-target"
    shelf.rename(saved)
    if os.name == "nt":
        import _winapi
        _winapi.CreateJunction(str(saved), str(shelf))
    else:
        shelf.symlink_to(saved, target_is_directory=True)
    q.cli("T08-link-reparse", root, "validate", "P001", reject="link/reparse point denied")
    root, target, m = q.mutate("restricted-dependency", "P001")
    append(target / "manuscript/sections/body.tex", b"\\input{../../restricted.tex}\n")
    q.record("restricted-dependency", root, "P001", m)
    q.cli("T08-unapproved-tex-dependency", root, "validate", "P001", reject="unapproved TeX source dependency")
    with zipfile.ZipFile(bundle) as z:
        payload = {name: z.read(name) for name in z.namelist()}
    payload["unreviewed.txt"] = b"extra synthetic archive entry\n"
    del payload[archive.SUMS]
    payload[archive.SUMS] = archive.checksums(payload)
    changed = q.bundles / "unexpected.zip"
    changed.write_bytes(archive.archive_bytes(payload))
    q.cli("T09-tampered-archive-inventory", q.instance, "verify-package", "--archive", changed, "--sha256",
          model.digest(changed.read_bytes()), reject="unexpected or missing entry")
    changed = q.bundles / "tampered.zip"
    data = bundle.read_bytes()
    changed.write_bytes(data[:-1] + bytes([data[-1] ^ 1]))
    q.cli("T09-tampered-archive-digest", q.instance, "verify-package", "--archive", changed, "--sha256",
          sha, reject="archive SHA-256 differs")


def append(path, data):
    path.write_bytes(path.read_bytes() + data)


def no_bundle(q, case, build, altered, expected):
    candidate = q.approvals / f"deny-{case}.json"
    candidate.write_bytes(model.encoded(altered))
    out = q.bundles / f"denied-{case}.zip"
    q.cli(f"T08-{case}", q.instance, "package", "P001", "--build", build,
          "--approval", candidate, "--out", out, reject=expected)
    assert not out.exists()


def negatives(q, output, build):
    disclosure(q, output, build)
    metadata(q)
    computation(q)
    formal(q)
