"""RPT collection metadata and portable file handling."""

import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import stat

TEMPLATE_VERSION = "0.1.0-rc.1"
MANIFEST = "evidence/MANIFEST.yaml"
VERSION = re.compile(r"(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)")
IDENTITY = re.compile(r"P[0-9]{3}|DOC")
SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
PART = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,79}")
LABEL = re.compile(r"[a-z][a-z0-9-]*:[a-z0-9-]+")
SHA = re.compile(r"[0-9a-f]{64}")
OID = re.compile(r"[0-9a-f]{40}")
MAX_FILE = 16 * 1024 * 1024
BASE_FILES = {
    "README.md": "documentation",
    "PUBLICATION.md": "documentation",
    "CLAIMS.md": "documentation",
    "REPRODUCE.md": "documentation",
    "evidence/VERIFICATION.md": "verification",
    "manuscript/main.tex": "manuscript",
    "manuscript/preamble.tex": "manuscript",
    "manuscript/references.bib": "manuscript",
}
ROLES = {
    "manuscript": {"manuscript"},
    "formal": {"formal-source", "formal-lock"},
    "computation": {"compute-source", "compute-input", "compute-lock"},
    "results": {"compute-result"},
}
STATUS = {"not_submitted", "submitted", "accepted", "published"}


class Invalid(ValueError):
    """The input does not satisfy the candidate contract."""


def require(condition, message):
    if not condition:
        raise Invalid(message)


def portable(name):
    require(isinstance(name, str) and 0 < len(name) <= 220, "invalid path")
    parts = name.split("/")
    for item in parts:
        stem = item.split(".", 1)[0].casefold()
        reserved = {"con", "prn", "aux", "nul", "clock$", "conin$", "conout$"}
        require(
            PART.fullmatch(item) and not item.endswith(".")
            and stem not in reserved and not re.fullmatch(r"(?:com|lpt)[0-9]", stem),
            f"nonportable path: {name}",
        )
    return PurePosixPath(*parts)


def plain(path, *, directory=False):
    info = path.lstat()
    require(
        not stat.S_ISLNK(info.st_mode)
        and not getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT,
        f"link/reparse point denied: {path}",
    )
    if directory:
        require(stat.S_ISDIR(info.st_mode), f"expected directory: {path}")
    else:
        require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, f"expected regular unlinked file: {path}")
        require(not info.st_mode & 0o111, f"executable file denied: {path}")
        require(info.st_size <= MAX_FILE, f"file exceeds candidate limit: {path}")
    return info


def raw(root, name):
    parts = portable(name).parts
    plain(root, directory=True)
    path = root
    for part in parts[:-1]:
        path /= part
        plain(path, directory=True)
    path /= parts[-1]
    plain(path)
    with path.open("rb") as stream:
        data = stream.read(MAX_FILE + 1)
    require(len(data) <= MAX_FILE, f"file exceeds candidate limit: {name}")
    return data


def digest(data):
    return hashlib.sha256(data).hexdigest()


def unique_object(pairs):
    obj = {}
    for key, value in pairs:
        require(key not in obj, f"duplicate JSON key: {key}")
        obj[key] = value
    return obj


def forbidden_constant(value):
    raise Invalid(f"invalid JSON constant: {value}")


def decode(data):
    return json.loads(data.decode("utf-8"), object_pairs_hook=unique_object, parse_constant=forbidden_constant)


