"""Versioned publication schema, evidence identity and independent authority states."""

import ipaddress
import re
from urllib.parse import urlsplit

from . import model

VERSION = "0.1.1"
SUPPORTED_VERSIONS = ("0.1.0-rc.2", "0.1.0", VERSION)
STATES = {
    "manuscript": {"DRAFT", "REVIEWED", "FROZEN"},
    "formal": {"NOT_APPLICABLE", "PARTIAL", "VERIFIED", "BLOCKED"},
    "computation": {"NOT_APPLICABLE", "RECORDED", "REPRODUCED", "BLOCKED"},
    "disclosure": {"PENDING", "APPROVED", "RESTRICTED"},
    "venue": {"NOT_SUBMITTED", "SUBMITTED", "ACCEPTED", "PUBLISHED"},
}
ASSERTIONS = {
    "manuscript": {"REVIEWED", "FROZEN"},
    "formal": {"VERIFIED"},
    "computation": {"REPRODUCED"},
    "disclosure": {"APPROVED"},
    "venue": {"SUBMITTED", "ACCEPTED", "PUBLISHED"},
}
PROJECTIONS = {"PUBLICATION.md", "CLAIMS.md", "PRIOR-PUBLICATIONS.md"}
DECLARATION = re.compile(r"(?:[A-Za-z][A-Za-z0-9_]*\.)+[A-Za-z][A-Za-z0-9_]*")
TOKEN = re.compile(r"[a-z][a-z0-9-]{0,79}")
ROLES = {
    "manuscript": {"manuscript": {".tex", ".bib"}, "tex-class": {".cls"}, "tex-style": {".sty", ".bst"},
                   "figure": {".png", ".jpg", ".jpeg", ".pdf"}},
    "formal": {"formal-source": {".lean"}, "formal-lock": {".lean", ".toml", ".json", ""},
               "formal-license": {".md", ".txt", ""}},
    "computation": {"compute-source": {".py"}, "compute-input": {".csv", ".json", ".txt"},
                    "compute-lock": {".json"}},
    "results": {"compute-result": {".json", ".csv", ".tex", ".txt", ".png", ".jpeg", ".jpg", ".pdf"}},
    "evidence": {"observation": {".json"}, "authority": {".json"}},
}
EXTERNAL_ROLES = {"proof", "result", "literature", "supporting-artifact"}


def safe_text(value, name, maximum=260):
    model.require(isinstance(value, str) and 0 < len(value) <= maximum and
                  not any(c in value for c in "\r\n|<>[]"), f"invalid {name}")
    return value


def public_locator(value):
    safe_text(value, "external locator", 500)
    info = urlsplit(value)
    host = info.hostname or ""
    model.require(info.scheme == "https" and re.fullmatch(r"(?:[a-zA-Z0-9-]+\.)+[a-zA-Z][a-zA-Z0-9-]+", host)
                  and not host.endswith((".local", ".internal", ".localhost", ".test", ".invalid"))
                  and info.port in (None, 443) and not info.username and not info.password
                  and not info.query and not info.fragment and info.path.startswith("/")
                  and "\\" not in value and "%" not in value, "external locator must be an explicit public HTTPS path")
    # The locators are recorded only. Validation performs no DNS or network request.
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return value
    raise model.Invalid("literal IP external locators are outside the recorded-link contract")


def external_records(items):
    model.require(isinstance(items, list), "invalid external references")
    result = {}
    for item in items:
        model.keys(item, {"id", "role", "uri", "version", "sha256", "size", "access", "limits", "locator"}, "external reference")
        ident = item["id"]
        model.require(isinstance(ident, str) and TOKEN.fullmatch(ident) and ident not in result,
                      "invalid or duplicate external reference ID")
        model.require(item["role"] in EXTERNAL_ROLES and item["access"] in {"public-recorded", "public-unavailable"},
                      "external authority must be public and recorded only")
        public_locator(item["uri"])
        for key in ("version", "limits", "locator"):
            safe_text(item[key], f"external {key}")
        model.require(isinstance(item["sha256"], str) and model.SHA.fullmatch(item["sha256"]) and
                      type(item["size"]) is int and 0 < item["size"] <= 2**40, "invalid external byte identity")
        if item["role"] == "proof":
            model.require(model.OID.fullmatch(item["version"]) and DECLARATION.fullmatch(item["locator"]),
                          "external proof requires an exact public commit and full declaration")
        result["external:" + ident] = item
    return result


