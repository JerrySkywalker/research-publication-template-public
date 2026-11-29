"""Native end-to-end general-profile qualification for authored neutral content."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import zipfile

from qualify import Qualification, SOURCE
from fixtures2 import ITEMS, install
from rptlib import archive, contract2, model


class GeneralQualification(Qualification):
    def __init__(self, *args):
        super().__init__(*args)
        if os.getenv("RPT_PUBLIC_LEAN_CACHE"):
            self.env["RPT_PUBLIC_LEAN_CACHE"] = os.environ["RPT_PUBLIC_LEAN_CACHE"]

    def snapshot(self, label, root, publication):
        self.cli(label, root, "record", publication)
        return model.load_publication(root, ITEMS[publication][0])

    def make_selected(self, pub, build):
        root = self.instance
        model.put(root, archive.STAGING, model.encoded({"schema": 2, "scope": "authored-synthetic-only"}))
        approved = json.loads(self.cli(f"T08-propose-{pub}", root, "propose", pub, "--build", build))
        proposal = self.approvals / f"{pub}-proposal.json"
        proposal.write_bytes(model.encoded(approved))
        self.cli(f"T08-deny-proposal-{pub}", root, "package", pub, "--build", build,
                 "--approval", proposal, "--approval-sha256", model.digest(proposal.read_bytes()),
                 "--out", self.bundles / f"{pub}-proposal.zip", reject="review state")
        approved.update(review="reviewed-synthetic-fixture", test_fixture_decision="synthetic-fixture-" + pub.lower())
        decision = self.approvals / f"{pub}-fixture-decision.json"
        decision.write_bytes(model.encoded(approved))
        sha_decision = model.digest(decision.read_bytes())
        self.cli(f"T08-deny-unpinned-{pub}", root, "package", pub, "--build", build,
                 "--approval", decision, "--out", self.bundles / f"{pub}-unpinned.zip",
                 reject="independent synthetic fixture decision digest")
        bundle = self.bundles / f"{pub}.zip"
        result = json.loads(self.cli(f"T09-package-{pub}", root, "package", pub, "--build", build,
                  "--approval", decision, "--approval-sha256", sha_decision, "--out", bundle))
        sha = model.digest(bundle.read_bytes())
        assert sha == result["sha256"]
        self.cli(f"T09-verify-{pub}", root, "verify-package", "--archive", bundle, "--sha256", sha)
        with zipfile.ZipFile(bundle) as z:
            names = set(z.namelist())
            other = {x[0] for key, x in ITEMS.items() if key != pub}
            assert not any(x.startswith(tuple(other)) for x in names)
            assert ("shared/neutral-symbols.tex" in names) == (pub == "P004")
            assert not any(n.startswith((".", "private/", "generated/")) for n in names)
            assert not any(b"RPT_DENY_CANARY" in z.read(n) for n in names)
            assert not any("fixture-decision" in n or archive.STAGING in n for n in names)
        (self.instance / archive.STAGING).unlink()
        return {"bundle": bundle, "sha": sha, "build": build, "manifest": approved["manifest_sha256"],
                "decision": decision, "decision_sha": sha_decision}

    def mark(self):
        model.put(self.instance, archive.STAGING, model.encoded({"schema": 2, "scope": "authored-synthetic-only"}))

    def seal(self, pub, evidence):
        self.git(f"T11-stage-{pub}", self.instance, "add", ".")
        self.git(f"T11-commit-{pub}", self.instance, "commit", "-m", f"Seal {pub} authored neutral revision")
        tag = "thesis/doctoral/v1.0.0" if pub == "DOC" else f"paper/{pub}/v1.0.0"
        self.git(f"T11-tag-{pub}", self.instance, "tag", "-a", tag, "-m", "Synthetic fixture")
        commit = self.git(f"T11-tag-commit-{pub}", self.instance, "rev-parse", tag + "^{commit}")
        tree = self.git(f"T11-tag-tree-{pub}", self.instance, "rev-parse", tag + "^{tree}")
        prefix = ITEMS[pub][0]
        manifest = model.load_publication(self.instance, prefix)
        names = [prefix + "/" + row["path"] for row in manifest["artifacts"]]
        names += [row["path"] for row in manifest["shared"]] + [prefix + "/" + model.MANIFEST]
        actual = self.git(f"T11-sealed-file-inventory-{pub}", self.instance, "ls-tree", "-r", commit, "--", *names)
        tracked = {path: headers.split() for headers, path in (line.split(chr(9), 1) for line in actual.splitlines())}
        assert set(tracked) == set(names)
        for name in names:
            payload = model.raw(self.instance, name)
            git_blob = hashlib.sha1(f"blob {len(payload)}".encode() + bytes([0]) + payload).hexdigest()
            assert tracked[name] == ["100644", "blob", git_blob], name
        return {"id": pub, "version": "1.0.0", "tag": tag, "commit": commit,
                "tree": tree, "bundle": evidence["sha"], "rights": "synthetic-reviewed-reference-only"}

    def explicit_plain(self, root):
        assert shutil.which("lean", path=self.plain_path) is None
        assert shutil.which("lake", path=self.plain_path) is None
        build = self.builds / "T02-mathematical-no-lean"
        output = self.cli("T02-mathematical-no-lean", root, "build", "P001", "--out", build,
                          "--engine", self.engine, plain=True)
        receipt = json.loads(output)
        assert receipt["profiles"]["formal"]["status"] == receipt["profiles"]["computation"]["status"] == "N/A"
        engine_record = receipt["profiles"]["manuscript"]
        assert set(engine_record["citations"]) == {"knuth1984", "lamport1994"}
        assert {x["format"] for x in engine_record["figures"].values()} == {"PDF", "PNG", "JPEG"}
        return build

    def selected_consumer(self, pub, evidence):
        root = self.out / f"consumer-{pub}"
        self.cli(f"T10-extract-{pub}", self.out, "extract", "--archive", evidence["bundle"],
                 "--sha256", evidence["sha"], "--out", root, "--git")
        assert not (root / ".git/objects/info/alternates").exists()
        assert not (root / ".git/packed-refs").exists()
        assert not list((root / ".git/refs/heads").iterdir())
        assert not self.git(f"T10-no-remotes-{pub}", root, "remote")
        portable_tool = self.out / "portable-consumer-tools/scripts/rpt.py"
        self.cli(f"T10-validate-{pub}", root, "validate", script=portable_tool)
        result = self.build(f"T10-rebuild-{pub}", root, pub, script=portable_tool)
        initial = model.decode((evidence["build"] / "BUILD-RECEIPT.json").read_bytes())
        fresh = model.decode((result / "BUILD-RECEIPT.json").read_bytes())
        assert initial["manifest_sha256"] == fresh["manifest_sha256"] and initial["subject_sha256"] == fresh["subject_sha256"]
        assert {k: v["status"] for k, v in initial["profiles"].items()} == {k: v["status"] for k, v in fresh["profiles"].items()}
        if "results" in initial["profiles"]["computation"]:
            assert initial["profiles"]["computation"]["results"] == fresh["profiles"]["computation"]["results"]
        self.git(f"T10-stage-fresh-{pub}", root, "add", ".")
        self.git(f"T10-clean-root-{pub}", root, "commit", "-m", "Independent synthetic disclosure fixture")
        assert self.git(f"T10-one-root-{pub}", root, "rev-list", "--count", "HEAD") == "1"

    def copy_case(self, name, item):
        root = self.cases / name
        prefix = ITEMS[item][0]
        dest = root / prefix
        dest.parent.mkdir(parents=True)
        shutil.copytree(self.instance / prefix, dest)
        if (self.instance / "shared").is_dir():
            shutil.copytree(self.instance / "shared", root / "shared")
        m = model.load_publication(root, prefix)
        model.put(root, "PUBLICATIONS.md", model.index_bytes([(prefix, m)]))
        for path in ("LICENSE", "docs/ATTRIBUTION.md"):
            model.put(root, path, model.raw(self.instance, path))
        model.put(root, archive.STAGING, model.encoded({"schema": 2, "scope": "authored-synthetic-only"}))
        return root, dest, m

    def write_manifest(self, target, m):
        model.put(target, model.MANIFEST, model.encoded(m))

    def full(self, legacy_root=None, legacy_commit=None):
        anchor = self.exact_source()
        self.cli("T01-empty-general-collection", self.instance, "validate")
        evidence, release = {}, {}
        for pub in ITEMS:
            install(self, pub, prior=release.values())
            target = self.instance / ITEMS[pub][0]
            canary = target / "private-test.txt"
            canary.write_bytes(b"RPT_DENY_CANARY\n")
            label = {"P002": "T03-mathlib", "P003": "T06-numeric-means", "P004": "T11-combined", "DOC": "T11-thesis"}
            build = self.explicit_plain(self.instance) if pub == "P001" else self.build(label[pub], self.instance, pub)
            evidence[pub] = self.make_selected(pub, build)
            canary.unlink()
            release[pub] = self.seal(pub, evidence[pub])
        self.cli("T11-complete-collection", self.instance, "validate")
        from regressions2 import exercise
        exercise(self, evidence)
        shutil.copytree(self.instance / "scripts", self.out / "portable-consumer-tools/scripts",
                        ignore=shutil.ignore_patterns("__pycache__"))
        for pub in ITEMS:
            self.selected_consumer(pub, evidence[pub])
        self.revise_general(evidence, release)
        if legacy_root:
            from migrate2 import qualify_upgrade
            qualify_upgrade(self, legacy_root, anchor, legacy_commit)
        evidence_view = {pub: {k: item[k] for k in ("sha", "manifest", "decision_sha")} for pub, item in evidence.items()}
        model.put(self.out, "GENERAL-QUALIFICATION.json", model.encoded(dict(
            anchor, platform=sys.platform, engine=self.engine, results=self.results,
            publications=release, evidence=evidence_view, migration_exercised=bool(legacy_root))))
        print(f"{len(self.results)} general command assertions on {sys.platform}", flush=True)

    def revise_general(self, evidence, release):
        pub = "P001"
        prefix = ITEMS[pub][0]
        target = self.instance / prefix
        m = model.load_publication(self.instance, prefix)
        m["version"] = "1.0.1"
        self.write_manifest(target, m)
        self.snapshot("T11-revise-manifest", self.instance, pub)
        self.git("T11-revision-stage", self.instance, "add", ".")
        self.git("T11-revision-commit", self.instance, "commit", "-m", "Revise P001 artifact metadata")
        self.git("T11-revision-tag", self.instance, "tag", "-a", "paper/P001/v1.0.1", "-m", "Synthetic new revision")
        for pub, original in release.items():
            assert self.git(f"T11-equal-prior-commit-{pub}", self.instance, "rev-parse", original["tag"] + "^{commit}") == original["commit"]
            assert self.git(f"T11-equal-prior-tree-{pub}", self.instance, "rev-parse", original["tag"] + "^{tree}") == original["tree"]
            assert model.digest(evidence[pub]["bundle"].read_bytes()) == original["bundle"]
        self.cli("T11-preserved-thesis-references", self.instance, "validate", "DOC")

    def quick(self, publications):
        self.instance.mkdir()
        model.put(self.instance, "PUBLICATIONS.md", model.index_bytes([]))
        shutil.copytree(SOURCE / "templates", self.instance / "templates")
        self.instance.joinpath("scripts").mkdir()
        shutil.copytree(SOURCE / "scripts", self.instance / "scripts", dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns("__pycache__"))
        for pub in publications:
            install(self, pub)
            if pub == "P001":
                self.explicit_plain(self.instance)
            else:
                self.build(f"smoke-{pub}", self.instance, pub)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", required=True, type=lambda s: Path(s).absolute())
    p.add_argument("--engine", required=True, choices=["pdflatex", "tectonic"])
    p.add_argument("--plain-path", required=True)
    p.add_argument("--legacy-root", type=lambda s: Path(s).absolute())
    p.add_argument("--legacy-commit", help="independently reviewed exact rc.1 fixture source commit")
    p.add_argument("--smoke", nargs="+", choices=ITEMS)
    args = p.parse_args()
    if bool(args.legacy_commit) != bool(args.legacy_root) or (args.legacy_commit and not model.OID.fullmatch(args.legacy_commit)):
        p.error("a legacy fixture requires both --legacy-root and a full --legacy-commit")
    harness = GeneralQualification(args.out, args.engine, args.plain_path)
    if args.smoke:
        harness.quick(args.smoke)
    else:
        harness.full(args.legacy_root, args.legacy_commit)


if __name__ == "__main__":
    main()
