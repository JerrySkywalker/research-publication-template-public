"""Exercise a reviewed source-owned delta on a disposable populated rc.1 collection."""

from rptlib import archive, contract2, model


def qualify_upgrade(q, legacy, anchor, base):
    old = legacy / "instance"
    before = model.decode((legacy / "QUALIFICATION.json").read_bytes())
    assert model.OID.fullmatch(base) and before["source_commit"] == base
    count = sum(record["status"] == "REJECTED_AS_EXPECTED" for record in before["results"])
    assert len(before["results"]) == 164 and count == 49
    root = q.out / "upgrade-workspace"
    q.git("T12-independent-populated-clone", q.out, "clone", "--no-hardlinks", str(old), str(root))
    q.git("T12-remove-synthetic-clone-origin", root, "remote", "remove", "origin")
    protected = ["papers", "thesis", "shared", "PUBLICATIONS.md", "README.md"]
    original_tree = q.git("T12-original-instance-tree", root, "rev-parse", "HEAD^{tree}")
    original_files = q.git("T12-original-protected-blobs", root, "ls-tree", "-r", "HEAD", "--", *protected)
    basis = root / "TEMPLATE_BASELINE.md"
    genesis = basis.read_text("utf-8")
    baseline, source_comment = archive.read_zip(legacy / "source.zip", before["source_archive_sha256"], source=True)
    assert source_comment.decode("ascii") == base and baseline["VERSION"].decode().strip() == model.TEMPLATE_VERSION
    dispositions = {}
    paths = [q.instance / name for name in (".gitattributes", ".gitignore", "VERSION", "CHANGELOG.md")]
    for area in ("scripts", "docs", "templates"):
        paths.extend(path for path in sorted((q.instance / area).rglob("*"))
                     if path.is_file() and "__pycache__" not in path.parts)
    for path in paths:
        name = path.relative_to(q.instance).as_posix()
        proposed = path.read_bytes()
        target = root / name
        old_bytes = target.read_bytes() if target.exists() else None
        if old_bytes == proposed:
            dispositions[name] = "KEEP_EXACT"
        elif old_bytes == baseline.get(name):
            dispositions[name] = "COPY_REVIEWED_TEMPLATE_PATH"
            if name in {".gitattributes", ".gitignore"}:
                # These two exact template root files are not portable publication payload paths.
                if target.exists() or target.is_symlink():
                    model.plain(target)
                target.write_bytes(proposed)
            else:
                model.put(root, name, proposed)
        else:
            dispositions[name] = "PRESERVE_INSTANCE_ADAPTATION"
    assert dispositions["docs/COLLECTION.md"] == "PRESERVE_INSTANCE_ADAPTATION"
    model.put(root, "TEMPLATE_UPGRADES.md", (
        "# Synthetic rc.1 to current source review\n\n"
        f"Exact previous template {base}. Exact candidate template {anchor['source_commit']}.\n"
        "Retain old publication manifest schema and evidence semantics. Only reviewed template-owned files are ported.\n\n"
        + "".join(f"- {name} · {action}\n" for name, action in sorted(dispositions.items()))
    ).encode())
    proposed = genesis.replace(f"Last reviewed: {model.TEMPLATE_VERSION} ({base})",
                               f"Last reviewed: {contract2.VERSION} ({anchor['source_commit']})")
    proposed = proposed.replace(f"Reconciled through: {model.TEMPLATE_VERSION} ({base})",
                                f"Reconciled through: {contract2.VERSION} ({anchor['source_commit']})")
    assert proposed != genesis and proposed.splitlines()[2:4] == genesis.splitlines()[2:4]
    basis.write_bytes(proposed.encode())
    upgraded = root / "scripts/rpt.py"
    q.cli("T12-upgraded-read-old-manifests", root, "validate", script=upgraded)
    q.build("T12-upgraded-run-legacy-plain", root, "P002", profile="manuscript", script=upgraded)
    for paper in ("P001", "P002"):
        prior_bundle = legacy / "bundles" / f"{paper}.zip"
        sha = model.digest(prior_bundle.read_bytes())
        old_tool = old / "scripts/rpt.py"
        q.cli(f"T12-{paper}-old-archive-original-tool", root, "verify-package", "--archive", prior_bundle, "--sha256", sha, script=old_tool)
        q.cli(f"T12-{paper}-old-archive-upgraded-tool", root, "verify-package", "--archive", prior_bundle, "--sha256", sha, script=upgraded)
        tag = f"paper/{paper}/v1.0.0"
        old_ref = q.git(f"T12-before-tag-{paper}", old, "rev-parse", tag)
        assert q.git(f"T12-preserved-tag-{paper}", root, "rev-parse", tag) == old_ref
    q.git("T12-stage-approved-delta", root, "add", ".")
    changed = set(q.git("T12-actual-delta", root, "diff", "--cached", "--name-only").splitlines())
    assert changed == {name for name, disposition in dispositions.items() if disposition == "COPY_REVIEWED_TEMPLATE_PATH"} | {
        "TEMPLATE_BASELINE.md", "TEMPLATE_UPGRADES.md"}
    q.git("T12-commit-delta", root, "commit", "-m", "Apply reviewed template-owned synthetic upgrade")
    merged = q.git("T12-candidate-delta-head", root, "rev-parse", "HEAD")
    assert original_files == q.git("T12-preserved-blobs-and-modes", root, "ls-tree", "-r", "HEAD", "--", *protected)
    q.git("T12-rollback-ordinary-revert", root, "revert", "--no-edit", merged)
    assert q.git("T12-rollback-exact-tree", root, "rev-parse", "HEAD^{tree}") == original_tree
    assert basis.read_text("utf-8") == genesis
    model.put(q.out, "MIGRATION.json", model.encoded({"source": base, "target": anchor["source_commit"],
        "upgrade_commit": merged, "preserved_mode_blob_rows": len(original_files.splitlines()),
        "original_tree": original_tree, "rollback_tree": original_tree, "dispositions": dispositions}))
