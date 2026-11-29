"""Version-aware orchestration of the declarative native profile adapters."""

from . import compute2, contract2, lean2, model, tex2
import sys


def validate(root, prefix, m):
    tex2.validate(root, prefix, m)
    if "formal" in m["profiles"]:
        lean2.files_for(root, prefix, m)
    if "computation" in m["profiles"]:
        compute2.read_inputs(root, prefix, m)


def scope_items(m, profile):
    roles = {"formal": "proof", "computation": "result"}
    return [item["id"] for item in m["external"] if item["role"] == roles[profile]]


def not_run(m, profile):
    records = scope_items(m, profile)
    if records:
        return {"status": "RECORDED", "recorded": records, "reason": "external evidence was not executed or fetched"}
    return {"status": "N/A", "reason": "optional profile absent"}


def build(root, prefix, m, out, profile, engine):
    out.mkdir()
    logs = out / "logs"
    logs.mkdir()
    receipt = {"id": m["id"], "version": m["version"], "schema": 2,
               "manifest_sha256": model.digest(model.raw(root, f"{prefix}/{model.MANIFEST}")),
               "subject_sha256": contract2.subject(m), "platform": sys.platform, "profiles": {},
               "recorded_external": [{**item, "observed_status": "RECORDED"} for item in m["external"]]}
    if profile in {"all", "manuscript"}:
        receipt["profiles"]["manuscript"] = tex2.build(root, prefix, m, out, logs, engine)
    for name, adapter in (("formal", lean2), ("computation", compute2)):
        if profile in {name, "all"}:
            result = adapter.build(root, prefix, m, out, logs) if name in m["profiles"] else not_run(m, name)
            receipt["profiles"][name] = result
    model.put(out, "BUILD-RECEIPT.json", model.encoded(receipt))
    return receipt
