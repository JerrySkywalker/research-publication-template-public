"""Explicitly selected synthetic disclosure and independent source archives."""

import io
from pathlib import Path
import re
import stat
import subprocess
import tempfile
import zipfile

from .model import (MANIFEST, MAX_FILE, OID, SHA, TEMPLATE_VERSION, decode, digest, encoded,
                    fresh, index_bytes, keys, load_publication, plain, portable, put, raw,
                    registry, require)
from .profiles import env, program
from . import contract2, general, tex2

PACKAGE = "PACKAGE.json"
SUMS = "SHA256SUMS"
PDF = "artifact/manuscript.pdf"
RECEIPT = "artifact/BUILD-RECEIPT.json"
STAGING = "SYNTHETIC-STAGING.json"
MAX_ARCHIVE = 64 * 1024 * 1024
RESTRICTED = re.compile(
    rb"(?:RPT_DENY_CANARY|BEGIN [A-Z ]*PRIVATE KEY|gh[pousr]_[A-Za-z0-9]{20,}"
    rb"|git@|file://|ssh://|[A-Za-z]:\\(?:Users|Dev)\\|/home/[A-Za-z0-9_-]+/|\.git/objects"
    rb"|(?:token|api[_-]?key|password)\s*[:=]\s*[\"']?[A-Za-z0-9_-]{12,})", re.I
)
RESTRICTED_NAMES = {"secret", "secrets", "credentials", "private", "drafts", "challenges",
                    "cache", "__pycache__", "objects", "alternates", "generated", "internal", "untracked"}


def safe(name, data):
    parts = portable(name).parts
    require(not any(p.casefold().split(".", 1)[0] in RESTRICTED_NAMES for p in parts),
            f"restricted synthetic path: {name}")
    require(not RESTRICTED.search(data), f"restricted synthetic content marker: {name}")


def entries_for(prefix, m):
    files = {f"{prefix}/{v['path']}": v["role"] for v in m["artifacts"]}
    files.update({v["path"]: v["role"] for v in m["shared"]})
    files.update({f"{prefix}/{MANIFEST}": "publication-manifest", "LICENSE": "source-license",
                  "PUBLICATIONS.md": "selected-index", PDF: "pdf", RECEIPT: "observed-build"})
    if "formal" in m["profiles"]:
        files["docs/ATTRIBUTION.md"] = "source-attribution"
    return files


def build_readback(prefix, m, payload):
    receipt = decode(payload[RECEIPT])
    if m["schema"] == 2:
        keys(receipt, {"id", "version", "schema", "manifest_sha256", "subject_sha256", "platform",
                       "profiles", "recorded_external"}, "schema 2 observed build")
        require(receipt["schema"] == 2 and receipt["id"] == m["id"] and receipt["version"] == m["version"] and
                receipt["manifest_sha256"] == digest(payload[f"{prefix}/{MANIFEST}"]) and
                receipt["subject_sha256"] == contract2.subject(m),
                "build receipt belongs to a different source manifest or subject")
        require(receipt["recorded_external"] == [{**i, "observed_status": "RECORDED"} for i in m["external"]],
                "recorded external evidence differs from manifest")
        keys(receipt["profiles"], {"manuscript", "formal", "computation"}, "completed build profiles")
        for name, observation in receipt["profiles"].items():
            expected = "PASS" if name == "manuscript" or name in m["profiles"] else general.not_run(m, name)["status"]
            require(isinstance(observation, dict) and observation.get("status") == expected,
                    f"build receipt lacks required observed status: {name}")
        pdf = payload[PDF]
        require(pdf.startswith(b"%PDF-") and pdf.rstrip().endswith(b"%%EOF") and
                receipt["profiles"]["manuscript"].get("pdf_sha256") == digest(pdf),
                "PDF differs from observed build")
        return receipt
    keys(receipt, {"id", "version", "schema", "manifest_sha256", "platform", "profiles"}, "observed build")
    require(receipt["id"] == m["id"] and receipt["version"] == m["version"] and receipt["schema"] == 1
            and receipt["manifest_sha256"] == digest(payload[f"{prefix}/{MANIFEST}"]),
            "build receipt belongs to a different source manifest")
    keys(receipt["profiles"], {"manuscript", "formal", "computation"}, "completed build profiles")
    for profile, result in receipt["profiles"].items():
        require(isinstance(result, dict) and
                result.get("status") == ("PASS" if profile == "manuscript" or profile in m["profiles"] else "N/A"),
                f"build receipt lacks required profile result: {profile}")
    pdf = payload[PDF]
    require(pdf.startswith(b"%PDF-") and pdf.rstrip().endswith(b"%%EOF") and
            receipt["profiles"]["manuscript"].get("pdf_sha256") == digest(pdf),
            "PDF differs from observed build")
    return receipt