def shape(m, prefix):
    model.keys(m, {"schema", "id", "kind", "slug", "title", "authors", "rights", "limitations", "version",
                   "template_version", "venue", "states", "profiles", "plans", "bindings", "stale",
                   "external", "artifacts", "shared", "claims", "prior"}, "schema 2 manifest")
    model.require(type(m["schema"]) is int and m["schema"] == 2 and m["template_version"] in SUPPORTED_VERSIONS,
                  "incompatible publication schema or template version")
    model.require(prefix == model.publication_path(m["id"], m["kind"], m["slug"]), "publication directory does not match identity")
    model.require(isinstance(m["version"], str) and model.VERSION.fullmatch(m["version"]), "invalid artifact version")
    for key in ("title", "authors", "rights", "limitations"):
        safe_text(m[key], key)
    model.require(m["profiles"] in ([], ["formal"], ["computation"], ["formal", "computation"]),
                  "invalid optional profiles")
    model.keys(m["plans"], {"manuscript", *m["profiles"]}, "declared plans")
    model.keys(m["states"], STATES, "orthogonal lifecycle")
    for dimension, options in STATES.items():
        model.require(m["states"][dimension] in options, f"invalid {dimension} state")
    model.require(m["venue"] == m["states"]["venue"].lower(), "venue projection differs from lifecycle")
    model.require(isinstance(m["stale"], list) and sorted(set(m["stale"])) == m["stale"] and
                  set(m["stale"]) <= STATES.keys(), "invalid stale dimensions")
    model.check_prior(m)


def artifact_role(path, role, m, *, shared):
    p = model.portable(path)
    if shared:
        table = {"shared-tex": {".tex"}, "shared-class": {".cls"}, "shared-style": {".sty", ".bst"},
                 "shared-figure": {".png", ".jpg", ".jpeg", ".pdf"}}
        model.require(len(p.parts) > 1 and p.parts[0] == "shared" and p.suffix in table.get(role, set()),
                      "undeclared shared file role or format")
    elif path in model.BASE_FILES or path == "PRIOR-PUBLICATIONS.md":
        expected = "documentation" if path == "PRIOR-PUBLICATIONS.md" and m["kind"] == "thesis" else model.BASE_FILES.get(path)
        model.require(role == expected, f"wrong role for {path}")
    else:
        category = p.parts[0]
        model.require(len(p.parts) > 1 and p.suffix in ROLES.get(category, {}).get(role, set()),
                      f"unapproved artifact role or format: {path}")
        if category in {"formal", "computation", "results"}:
            needed = "computation" if category == "results" else category
            model.require(needed in m["profiles"], f"undeclared profile path: {path}")
    return p


def inventory(root, prefix, m, *, record, derived):
    model.require(isinstance(m["artifacts"], list) and isinstance(m["shared"], list), "invalid artifact inventory")
    entries = {}
    for shared, items in ((False, m["artifacts"]), (True, m["shared"])):
        for row in items:
            model.keys(row, {"path", "role", "size", "sha256"}, "artifact")
            path, role = row["path"], row["role"]
            artifact_role(path, role, m, shared=shared)
            folded = path.casefold()
            model.require(folded not in entries, f"duplicate artifact: {path}")
            entries[folded] = row
            data = derived[path] if record and path in derived else model.raw(root, path if shared else f"{prefix}/{path}")
            if record:
                row.update(size=len(data), sha256=model.digest(data))
            else:
                model.require(type(row["size"]) is int and row["size"] == len(data) and row["sha256"] == model.digest(data),
                              f"artifact digest differs: {path}")
    required = set(model.BASE_FILES)
    if m["kind"] == "thesis":
        required.add("PRIOR-PUBLICATIONS.md")
    model.require(required <= {x["path"] for x in entries.values()}, "missing baseline manuscript artifacts")
    return {x["path"]: x["role"] for x in entries.values()}


