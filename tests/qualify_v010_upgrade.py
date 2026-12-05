"""Exercise clean adoption and reviewed upgrade of a populated public v0.1.0 collection."""

import argparse
from pathlib import Path
import sys
import zipfile

from qualify_general import GeneralQualification, SOURCE
from fixtures2 import install
from rptlib import contract2, model


PUBLIC_V010_COMMIT = "29f920454c6fe83b77d0e2900bcb2be014b5b58f"
PUBLIC_V010_SHA = "d60aac290d328227d967f825a1a7d6303c355c23cb1a902f9bf2077e221f2f85"


def archive_files(path):
    with zipfile.ZipFile(path) as archive:
        return {name: archive.read(name) for name in archive.namelist() if not name.endswith("/")}


def template_delta(old_archive, new_archive, root):
    old = archive_files(old_archive)
    new = archive_files(new_archive)
    files = {
        name for name in old.keys() | new.keys() if name.startswith(("scripts/", "docs/", "templates/"))
        or name in {".gitattributes", ".gitignore", "VERSION", "CHANGELOG.md"}
    }
    actions = {}
    for name in sorted(files):
        target = root / name
        existing = target.read_bytes() if target.is_file() else None
        if name not in new:
            actions[name] = "PRESERVE_RETIRED_TEMPLATE_PATH"
        elif existing == new[name]:
            actions[name] = "KEEP_EXACT"
        elif existing == old.get(name):
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(new[name])
            actions[name] = "COPY_REVIEWED_TEMPLATE_PATH"
        else:
            actions[name] = "PRESERVE_INSTANCE_ADAPTATION"
    assert actions["docs/COLLECTION.md"] == "PRESERVE_INSTANCE_ADAPTATION"
    assert actions["scripts/rptlib/lean-public-lock-4.35.0.json"] == "COPY_REVIEWED_TEMPLATE_PATH"
    return actions


def upgrade(q, public_zip):
    anchor = q.exact_source()
    root = q.out / "stable-collection"
    candidate_tool = SOURCE / "scripts/rpt.py"
    q.cli("stable-init-exact", SOURCE, "init", "--source", public_zip, "--sha256", PUBLIC_V010_SHA,
          "--commit", PUBLIC_V010_COMMIT, "--out", root, "--name", "Independent synthetic stable collection",
          script=candidate_tool)
    assert not q.git("stable-no-remote", root, "remote")
    q.instance = root

    target = install(q, "P001")
    manifest = model.load_publication(root, target.relative_to(root).as_posix())
    assert manifest["schema"] == 2 and manifest["template_version"] == "0.1.0"
    q.cli("stable-validate", root, "validate", "P001", plain=True)
    stable_build = q.build("stable-public-v010", root, "P001")
    selected = q.make_selected("P001", stable_build)
    proof = q.seal("P001", selected)
    assert proof["bundle"] == selected["sha"]

    adapted_doc = root / "docs/COLLECTION.md"
    adapted_doc.write_bytes(adapted_doc.read_bytes() + b"\nLocal synthetic editorial adaptation.\n")
    q.git("stable-stage-instance-adaptation", root, "add", "--", "docs/COLLECTION.md")
    q.git("stable-commit-instance-adaptation", root, "commit", "-m", "Record disposable instance adaptation")
    original_tree = q.git("stable-before-tree", root, "rev-parse", "HEAD^{tree}")
    protected = ["papers", "thesis", "shared", "README.md", "PUBLICATIONS.md", "docs/COLLECTION.md"]
    before = q.git("stable-protected-before", root, "ls-tree", "-r", "HEAD", "--", *protected)
    basis = root / "TEMPLATE_BASELINE.md"
    original_provenance = basis.read_text("utf-8")

    dispositions = template_delta(public_zip, q.out / "source.zip", root)
    accepted = f"{contract2.VERSION} ({anchor['source_commit']})"
    for field in ("Last reviewed", "Reconciled through"):
        old_pin = f"{field}: 0.1.0 ({PUBLIC_V010_COMMIT})"
        assert old_pin in original_provenance
    lines = []
    for line in original_provenance.splitlines():
        if line.startswith(("- Last reviewed:", "- Reconciled through:")):
            line = line.partition(":")[0] + ": " + accepted
        lines.append(line)
    basis.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    assert basis.read_text("utf-8").splitlines()[2:4] == original_provenance.splitlines()[2:4]
    model.put(root, "TEMPLATE_UPGRADES.md", (
        "# Synthetic public v0.1.0 upgrade\n\n"
        f"Reviewed source {accepted}.\n"
        + "".join(f"- {name} · {action}\n" for name, action in dispositions.items())
    ).encode())

    q.cli("upgraded-read-existing-schema2", root, "validate", "P001", plain=True)
    upgraded_build = q.build("upgraded-public-v010", root, "P001", profile="manuscript")
    old_receipt = model.decode(model.raw(stable_build, "BUILD-RECEIPT.json"))
    new_receipt = model.decode(model.raw(upgraded_build, "BUILD-RECEIPT.json"))
    assert old_receipt["subject_sha256"] == new_receipt["subject_sha256"]
    q.cli("upgraded-verify-prior-archive", root, "verify-package",
          "--archive", selected["bundle"], "--sha256", selected["sha"])
    q.git("upgrade-stage-reviewed-paths", root, "add", ".")
    changed = set(q.git("upgrade-actual-paths", root, "diff", "--cached", "--name-only").splitlines())
    expected = {name for name, action in dispositions.items() if action == "COPY_REVIEWED_TEMPLATE_PATH"}
    assert changed == expected | {"TEMPLATE_BASELINE.md", "TEMPLATE_UPGRADES.md"}
    q.git("upgrade-commit", root, "commit", "-m", "Apply the reviewed generic template delta")
    upgraded_head = q.git("upgrade-commit-id", root, "rev-parse", "HEAD")
    after = q.git("stable-protected-after", root, "ls-tree", "-r", "HEAD", "--", *protected)
    assert before == after
    assert q.git("stable-protected-tag", root, "rev-parse", proof["tag"] + "^{commit}") == proof["commit"]
    assert model.digest(selected["bundle"].read_bytes()) == selected["sha"]
    q.git("upgrade-revert", root, "revert", "--no-edit", upgraded_head)
    rollback_tree = q.git("upgrade-rollback-tree", root, "rev-parse", "HEAD^{tree}")
    assert rollback_tree == original_tree and basis.read_text("utf-8") == original_provenance
    q.cli("stable-validate-after-rollback", root, "validate", "P001", plain=True)
    return {
        **anchor, "public_source": PUBLIC_V010_COMMIT, "public_sha256": PUBLIC_V010_SHA,
        "upgrade_commit": upgraded_head, "original_tree": original_tree, "rollback_tree": rollback_tree,
        "protected_rows": len(before.splitlines()), "retained_publication": proof,
        "dispositions": dispositions, "results": q.results, "platform": sys.platform,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=lambda value: Path(value).absolute(), required=True)
    parser.add_argument("--public-zip", type=lambda value: Path(value).absolute(), required=True)
    parser.add_argument("--engine", choices=["pdflatex", "tectonic"], required=True)
    parser.add_argument("--plain-path", required=True)
    args = parser.parse_args()
    qualification = GeneralQualification(args.out, args.engine, args.plain_path)
    report = upgrade(qualification, args.public_zip)
    model.put(qualification.out, "PUBLIC-V010-UPGRADE.json", model.encoded(report))