def synthetic_eligible(m):
    if m["schema"] == 2:
        return m["states"]["disclosure"] == "PENDING" and m["states"]["venue"] == "NOT_SUBMITTED"
    return m["review"] == "synthetic-engineering" and m["venue"] == "not_submitted"


def inspect_selected(role, name, data):
    if role in {"figure", "shared-figure", "compute-result"} and Path(name).suffix in tex2.FIGURES:
        tex2.inspect_figure(name, data)


def closure(root, prefix, m, build_dir):
    require(decode(raw(root, STAGING)) == {"schema": m["schema"], "scope": "authored-synthetic-only"},
            "expected explicitly prepared synthetic staging root")
    require(synthetic_eligible(m), "source is outside the synthetic engineering scope")
    roles = entries_for(prefix, m)
    files = {}
    for name in roles:
        if name == PDF:
            data = raw(build_dir, "manuscript.pdf")
        elif name == RECEIPT:
            data = raw(build_dir, "BUILD-RECEIPT.json")
        elif name == "PUBLICATIONS.md":
            data = index_bytes([(prefix, m)])
        else:
            data = raw(root, name)
        safe(name, data)
        if m["schema"] == 2:
            inspect_selected(roles[name], name, data)
        files[name] = data
    build_readback(prefix, m, files)
    return files, roles


def inventory(files, roles):
    return [dict(path=n, role=roles[n], sha256=digest(files[n]), size=len(files[n]), mode="100644")
            for n in sorted(files)]


def proposal(root, prefix, m, build_dir):
    files, roles = closure(root, prefix, m, build_dir)
    result = {"schema": m["schema"], "scope": "authored-synthetic-only", "review": "proposal",
              "id": m["id"], "version": m["version"], "files": inventory(files, roles)}
    if m["schema"] == 2:
        result.update(subject_sha256=contract2.subject(m), manifest_sha256=digest(files[f"{prefix}/{MANIFEST}"]),
                      observed_sha256=digest(files[RECEIPT]), test_fixture_decision=None)
    return result


def archive_bytes(files):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_STORED) as z:
        for name, data in sorted(files.items()):
            info = zipfile.ZipInfo(name)
            info.create_system = 3
            info.external_attr = (stat.S_IFREG | 0o644) << 16
            z.writestr(info, data)
    data = buffer.getvalue()
    require(len(data) <= MAX_ARCHIVE, "archive exceeds candidate limit")
    return data


def checksums(files):
    return "".join(f"{digest(data)}  {path}\n" for path, data in sorted(files.items())).encode()


