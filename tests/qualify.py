"""Run the qualification matrix from the exact generic source Git snapshot."""

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import zipfile

SOURCE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SOURCE / "scripts"))
from rptlib import archive, model, profiles
from negative_cases import negatives

PATHS = {"P001": "papers/P001-natural-arithmetic", "P002": "papers/P002-number-table",
         "DOC": "thesis/doctoral-thesis"}


class Qualification:
    def __init__(self, out, engine, plain_path):
        self.out, self.engine, self.plain_path = out, engine, plain_path
        self.instance = out / "instance"
        self.builds = out / "builds"
        self.bundles = out / "bundles"
        self.approvals = out / "approvals"
        self.cases = out / "cases"
        self.logs = out / "logs"
        self.results = []
        out.mkdir()
        for directory in (self.builds, self.bundles, self.approvals, self.cases, self.logs):
            directory.mkdir()
        self.env = profiles.env()
        if os.getenv("RPT_LEAN_BIN"):
            self.env["RPT_LEAN_BIN"] = os.environ["RPT_LEAN_BIN"]

    def run(self, case, args, cwd=None, *, reject=None, plain=False):
        environment = dict(self.env)
        if plain:
            environment["PATH"] = self.plain_path
            environment.pop("RPT_LEAN_BIN", None)
        result = subprocess.run([str(a) for a in args], cwd=cwd or SOURCE, env=environment,
                                timeout=680, capture_output=True, check=False)
        output = (result.stdout + result.stderr).decode("utf-8", errors="replace")
        (self.logs / f"{case}.txt").write_bytes(result.stdout + result.stderr)
        if reject:
            assert result.returncode != 0 and re.search(reject, output, re.I), (case, reject, output[-5000:])
        else:
            assert result.returncode == 0, (case, result.returncode, output[-5000:])
        status = "REJECTED_AS_EXPECTED" if reject else "PASS"
        self.results.append({"case": case, "status": status, "exit": result.returncode})
        print(f"{case} {status}", flush=True)
        return result.stdout.decode("utf-8").strip()

    def git(self, case, cwd, *args):
        return self.run(case, ["git", "-c", "user.name=Synthetic Fixture", "-c",
                               "user.email=fixture@example.invalid", "-c", "commit.gpgsign=false",
                               "-c", "tag.gpgsign=false", "-c", "core.autocrlf=false", *args], cwd)

    def cli(self, case, root, *args, reject=None, plain=False, script=None):
        return self.run(case, [sys.executable, "-B", script or (self.instance / "scripts/rpt.py"),
                               "--root", root, *args], self.out, reject=reject, plain=plain)

    def exact_source(self):
        commit = self.git("T01-source-commit", SOURCE, "rev-parse", "HEAD")
        tree = self.git("T01-source-tree", SOURCE, "rev-parse", "HEAD^{tree}")
        assert not self.git("T01-source-clean", SOURCE, "status", "--porcelain", "--untracked-files=normal")
        snapshot = self.out / "source.zip"
        self.git("T01-source-archive", SOURCE, "archive", "--format=zip", "-o", snapshot, commit)
        sha = model.digest(snapshot.read_bytes())
        for label, root in (("collection", self.instance), ("plain", self.out / "plain")):
            self.cli(f"T01-init-{label}", SOURCE, "init", "--source", snapshot, "--sha256", sha,
                     "--commit", commit, "--out", root, "--name", f"Synthetic {label}",
                     script=SOURCE / "scripts/rpt.py")
        assert not (self.instance / "examples").exists()
        assert sha in (self.instance / "TEMPLATE_BASELINE.md").read_text("utf-8")
        self.cli("T01-empty-index", self.instance, "validate")
        self.git("T01-stage-initial", self.instance, "add", ".")
        self.git("T01-initial-commit", self.instance, "commit", "-m", "Instantiate independent synthetic collection")
        assert self.git("T01-one-root", self.instance, "rev-list", "--count", "HEAD") == "1"
        assert not self.git("T01-no-remote", self.instance, "remote")
        return {"source_commit": commit, "source_tree": tree, "source_archive_sha256": sha}

    def plain(self):
        root = self.out / "plain"
        assert shutil.which("lean", path=self.plain_path) is None
        assert shutil.which("lake", path=self.plain_path) is None
        self.cli("T02-new-plain", root, "new", "P003", "plain", "--title", "Synthetic plain scaffold", plain=True)
        self.cli("T02-validate-plain", root, "validate", plain=True)
        m = model.load_publication(root, "papers/P003-plain")
        m["review"] = "synthetic-engineering"
        model.put(root, f"papers/P003-plain/{model.MANIFEST}", model.encoded(m))
        self.cli("T02-record-plain", root, "record", "P003", plain=True)
        result = json.loads(self.cli("T02-plain-no-Lean", root, "build", "P003", "--out",
                                    self.builds / "plain", "--engine", self.engine, plain=True))
        assert result["profiles"]["formal"]["status"] == result["profiles"]["computation"]["status"] == "N/A"
        self.mark_stage(root)
        bundle, sha, _ = self.make_bundle("P003", self.builds / "plain", root=root)
        consumer = self.out / "consumer-plain"
        self.cli("T02-plain-package-extract", root, "extract", "--archive", bundle, "--sha256", sha,
                 "--out", consumer, plain=True)
        self.cli("T02-rebuild-plain-package", consumer, "build", "P003", "--out",
                 self.builds / "plain-consumer", "--profile", "manuscript", "--engine", self.engine, plain=True)
        tex = root / "papers/P003-plain/manuscript/sections/body.tex"
        tex.write_bytes(tex.read_bytes() + b"\nMissing \\ref{sec:missing}.\n")
        self.cli("T02-record-broken-ref", root, "record", "P003", plain=True)
        self.cli("T02-reject-missing-ref", root, "validate", "P003", reject="unresolved manuscript reference", plain=True)

    @staticmethod
    def entry(path, role):
        return dict(path=path, role=role, size=0, sha256="")

    def record(self, case, root, pub, m):
        model.put(root / PATHS[pub], model.MANIFEST, model.encoded(m))
        self.cli(f"record-{case}", root, "record", pub)

    def install_computation(self, target, pub, m):
        m["profiles"].append("computation")
        m["tools"]["computation"] = "python-stdlib-v1"
        (target / "results").mkdir()
        self.run(f"T05-author-results-{pub}", [sys.executable, "-I", "computation/run.py",
                 "computation/input.csv", "computation/config.json", "results"], target)
        for path, role in (("computation/DEPENDENCIES.json", "compute-lock"), ("computation/run.py", "compute-source"),
                           ("computation/config.json", "compute-input"), ("computation/input.csv", "compute-input"),
                           ("results/summary.json", "compute-result"), ("results/table.tex", "compute-result")):
            m["artifacts"].append(self.entry(path, role))
        m["claims"].append({"revision": f"{pub}-NUM-001/r1", "label": "tab:result", "kind": "numerical",
                            "target": "toy-integer-v1", "evidence": ["computation/run.py", "computation/input.csv",
                            "computation/config.json", "results/summary.json", "results/table.tex"]})

    def add(self, pub, title):
        prefix = PATHS[pub]
        slug = prefix.split("/", 1)[1].removeprefix(pub + "-")
        self.cli(f"T01-new-{pub}", self.instance, "new", pub, slug, "--title", title, "--kind",
                 "thesis" if pub == "DOC" else "paper")
        target, source = self.instance / prefix, SOURCE / "examples" / pub
        for name in ("manuscript", "formal", "computation"):
            if (source / name).exists():
                shutil.copytree(source / name, target / name, dirs_exist_ok=True)
        m = model.decode((target / model.MANIFEST).read_bytes())
        m.update(review="synthetic-engineering", rights="Authored synthetic fixture; see template MIT notice",
                 limitations="Authored engineering fixture. Human semantic and publication review are separate.")
        if pub == "P001":
            m["profiles"] = ["formal"]
            m["tools"]["formal"] = "leanprover/lean4:v4.36.0"
            for file in sorted((target / "formal").rglob("*")):
                if file.is_file():
                    name = file.relative_to(target).as_posix()
                    role = "formal-lock" if name.startswith("formal/review/") or file.suffix != ".lean" else "formal-source"
                    m["artifacts"].append(self.entry(name, role))
            model.put(self.instance, "shared/notation.tex", (source / "shared/notation.tex").read_bytes())
            m["shared"] = [self.entry("shared/notation.tex", "shared-tex")]
            m["claims"].append({"revision": "P001-THM-001/r1", "label": "thm:twice", "kind": "theorem",
                                "target": "RPTProof.twice_succ", "evidence": [
                                    "formal/RPTProof/Arithmetic.lean", "formal/review/StatementLock.lean"]})
        elif pub == "P002":
            self.install_computation(target, pub, m)
        self.record(pub, self.instance, pub, m)
        return m

    def build(self, case, root, pub, *, profile="all", reject=None, script=None):
        target = self.builds / case
        self.cli(case, root, "build", pub, "--out", target, "--engine", self.engine,
                 "--profile", profile, reject=reject, script=script)
        return target

    @staticmethod
    def mark_stage(root):
        model.put(root, archive.STAGING, model.encoded({"schema": 1, "scope": "authored-synthetic-only"}))

    def make_bundle(self, pub, build, root=None):
        root = root or self.instance
        draft = json.loads(self.cli(f"T07-proposal-{pub}", root, "propose", pub, "--build", build))
        assert draft["review"] == "proposal"
        candidate = self.approvals / f"{pub}-proposal.json"
        candidate.write_bytes(model.encoded(draft))
        self.cli(f"T08-no-synthetic-review-{pub}", root, "package", pub, "--build", build,
                 "--approval", candidate, "--out", self.bundles / f"{pub}-rejected.zip", reject="review state")
        # Explicit fixture-only decision for these authored test bytes.
        draft["review"] = "reviewed-synthetic-fixture"
        approval = self.approvals / f"{pub}.json"
        approval.write_bytes(model.encoded(draft))
        bundle = self.bundles / f"{pub}.zip"
        result = json.loads(self.cli(f"T09-package-{pub}", root, "package", pub,
                                    "--build", build, "--approval", approval, "--out", bundle))
        sha = model.digest(bundle.read_bytes())
        assert result["sha256"] == sha
        self.cli(f"T09-verify-{pub}", root, "verify-package", "--archive", bundle, "--sha256", sha)
        with zipfile.ZipFile(bundle) as z:
            names = set(z.namelist())
            assert "LICENSE" in names
            assert ("docs/ATTRIBUTION.md" in names) == (pub == "P001")
            other = set(PATHS.values()) - {PATHS.get(pub, "papers/P003-plain")}
            assert not any(n.startswith(tuple(other)) for n in names)
            assert ("shared/notation.tex" in names) == (pub == "P001")
            assert not any(n.startswith(("generated/", "private/", ".")) for n in names)
            assert not any(b"RPT_DENY_CANARY" in z.read(n) for n in names)
        return bundle, sha, approval

    def freeze(self, pub, output):
        self.git(f"T11-stage-{pub}", self.instance, "add", ".")
        self.git(f"T11-commit-{pub}", self.instance, "commit", "-m", f"Freeze authored {pub} v1.0.0")
        tag = "thesis/doctoral/v1.0.0" if pub == "DOC" else f"paper/{pub}/v1.0.0"
        self.git(f"T11-tag-{pub}", self.instance, "tag", "-a", tag, "-m", "Synthetic fixture only")
        commit = self.git(f"T11-commit-id-{pub}", self.instance, "rev-parse", tag + "^{commit}")
        tree = self.git(f"T11-tree-id-{pub}", self.instance, "rev-parse", tag + "^{tree}")
        return dict(id=pub, version="1.0.0", tag=tag, commit=commit, tree=tree, bundle=output[1],
                    rights="synthetic-reviewed-reference-only")

    def mutate(self, name, pub):
        root = self.cases / name
        target = root / PATHS[pub]
        target.parent.mkdir(parents=True)
        shutil.copytree(self.instance / PATHS[pub], target)
        if pub == "P001":
            shutil.copytree(self.instance / "shared", root / "shared")
        m = model.load_publication(root, PATHS[pub])
        model.put(root, "PUBLICATIONS.md", model.index_bytes([(PATHS[pub], m)]))
        self.mark_stage(root)
        return root, target, m

    def consumer(self, outputs):
        isolated = self.out / "consumer-tools"
        shutil.copytree(self.instance / "scripts", isolated / "scripts", ignore=shutil.ignore_patterns("__pycache__"))
        script = isolated / "scripts/rpt.py"
        for pub, (bundle, sha, _) in outputs.items():
            root = self.out / f"consumer-{pub}"
            self.cli(f"T10-extract-{pub}", self.out, "extract", "--archive", bundle, "--sha256", sha,
                     "--out", root, "--git", script=script)
            assert not any((root / ".git" / f).exists() for f in ("objects/info/alternates", "packed-refs", "logs/HEAD"))
            assert not any((root / ".git/objects").rglob("*.pack"))
            assert not list((root / ".git/refs/heads").iterdir())
            assert not self.git(f"T07-no-remotes-{pub}", root, "remote", "-v")
            self.cli(f"T10-validate-{pub}", root, "validate", script=script)
            self.build(f"T10-rebuild-{pub}", root, pub, script=script)
            self.git(f"T07-stage-fresh-{pub}", root, "add", ".")
            self.git(f"T07-root-commit-{pub}", root, "commit", "-m", "Approved local synthetic snapshot")
            assert self.git(f"T07-local-history-{pub}", root, "rev-list", "--count", "--all") == "1"

    def run_all(self):
        provenance = self.exact_source()
        self.plain()
        self.add("P001", "Synthetic natural arithmetic")
        self.mark_stage(self.instance)
        canaries = [self.instance / p for p in (".git/rpt-private-canary", "generated/denied.log",
                    "private/unreviewed.txt", PATHS["P001"] + "/private/unselected-note.txt")]
        for file in canaries:
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(b"RPT_DENY_CANARY\n")
        a_build = self.build("T03-locked-Lean", self.instance, "P001")
        a_bundle = self.make_bundle("P001", a_build)
        for file in canaries:
            file.unlink()
        (self.instance / archive.STAGING).unlink()
        a = self.freeze("P001", a_bundle)
        old_a = self.git("T11-original-A-leaves", self.instance, "ls-tree", "-r", a["commit"], "--", PATHS["P001"], "shared")
        self.add("P002", "Synthetic number table")
        self.mark_stage(self.instance)
        b_bundle = self.make_bundle("P002", self.build("T05-deterministic-compute", self.instance, "P002"))
        (self.instance / archive.STAGING).unlink()
        b = self.freeze("P002", b_bundle)
        m = self.add("DOC", "Synthetic thesis")
        m["prior"] = [a, b]
        self.record("prior-publications", self.instance, "DOC", m)
        self.cli("T11-entire-collection-valid", self.instance, "validate")
        self.mark_stage(self.instance)
        doc_bundle = self.make_bundle("DOC", self.build("T11-build-thesis", self.instance, "DOC"))
        negatives(self, a_bundle, a_build)
        (self.instance / archive.STAGING).unlink()
        doctoral = self.freeze("DOC", doc_bundle)
        assert old_a == self.git("T11-protected-earlier-A", self.instance, "ls-tree", "-r", "HEAD", "--", PATHS["P001"], "shared")
        self.consumer({"P001": a_bundle, "P002": b_bundle, "DOC": doc_bundle})
        self.upgrade(provenance["source_commit"])
        self.revise_a()
        for prior, output in ((a, a_bundle), (b, b_bundle)):
            pub = prior["id"]
            assert prior["commit"] == self.git(f"T11-old-commit-{pub}", self.instance, "rev-parse", prior["tag"] + "^{commit}")
            assert prior["tree"] == self.git(f"T11-old-tree-{pub}", self.instance, "rev-parse", prior["tag"] + "^{tree}")
            assert prior["bundle"] == model.digest(output[0].read_bytes())
        record = dict(provenance, platform=sys.platform, engine=self.engine, results=self.results,
                      prior_publications=[a, b], thesis=doctoral)
        model.put(self.out, "QUALIFICATION.json", model.encoded(record))
        print(f"{len(self.results)} command assertions succeeded on {sys.platform}", flush=True)

    def revise_a(self):
        pub = self.instance / PATHS["P001"]
        m = model.load_publication(self.instance, PATHS["P001"])
        m["version"] = "1.0.1"
        m["claims"][-1]["revision"] = "P001-THM-001/r2"
        tex = pub / "manuscript/sections/body.tex"
        tex.write_bytes(tex.read_bytes() + b"\nThis fixture revision adds only explanatory prose.\n")
        self.record("P001-revision", self.instance, "P001", m)
        self.cli("T11-collection-with-revision", self.instance, "validate")
        self.git("T11-revision-stage", self.instance, "add", ".")
        self.git("T11-revision-commit", self.instance, "commit", "-m", "Revise authored P001 prose")
        self.git("T11-revision-tag", self.instance, "tag", "-a", "paper/P001/v1.0.1",
                 "-m", "Synthetic revised artifact identity")

    def upgrade(self, source_commit):
        scopes = ("papers", "thesis", "shared")
        before = self.git("T01-pre-upgrade-leaves", self.instance, "ls-tree", "-r", "HEAD", "--", *scopes)
        baseline = (self.instance / "TEMPLATE_BASELINE.md").read_bytes()
        guide = self.instance / "docs/COLLECTION.md"
        original = guide.read_bytes()
        guide.write_bytes(original + b"\nSynthetic navigation-only delta carried after deliberate review.\n")
        model.put(self.instance, "TEMPLATE_UPGRADES.md",
                  (f"# Reviewed synthetic delta\n\nBase {source_commit}. Navigation-only documentation carried. "
                   f"Before {model.digest(original)}. After {model.digest(guide.read_bytes())}. "
                   "Populated publications remain protected. No new upstream version is claimed.\n").encode())
        self.git("T01-upgrade-stage", self.instance, "add", "docs/COLLECTION.md", "TEMPLATE_UPGRADES.md")
        self.git("T01-upgrade-commit", self.instance, "commit", "-m", "Apply reviewed generic documentation delta")
        assert before == self.git("T01-post-upgrade-leaves", self.instance, "ls-tree", "-r", "HEAD", "--", *scopes)
        assert baseline == (self.instance / "TEMPLATE_BASELINE.md").read_bytes()
        self.cli("T01-upgrade-validate", self.instance, "validate")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=lambda p: Path(p).absolute())
    parser.add_argument("--engine", required=True, choices=["pdflatex", "tectonic"])
    parser.add_argument("--plain-path", required=True, help="native TeX and base utilities PATH without Lean")
    args = parser.parse_args()
    Qualification(args.out, args.engine, args.plain_path).run_all()


if __name__ == "__main__":
    main()