def encoded(obj):
    return (json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")


def keys(obj, expected, context):
    require(isinstance(obj, dict) and obj.keys() == set(expected), f"invalid fields: {context}")


def put(root, name, data):
    path = root.joinpath(*portable(name).parts)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def fresh(root, out):
    root_real, out_real = root.resolve(), out.resolve()
    require(out_real != root_real and root_real not in out_real.parents,
            "use a fresh output path outside the collection")
    require(not out.exists() and not out.is_symlink(), f"output already exists: {out}")
    require(out.parent.is_dir(), "output parent must already exist")
    return out


def publication_path(pub_id, kind, slug):
    require(isinstance(pub_id, str) and IDENTITY.fullmatch(pub_id), "invalid publication ID")
    require(isinstance(slug, str) and SLUG.fullmatch(slug), "invalid slug")
    require(kind in {"paper", "thesis"}, "invalid publication kind")
    require((pub_id == "DOC") == (kind == "thesis"), "publication ID and kind differ")
    return f"papers/{pub_id}-{slug}" if kind == "paper" else f"thesis/{slug}"


def publication_dirs(root, selected=None):
    for parent in ("papers", "thesis"):
        if selected is not None and ((selected == "DOC") != (parent == "thesis")):
            continue
        path = root / parent
        if not path.exists() and not path.is_symlink():
            continue
        plain(path, directory=True)
        for child in sorted(path.iterdir()):
            if selected not in (None, "DOC") and child.name.split("-", 1)[0] != selected:
                continue
            plain(child, directory=True)
            yield f"{parent}/{child.name}"


def human_publication(m):
    lines = [
        f"# {m['title']}", "", f"- Publication ID: {m['id']}",
        f"- Kind: {m['kind']}", f"- Artifact version: {m['version']}",
        f"- Venue status: {m['venue']}", f"- Review status: {m['review']}",
        f"- Rights: {m['rights']}", f"- Authors: {m['authors']}",
        f"- Optional profiles: {', '.join(m['profiles']) or 'none'}",
        f"- Template tool version: {m['template_version']}",
    ]
    return ("\n".join(lines) + "\n").encode()


def human_claims(m):
    lines = [
        "# Claims and evidence", "",
        "| Claim revision | Kind | Manuscript label | Evidence |",
        "| --- | --- | --- | --- |",
    ]
    for c in m["claims"]:
        evidence = ", ".join(c["evidence"])
        if c["target"]:
            evidence += f" ({c['target']})"
        lines.append(f"| {c['revision']} | {c['kind']} | {c['label']} | {evidence} |")
    lines += ["", "Engineering checks report artifact coverage. Human prose agreement and scholarly review require separate decisions."]
    return ("\n".join(lines) + "\n").encode()


def index_bytes(publications):
    lines = [
        "# Publications", "",
        "| ID | Publication | Kind | Artifact version | Venue status |",
        "| --- | --- | --- | --- | --- |",
    ]
    for path, m in sorted(publications, key=lambda item: item[1]["id"]):
        lines.append(f"| {m['id']} | [{m['title']}]({path}/README.md) | {m['kind']} | {m['version']} | {m['venue']} |")
    return ("\n".join(lines) + "\n").encode()


def manifest_shape(m, prefix):
    keys(m, {"schema", "id", "kind", "slug", "title", "version", "template_version", "venue",
             "review", "authors", "rights", "profiles", "tools", "claims", "artifacts", "shared",
             "limitations", "prior"}, "publication manifest")
    require(type(m["schema"]) is int and m["schema"] == 1, "unsupported manifest schema")
    require(prefix == publication_path(m["id"], m["kind"], m["slug"]), "publication directory does not match identity")
    require(isinstance(m["version"], str) and VERSION.fullmatch(m["version"]), "invalid artifact version")
    require(m["template_version"] == TEMPLATE_VERSION, "unsupported template tool version")
    require(m["venue"] in STATUS and m["review"] in {"pending", "synthetic-engineering"},
            "unknown venue/review state")
    for field in ("title", "authors", "rights", "limitations"):
        value = m[field]
        require(isinstance(value, str) and 1 <= len(value) <= 250 and
                not any(c in value for c in "\r\n|<>[]"), f"invalid {field}")
    require(isinstance(m["profiles"], list) and
            m["profiles"] in ([], ["formal"], ["computation"], ["formal", "computation"]),
            "invalid or undeclared profile")
    keys(m["tools"], {"manuscript", *m["profiles"]}, "tools")
    require(m["tools"]["manuscript"] == "latex-bibtex", "unknown manuscript tool contract")
    if "formal" in m["profiles"]:
        require(m["tools"]["formal"] == "leanprover/lean4:v4.36.0", "unapproved Lean toolchain")
    if "computation" in m["profiles"]:
        require(m["tools"]["computation"] == "python-stdlib-v1", "unapproved computation toolchain")


def artifacts(root, prefix, m, *, check):
    objects = {}
    require(isinstance(m["artifacts"], list) and isinstance(m["shared"], list), "invalid artifact lists")
    for item in m["artifacts"] + m["shared"]:
        keys(item, {"path", "role", "sha256", "size"}, "artifact")
        path = portable(item["path"]).as_posix()
        folded = path.casefold()
        require(folded not in objects, f"duplicate artifact: {path}")
        objects[folded] = item
        if item in m["shared"]:
            require(path.startswith("shared/") and path.endswith(".tex") and
                    item["role"] == "shared-tex", f"unsupported shared artifact: {path}")
            source = path
        else:
            category = path.split("/", 1)[0]
            role = item["role"]
            if path in BASE_FILES:
                require(role == BASE_FILES[path], f"wrong role for {path}")
            elif path == "PRIOR-PUBLICATIONS.md":
                require(m["kind"] == "thesis" and role == "documentation", "prior record scope mismatch")
            else:
                require(category in ROLES and role in ROLES[category], f"unapproved role/path: {path}")
                require(category == "manuscript" or ("formal" if category == "formal" else "computation")
                        in m["profiles"], f"undeclared profile path: {path}")
            source = f"{prefix}/{path}"
        data = raw(root, source)
        if check:
            require(type(item["size"]) is int and len(data) == item["size"]
                    and digest(data) == item["sha256"], f"artifact digest differs: {path}")
        else:
            item.update(size=len(data), sha256=digest(data))
    found = {v["path"]: v["role"] for v in objects.values()}
    needed = set(BASE_FILES)
    if m["kind"] == "thesis":
        needed.add("PRIOR-PUBLICATIONS.md")
    if "formal" in m["profiles"]:
        needed.update(("formal/lean-toolchain", "formal/lakefile.toml", "formal/lake-manifest.json",
                       "formal/RPTProof.lean", "formal/review/StatementLock.lean",
                       "formal/review/ACCEPTED.json"))
    if "computation" in m["profiles"]:
        needed.update(("computation/run.py", "computation/config.json", "computation/input.csv",
                       "computation/DEPENDENCIES.json", "results/summary.json", "results/table.tex"))
    require(needed <= found.keys(), f"missing required artifacts: {', '.join(sorted(needed - found.keys()))}")
    return found


def check_claims(m, files):
    require(isinstance(m["claims"], list), "invalid claims")
    ids, labels, profiles = set(), set(), set()
    for claim in m["claims"]:
        keys(claim, {"revision", "kind", "label", "target", "evidence"}, "claim")
        revision, label, kind = claim["revision"], claim["label"], claim["kind"]
        require(isinstance(revision, str) and
                re.fullmatch(m["id"] + r"-[A-Z]{3}-[0-9]{3}/r[1-9][0-9]*", revision),
                "invalid claim revision")
        identity = revision.split("/", 1)[0]
        require(identity not in ids, f"duplicate claim ID: {identity}")
        require(isinstance(label, str) and LABEL.fullmatch(label) and label not in labels, "invalid or duplicate claim label")
        labels.add(label)
        ids.add(identity)
        require(kind in {"context", "theorem", "numerical"}, "unrecognized claim kind")
        evidence = claim["evidence"]
        require(isinstance(evidence, list) and evidence and len(set(evidence)) == len(evidence)
                and set(evidence) <= files.keys(), f"unknown claim evidence: {identity}")
        if kind == "theorem":
            profiles.add("formal")
            require(isinstance(claim["target"], str) and
                    re.fullmatch(r"RPTProof\.[A-Za-z][A-Za-z0-9_]*", claim["target"]) and
                    "formal/review/StatementLock.lean" in evidence and
                    any(files[p] == "formal-source" for p in evidence), "incomplete Lean claim mapping")
        elif kind == "numerical":
            profiles.add("computation")
            require(claim["target"] == "toy-integer-v1" and
                    {"computation/run.py", "computation/input.csv", "computation/config.json",
                     "results/table.tex", "results/summary.json"} <= set(evidence),
                    "incomplete computation claim mapping")
        else:
            require(claim["target"] == "" and all(files[p] == "manuscript" for p in evidence),
                    "context claim evidence is limited to manuscript source")
    require(profiles == set(m["profiles"]), "profile/claim coverage does not match")


def prior_view(m):
    lines = ["# Prior publications", "",
             "These references identify synthetic, public-like artifacts. Reuse requires an independent rights decision.", "",
             "| ID | Version | Local tag | Commit | Tree | Bundle SHA-256 | Status and rights |",
             "| --- | --- | --- | --- | --- | --- | --- |"]
    for p in m["prior"]:
        lines.append(f"| {p['id']} | {p['version']} | {p['tag']} | {p['commit']} | {p['tree']} | {p['bundle']} | {p['rights']} |")
    return ("\n".join(lines) + "\n").encode()


def check_prior(m):
    require(isinstance(m["prior"], list) and (m["kind"] == "thesis" or not m["prior"]), "invalid prior publications")
    seen = set()
    for p in m["prior"]:
        keys(p, {"id", "version", "tag", "commit", "tree", "bundle", "rights"}, "prior publication")
        identity = (p["id"], p["version"])
        require(re.fullmatch(r"P[0-9]{3}", p["id"]) and VERSION.fullmatch(p["version"]) and
                p["tag"] == f"paper/{p['id']}/v{p['version']}" and
                OID.fullmatch(p["commit"]) and OID.fullmatch(p["tree"]) and SHA.fullmatch(p["bundle"])
                and p["rights"] == "synthetic-reviewed-reference-only" and identity not in seen,
                "invalid prior publication anchor")
        seen.add(identity)


def load_publication(root, prefix, *, record=False):
    m = decode(raw(root, f"{prefix}/{MANIFEST}"))
    if isinstance(m, dict) and m.get("schema") == 2:
        from . import contract2
        return contract2.load(root, prefix, m, record=record)
    manifest_shape(m, prefix)
    check_prior(m)
    if record:
        put(root, f"{prefix}/PUBLICATION.md", human_publication(m))
        put(root, f"{prefix}/CLAIMS.md", human_claims(m))
        if m["kind"] == "thesis":
            put(root, f"{prefix}/PRIOR-PUBLICATIONS.md", prior_view(m))
    files = artifacts(root, prefix, m, check=not record)
    check_claims(m, files)
    if record:
        put(root, f"{prefix}/{MANIFEST}", encoded(m))
    else:
        require(raw(root, f"{prefix}/PUBLICATION.md") == human_publication(m) and
                raw(root, f"{prefix}/CLAIMS.md") == human_claims(m), "metadata projection differs")
        if m["kind"] == "thesis":
            require(raw(root, f"{prefix}/PRIOR-PUBLICATIONS.md") == prior_view(m), "prior publication view differs")
    return m


def registry(root, *, selected=None, record=False):
    if selected is not None:
        require(isinstance(selected, str) and IDENTITY.fullmatch(selected), "invalid selector")
    result = []
    ids = set()
    for path in publication_dirs(root, None if record else selected):
        inferred = "DOC" if path.startswith("thesis/") else path.split("/", 1)[1].split("-", 1)[0]
        if selected is not None and inferred != selected and not record:
            continue
        m = load_publication(root, path, record=record and inferred == selected)
        require(m["id"] not in ids, f"duplicate publication ID: {m['id']}")
        result.append((path, m))
        ids.add(m["id"])
    if selected is not None:
        require(selected in ids, f"unknown publication ID: {selected}")
    if record:
        put(root, "PUBLICATIONS.md", index_bytes(result))
    elif selected is None:
        require(raw(root, "PUBLICATIONS.md") == index_bytes(result), "publication registry differs")
    return [item for item in result if selected is None or item[1]["id"] == selected]


def base_manifest(pub_id, kind, slug, title):
    files = BASE_FILES | {"manuscript/sections/body.tex": "manuscript"}
    if kind == "thesis":
        files["PRIOR-PUBLICATIONS.md"] = "documentation"
    return {
        "schema": 1, "id": pub_id, "kind": kind, "slug": slug, "title": title,
        "version": "1.0.0", "template_version": TEMPLATE_VERSION, "venue": "not_submitted",
        "review": "pending", "authors": "Unassigned", "rights": "Synthetic scaffold only",
        "profiles": [], "tools": {"manuscript": "latex-bibtex"}, "shared": [], "prior": [],
        "claims": [{"revision": f"{pub_id}-CTX-001/r1", "kind": "context",
                    "label": "sec:context", "target": "", "evidence": ["manuscript/sections/body.tex"]}],
        "artifacts": [dict(path=p, role=role, size=0, sha256="") for p, role in sorted(files.items())],
        "limitations": "Synthetic material. Human publication and semantic review are pending.",
    }