def claim_contract(m, roles, external):
    model.require(isinstance(m["claims"], list), "invalid claims")
    ids, labels, mapped, computed = set(), set(), set(), set()
    for c in m["claims"]:
        model.keys(c, {"revision", "kind", "label", "target", "evidence", "coverage"}, "schema 2 claim")
        r, k, label, target, cover, evidence = (c[k] for k in ("revision", "kind", "label", "target", "coverage", "evidence"))
        model.require(isinstance(r, str) and re.fullmatch(m["id"] + r"-[A-Z]{3}-[0-9]{3}/r[1-9][0-9]*", r),
                      "invalid claim revision")
        identity = r.split("/")[0]
        model.require(identity not in ids and isinstance(label, str) and model.LABEL.fullmatch(label) and label not in labels,
                      "invalid or duplicate claim ID or label")
        ids.add(identity)
        labels.add(label)
        model.require(k in {"context", "literature", "definition", "theorem", "numerical", "empirical", "interpretive"}, "unknown claim kind")
        model.require(isinstance(evidence, list) and evidence and len(evidence) == len(set(evidence)) and
                      set(evidence) <= roles.keys() | external.keys(), "unknown or duplicate claim evidence")
        model.require(cover in {"ordinary", "compiled", "reproduced", "recorded"}, "unsupported claim coverage")
        if cover == "compiled":
            model.require("formal" in m["profiles"] and k in {"theorem", "definition"} and
                          isinstance(target, str) and DECLARATION.fullmatch(target) and
                          any(roles.get(p) == "formal-source" for p in evidence), "invalid compiled claim mapping")
            mapped.add(target)
        elif cover == "reproduced":
            model.require("computation" in m["profiles"] and k in {"numerical", "empirical"} and
                          target == m["plans"]["computation"]["method"] and
                          {"compute-source", "compute-input", "compute-result"} <= {roles.get(p) for p in evidence},
                          "incomplete reproducible claim mapping")
            computed.add(target)
        elif cover == "recorded":
            model.require(target in external and target in evidence, "recorded claim lacks an external anchor")
            expected_role = {"theorem": "proof", "definition": "proof", "numerical": "result",
                             "empirical": "result", "literature": "literature"}.get(k)
            model.require(expected_role is None or external[target]["role"] == expected_role,
                          "recorded claim and external role disagree")
        else:
            model.require(target == "" and "manuscript" in {roles.get(p) for p in evidence}, "ordinary claim needs manuscript source")
    if "formal" in m["profiles"]:
        model.require(mapped and mapped == set(m["plans"]["formal"]["claims"]), "formal plan/claim mapping differs")
    if "computation" in m["profiles"]:
        model.require(computed == {m["plans"]["computation"]["method"]}, "computation plan/claim mapping differs")


def subject(m):
    content = {k: v for k, v in m.items() if k not in {"bindings", "stale", "states", "venue"}}
    content["artifacts"] = [i for i in m["artifacts"] if i["path"] not in PROJECTIONS and
                            i["role"] not in {"observation", "authority"}]
    return model.digest(model.encoded(content))


def lifecycle(root, prefix, m, roles, external, *, record):
    states, bindings, digest = m["states"], m["bindings"], subject(m)
    model.require(isinstance(bindings, dict) and bindings.keys() <= STATES.keys(), "invalid state bindings")
    formal_applies = "formal" in m["profiles"] or any(i["role"] == "proof" for i in external.values())
    compute_applies = "computation" in m["profiles"] or any(i["role"] == "result" for i in external.values())
    fallback = {"manuscript": "DRAFT", "formal": "PARTIAL" if formal_applies else "NOT_APPLICABLE",
                "computation": "RECORDED" if compute_applies else "NOT_APPLICABLE",
                "disclosure": "PENDING", "venue": "NOT_SUBMITTED"}
    stale = set(m["stale"])
    for key in STATES:
        current = states[key]
        binding = bindings.get(key)
        if current in ASSERTIONS[key]:
            model.keys(binding, {"subject_sha256", "evidence"}, f"{key} binding")
            target = binding["evidence"]
            role = "observation" if key in {"formal", "computation"} else "authority"
            model.require(roles.get(target) == role and isinstance(binding["subject_sha256"], str)
                          and model.SHA.fullmatch(binding["subject_sha256"]), f"missing or invalid {key} evidence")
            data = model.decode(model.raw(root, f"{prefix}/{target}"))
            if binding["subject_sha256"] != digest:
                model.require(record, f"stale {key} binding")
                states[key] = fallback[key]
                del bindings[key]
                stale.add(key)
                continue
            if role == "observation":
                row = data.get("profiles", {}).get(key, {})
                model.require(data.get("schema") == 2 and data.get("subject_sha256") == digest and
                              data.get("id") == m["id"] and data.get("version") == m["version"] and
                              row.get("status") == "PASS", f"{key} requires its bound observed build receipt")
                model.require(key in m["profiles"], "recorded-only evidence cannot be asserted reproduced or verified")
                if key == "formal":
                    model.require(all(c["coverage"] == "compiled" for c in m["claims"]
                                      if c["kind"] in {"definition", "theorem"}),
                                  "partially formalized claims cannot be asserted fully verified")
                else:
                    model.require(not any(r["role"] == "result" for r in external.values()),
                                  "mixed recorded external and reproduced results require recorded state")
            else:
                model.keys(data, {"schema", "subject_sha256", "dimension", "decision", "authority", "reference"}, "authority evidence")
                model.require(data["schema"] == 2 and data["subject_sha256"] == digest and data["dimension"] == key and
                              data["decision"] == current and data["authority"] == "independent-human-record",
                              f"{key} does not have independent authority evidence")
                safe_text(data["reference"], "authority reference")
            stale.discard(key)
        else:
            model.require(binding is None, f"unasserted {key} has a binding")
    model.require((states["formal"] != "NOT_APPLICABLE") == formal_applies and
                  (states["computation"] != "NOT_APPLICABLE") == compute_applies,
                  "formal or computation applicability differs from declared evidence")
    if record:
        m["stale"] = sorted(stale)
        m["venue"] = states["venue"].lower()
    else:
        model.require(m["stale"] == sorted(stale), "stale markers contradict current verified bindings")