def package(root, prefix, m, build_dir, approval_path, out, *, approval_sha=None):
    require(root.resolve() not in approval_path.resolve().parents, "approval must stay outside exported root")
    data = raw(approval_path.parent, approval_path.name)
    newer = m["schema"] == 2
    if newer or approval_sha is not None:
        require(isinstance(approval_sha, str) and SHA.fullmatch(approval_sha) and digest(data) == approval_sha,
                "independent synthetic fixture decision digest is missing or differs")
    approval = decode(data)
    fields = {"schema", "scope", "review", "id", "version", "files"}
    if newer:
        fields |= {"subject_sha256", "manifest_sha256", "observed_sha256", "test_fixture_decision"}
    keys(approval, fields, "synthetic approval")
    require(type(approval["schema"]) is int and approval["schema"] == m["schema"] and
            approval["scope"] == "authored-synthetic-only" and approval["review"] == "reviewed-synthetic-fixture" and
            approval["id"] == m["id"] and approval["version"] == m["version"],
            "wrong approval scope, version, or review state")
    require(isinstance(approval["files"], list), "invalid approval inventory")
    for item in approval["files"]:
        keys(item, {"path", "role", "sha256", "size", "mode"}, "approved file")
        portable(item["path"])
        require(item["mode"] == "100644", "unapproved mode")
    files, roles = closure(root, prefix, m, build_dir)
    required_inventory = inventory(files, roles)
    require(approval["files"] == required_inventory, "approval differs from selected exact snapshot")
    manifest = {"schema": m["schema"], "id": m["id"], "version": m["version"],
                "prefix": prefix, "files": required_inventory}
    if newer:
        require(approval["subject_sha256"] == contract2.subject(m) and
                approval["manifest_sha256"] == digest(files[f"{prefix}/{MANIFEST}"]) and
                approval["observed_sha256"] == digest(files[RECEIPT]) and
                isinstance(approval["test_fixture_decision"], str) and
                re.fullmatch(r"synthetic-fixture-[a-z0-9-]{1,50}", approval["test_fixture_decision"]),
                "fixture decision is stale, malformed or disagrees with exact snapshot")
        manifest["subject_sha256"] = contract2.subject(m)
    files[PACKAGE] = encoded(manifest)
    files[SUMS] = checksums(files)
    data = archive_bytes(files)
    with fresh(root, out).open("xb") as stream:
        stream.write(data)
    return {"sha256": digest(data), "count": len(files), "id": m["id"], "version": m["version"]}


def read_zip(path, expected, *, source=False):
    require(isinstance(expected, str) and SHA.fullmatch(expected), "invalid expected archive SHA-256")
    info = path.lstat()
    require(stat.S_ISREG(info.st_mode) and not path.is_symlink() and info.st_nlink == 1 and
            not getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT and
            info.st_size <= MAX_ARCHIVE, "unsafe archive path or size")
    with path.open("rb") as stream:
        data = stream.read(MAX_ARCHIVE + 1)
    require(len(data) <= MAX_ARCHIVE and digest(data) == expected, "archive SHA-256 differs")
    payload, seen, prefixes = {}, set(), {}
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        comment = z.comment
        members = z.infolist()
        require(len(members) <= 512 and sum(m.file_size for m in members) <= MAX_ARCHIVE,
                "archive inventory exceeds candidate limit")
        for member in members:
            name = member.filename
            candidate = name.removesuffix("/") if member.is_dir() else name
            if not (source and candidate in {".gitattributes", ".gitignore"}):
                portable(candidate)
            pieces = candidate.split("/")
            for end in range(1, len(pieces) + 1):
                segment = "/".join(pieces[:end])
                require(prefixes.setdefault(segment.casefold(), segment) == segment,
                        f"ambiguous archive path component: {name}")
            folded = candidate.casefold()
            require(folded not in seen, f"duplicate/ambiguous archive path: {name}")
            seen.add(folded)
            mode = member.external_attr >> 16
            require(not member.comment and not member.flag_bits & 1, f"unsupported archive metadata: {name}")
            if member.is_dir():
                require(source and mode in {0, 0o40755, 0o40775}, f"unexpected archive directory: {name}")
                continue
            if source:
                require(mode in {0, 0o644, 0o100644}, f"unexpected source archive mode: {name} ({oct(mode)})")
            else:
                require(member.create_system == 3 and mode == 0o100644 and not member.extra and
                        member.compress_type == zipfile.ZIP_STORED and member.date_time == (1980, 1, 1, 0, 0, 0),
                        f"unexpected selected archive mode or metadata: {name}")
            require(member.file_size <= MAX_FILE, f"member too large: {name}")
            payload[name] = z.read(member)
    return payload, comment


