"""Create, validate and build independent RPT publication collections."""

import argparse
from pathlib import Path
import shutil
import subprocess
import sys
import zipfile

from rptlib import archive, contract2, general, model, profiles


def path(value):
    return Path(value).absolute()


def scaffold(root, pub_id, kind, slug, title, schema):
    prefix = model.publication_path(pub_id, kind, slug)
    model.require(all(m["id"] != pub_id for _, m in model.registry(root)), "publication ID already exists")
    target = root / prefix
    model.require(not target.exists() and not target.is_symlink(), f"publication path exists: {prefix}")
    if schema == 1:
        m = model.base_manifest(pub_id, kind, slug, title)
        model.manifest_shape(m, prefix)
    else:
        m = contract2.scaffold(pub_id, kind, slug, title)
        contract2.shape(m, prefix)
    source = Path(__file__).resolve().parents[1] / "templates"
    shutil.copytree(source / "common", target)
    model.put(target, "manuscript/main.tex", model.raw(source, f"{kind}/main.tex"))
    model.put(target, "README.md",
              (f"# {title}\n\nSynthetic scaffold. See the [metadata](PUBLICATION.md), "
               "[claims](CLAIMS.md) and [build instructions](REPRODUCE.md).\n").encode())
    model.put(target, model.MANIFEST, model.encoded(m))
    return model.registry(root, selected=pub_id, record=True)[0]


def command_line():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=path, default=Path.cwd(), help="collection root (default: current directory)")
    commands = parser.add_subparsers(dest="action", required=True)
    init = commands.add_parser("init", help="make a blank collection from exact reviewed Git source ZIP")
    init.add_argument("--source", type=path, required=True)
    init.add_argument("--sha256", required=True)
    init.add_argument("--commit", required=True)
    init.add_argument("--out", type=path, required=True)
    init.add_argument("--name", required=True)
    new = commands.add_parser("new", help="create one paper or thesis in a blank or populated collection")
    new.add_argument("id")
    new.add_argument("slug")
    new.add_argument("--kind", choices=("paper", "thesis"), default="paper")
    new.add_argument("--title", required=True)
    new.add_argument("--schema", type=int, choices=(1, 2), default=2,
                     help="manifest schema (1 reproduces the historical rc.1 scaffold)")
    record = commands.add_parser("record", help="refresh explicit artifact digests and derived views; never grants approval")
    record.add_argument("id")
    validate = commands.add_parser("validate", help="validate collection index or one publication and claim mapping")
    validate.add_argument("id", nargs="?")
    build = commands.add_parser("build", help="build one explicitly selected trusted publication")
    build.add_argument("id")
    build.add_argument("--out", type=path, required=True)
    build.add_argument("--profile", choices=("all", "manuscript", "formal", "computation"), default="all")
    build.add_argument("--engine", choices=("pdflatex", "tectonic"),
                       default="pdflatex" if sys.platform == "win32" else "tectonic")
    propose = commands.add_parser("propose", help="print an unapproved synthetic selection for external review")
    propose.add_argument("id")
    propose.add_argument("--build", type=path, required=True)
    package = commands.add_parser("package", help="package explicit reviewed synthetic bytes and observed artifacts")
    package.add_argument("id")
    package.add_argument("--build", type=path, required=True)
    package.add_argument("--approval", type=path, required=True)
    package.add_argument("--approval-sha256", help="independently supplied exact decision digest for schema 2")
    package.add_argument("--out", type=path, required=True)
    verify = commands.add_parser("verify-package", help="verify selected ZIP against an independently supplied digest")
    extract = commands.add_parser("extract", help="extract exact selected ZIP to a fresh local destination")
    for cmd in (verify, extract):
        cmd.add_argument("--archive", type=path, required=True)
        cmd.add_argument("--sha256", required=True)
    extract.add_argument("--out", type=path, required=True)
    extract.add_argument("--git", action="store_true", help="initialize empty independent Git history")
    return parser.parse_args()


def dispatch(args):
    root, action = args.root, args.action
    if action == "init":
        archive.init_source(args.source, args.sha256, args.commit, args.out, args.name)
        return {"collection": str(args.out), "generated_from": args.commit}
    if action == "new":
        prefix, m = scaffold(root, args.id, args.kind, args.slug, args.title, args.schema)
        return {"id": m["id"], "path": prefix}
    if action == "record":
        prefix, m = model.registry(root, selected=args.id, record=True)[0]
        return {"id": m["id"], "path": prefix, "manifest_sha256": model.digest(model.raw(root, f"{prefix}/{model.MANIFEST}"))}
    if action == "validate":
        found = model.registry(root, selected=args.id)
        for prefix, m in found:
            if m["schema"] == 2:
                general.validate(root, prefix, m)
                continue
            profiles.tex_contract(root, prefix, m)
            if "formal" in m["profiles"]:
                profiles.lean_contract(root / prefix / "formal")
            if "computation" in m["profiles"]:
                profiles.computation_contract(root / prefix)
        return {"status": "PASS", "publications": [m["id"] for _, m in found]}
    if action == "verify-package":
        files, m = archive.validate_package(args.archive, args.sha256)
        return {"id": m["id"], "version": m["version"], "count": len(files), "sha256": args.sha256}
    if action == "extract":
        m = archive.extract(args.archive, args.sha256, args.out, initialize=args.git)
        return {"id": m["id"], "version": m["version"], "path": str(args.out)}
    prefix, m = model.registry(root, selected=args.id)[0]
    if action == "build":
        builder = general.build if m["schema"] == 2 else profiles.build
        return builder(root, prefix, m, model.fresh(root, args.out), args.profile, args.engine)
    if action == "propose":
        return archive.proposal(root, prefix, m, args.build)
    return archive.package(root, prefix, m, args.build, args.approval, args.out,
                           approval_sha=args.approval_sha256)


def main():
    try:
        result = dispatch(command_line())
    except (OSError, ValueError, TypeError, KeyError, AttributeError, subprocess.SubprocessError,
            zipfile.BadZipFile) as exc:
        print(f"RPT rejected input: {exc}", file=sys.stderr)
        return 1
    print(model.encoded(result).decode("utf-8"), end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