def views(m):
    states = m["states"]
    pub = [f"# {m['title']}", "", f"- Publication ID: {m['id']}", f"- Artifact version: {m['version']}",
           f"- Template tool version: {m['template_version']}", f"- Rights: {m['rights']}", f"- Authors: {m['authors']}", ""]
    pub += [f"- {key.title()}: {value}" for key, value in sorted(states.items())]
    pub += ["", f"Limitations: {m['limitations']}"]
    claims = ["# Claims and evidence", "", "| Claim revision | Kind | Label | Coverage | Evidence |",
              "| --- | --- | --- | --- | --- |"]
    for c in m["claims"]:
        refs = ", ".join(c["evidence"])
        if c["target"]:
            refs += f" → {c['target']}"
        claims.append(f"| {c['revision']} | {c['kind']} | {c['label']} | {c['coverage']} | {refs} |")
    claims += ["", "Compiled or reproduced coverage is distinct from human semantic agreement and disclosure."]
    output = {"PUBLICATION.md": ("\n".join(pub) + "\n").encode(),
              "CLAIMS.md": ("\n".join(claims) + "\n").encode()}
    if m["kind"] == "thesis":
        output["PRIOR-PUBLICATIONS.md"] = model.prior_view(m)
    return output


def load(root, prefix, m, *, record):
    shape(m, prefix)
    external = external_records(m["external"])
    derived = views(m)
    roles = inventory(root, prefix, m, record=record, derived=derived)
    claim_contract(m, roles, external)
    lifecycle(root, prefix, m, roles, external, record=record)
    derived = views(m)
    if record:
        for path, data in derived.items():
            destination = root / prefix / path
            if destination.exists() or destination.is_symlink():
                model.plain(destination)
            model.put(root, f"{prefix}/{path}", data)
        inventory(root, prefix, m, record=True, derived=derived)
        model.put(root, f"{prefix}/{model.MANIFEST}", model.encoded(m))
    else:
        for path, data in derived.items():
            model.require(model.raw(root, f"{prefix}/{path}") == data, f"derived {path} differs")
    return m


def scaffold(pub_id, kind, slug, title):
    m = model.base_manifest(pub_id, kind, slug, title)
    del m["review"], m["tools"]
    m.update(schema=2, template_version=VERSION, external=[], stale=[], bindings={},
             states={"manuscript": "DRAFT", "formal": "NOT_APPLICABLE", "computation": "NOT_APPLICABLE",
                     "disclosure": "PENDING", "venue": "NOT_SUBMITTED"},
             plans={"manuscript": {"engine": "native", "class": "report" if kind == "thesis" else "article",
                                   "packages": [], "bib_style": "plain", "files": []}})
    m["claims"][0]["coverage"] = "ordinary"
    return m