def validate_package(archive, sha):
    files, comment = read_zip(archive, sha)
    require(not comment and PACKAGE in files and SUMS in files, "package metadata missing or unexpected")
    manifest = decode(files[PACKAGE])
    require(isinstance(manifest, dict) and type(manifest.get("schema")) is int and
            manifest["schema"] in {1, 2}, "unknown package schema")
    fields = {"schema", "id", "version", "prefix", "files"}
    if manifest["schema"] == 2:
        fields.add("subject_sha256")
    keys(manifest, fields, "selected package")
    require(files[SUMS] == checksums({n: data for n, data in files.items() if n != SUMS}), "checksum inventory differs")
    payload = {n: data for n, data in files.items() if n not in {PACKAGE, SUMS}}
    for name, data in payload.items():
        safe(name, data)
    prefix = portable(manifest["prefix"]).as_posix()
    with tempfile.TemporaryDirectory(prefix="rpt-package-") as tmp:
        root = Path(tmp)
        for name, data in payload.items():
            put(root, name, data)
        m = load_publication(root, prefix)
        require(m["schema"] == manifest["schema"] and m["id"] == manifest["id"] and
                m["version"] == manifest["version"] and synthetic_eligible(m),
                "publication identity, version or synthetic scope mismatch")
        roles = entries_for(prefix, m)
        require(payload.keys() == roles.keys() and manifest["files"] == inventory(payload, roles),
                "archive contains an unexpected or missing entry")
        require(payload["PUBLICATIONS.md"] == index_bytes([(prefix, m)]), "selected index differs")
        if m["schema"] == 2:
            require(manifest["subject_sha256"] == contract2.subject(m), "selected archive subject differs")
            for name, data in payload.items():
                inspect_selected(roles[name], name, data)
        build_readback(prefix, m, payload)
    return files, manifest


def git_init(path):
    subprocess.run([program("git"), "init", "--initial-branch=main", "--template=", "--object-format=sha1"],
                   cwd=path, env=env(), capture_output=True, check=True, timeout=30)


def write_tree(out, files, *, initialize):
    with tempfile.TemporaryDirectory(prefix="rpt-stage-", dir=out.parent) as work:
        stage = Path(work) / "tree"
        stage.mkdir()
        for name, data in files.items():
            if name in {".gitattributes", ".gitignore"}:
                (stage / name).write_bytes(data)
            else:
                put(stage, name, data)
        if initialize:
            git_init(stage)
        require(not out.exists() and not out.is_symlink(), "output appeared while staging")
        stage.rename(out)


def extract(archive, sha, out, *, initialize):
    files, manifest = validate_package(archive, sha)
    write_tree(fresh(archive, out), files, initialize=initialize)
    return manifest


def init_source(archive, sha, commit, out, name):
    require(isinstance(commit, str) and OID.fullmatch(commit), "invalid expected source commit")
    require(1 <= len(name) <= 70 and not re.search(r"[\r\n<>|]", name), "invalid collection name")
    files, comment = read_zip(archive, sha, source=True)
    require(comment == commit.encode("ascii"), "Git source archive commit comment differs")
    require({"AGENTS.md", "README.md", "LICENSE", "VERSION", "scripts/rpt.py", "TEMPLATE_BASELINE.md",
             "TEMPLATE_UPGRADES.md", "PUBLICATIONS.md"} <= files.keys(), "generic source closure incomplete")
    version = files["VERSION"].decode("utf-8").removesuffix("\n")
    require(version in (TEMPLATE_VERSION, *contract2.SUPPORTED_VERSIONS), "unsupported exact source template version")
    for top in ("papers", "thesis", "shared", "generated"):
        require(not any(p.startswith(top + "/") for p in files), "source snapshot contains instance paths")
    files = {p: data for p, data in files.items() if p.split("/", 1)[0] not in {"examples", "tests"}}
    files["README.md"] = (f"# {name}\n\nIndependent publication collection. "
                          "See [publications](PUBLICATIONS.md) and [local workflow](docs/ADOPTION-QUICKSTART.md).\n"
                          "\n独立出版物合集。参见 [出版物索引](PUBLICATIONS.md) 和 [使用指南](docs/ADOPTION-QUICKSTART.md)。\n").encode()
    files["TEMPLATE_BASELINE.md"] = (
        f"# Template baseline\n\n- Generated from: {version} ({commit})\n"
        f"- Portable source SHA-256: {sha}\n- Last reviewed: {version} ({commit})\n"
        f"- Reconciled through: {version} ({commit})\n- Open delta: none\n"
    ).encode()
    write_tree(fresh(archive, out), files, initialize=True)
    require(not registry(out), "new instance is not empty")
