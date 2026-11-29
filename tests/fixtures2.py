"""Install authored general-profile overlays into a fresh neutral scaffold."""

from pathlib import Path
import shutil
import sys

from rptlib import model, tex2

SOURCE = Path(__file__).resolve().parents[1] / "examples/general"
ITEMS = {
    "P001": ("papers/P001-mathematical-manuscript", "Synthetic mathematical manuscript"),
    "P002": ("papers/P002-polynomial-proofs", "Synthetic independent polynomial proofs"),
    "P003": ("papers/P003-neutral-means", "Synthetic grouped means"),
    "P004": ("papers/P004-combined-artifacts", "Synthetic combined numeric and formal artifacts"),
    "DOC": ("thesis/doctoral-thesis", "Synthetic thesis with prior publications"),
}
FORMAL = {
    "P002": {
        "package": "evenNotes", "library": "EvenNotes", "public": "mathlib-4.36.0",
        "modules": ["EvenNotes", "EvenNotes.Polynomial"],
        "claims": {"EvenNotes.Algebra.expand": {"kind": "theorem", "expected": "ReviewedPolynomial.expandStatement"},
                   "EvenNotes.Algebra.atZero": {"kind": "theorem", "expected": "ReviewedPolynomial.zeroStatement"}},
        "definitions": {"EvenNotes.Algebra.square": "ReviewedPolynomial.square"},
        "axioms": ["propext"],
    },
    "P004": {
        "package": "gridNotes", "library": "GridNotes", "public": "core",
        "modules": ["GridNotes", "GridNotes.Integer"],
        "claims": {"GridNotes.Core.step": {"kind": "theorem", "expected": "ReviewedGrid.stepStatement"}},
        "definitions": {"GridNotes.Core.twice": "ReviewedGrid.twice"},
        "axioms": [],
    },
}
EXACT = {"comparison": "exact", "absolute_tolerance": "0", "units": "", "count": None}
COMPUTE = {
    "P003": {
        "method": "group-means", "run": "mean-synthetic-v1", "adapter": "python-stdlib-v2",
        "inputs": ["computation/inputs/values.csv"], "seed": None,
        "outputs": {"means.json": {"comparison": "numeric-json", "absolute_tolerance": "0.000001",
                                  "units": "unitless", "count": 2}, "table.tex": EXACT},
        "limits": "Authored decimal means with a fixed positive absolute tolerance and no real measurement.",
    },
    "P004": {
        "method": "integer-square", "run": "integer-synthetic-v1", "adapter": "python-stdlib-v2",
        "inputs": ["computation/inputs/magnitudes.json"], "seed": None, "outputs": {"squares.json": EXACT},
        "limits": "Exact toy integers. Software and numerical checks are distinct from scientific interpretation.",
    },
}


def add_claim(m, identity, kind, label, coverage, evidence, target=""):
    m["claims"].append({"revision": f"{m['id']}-{identity}/r1", "kind": kind, "label": label, "coverage": coverage,
                        "evidence": evidence, "target": target})


def role(name):
    path = Path(name)
    category = path.parts[0]
    if category == "manuscript":
        return {".cls": "tex-class", ".sty": "tex-style", ".bst": "tex-style"}.get(
            path.suffix, "figure" if path.suffix in tex2.FIGURES else "manuscript")
    if category == "formal":
        return "formal-source" if path.suffix == ".lean" and path.parts[1] != "review" else "formal-lock"
    if category == "computation":
        return {".py": "compute-source"}.get(path.suffix, "compute-lock" if path.name == "DEPENDENCIES.json" else "compute-input")
    if category == "results":
        return "compute-result"
    raise ValueError(name)


def install(q, pub, prior=()):
    prefix, title = ITEMS[pub]
    slug = prefix.split("/", 1)[1].removeprefix(pub + "-")
    q.cli(f"new-{pub}", q.instance, "new", pub, slug, "--title", title,
          "--kind", "thesis" if pub == "DOC" else "paper")
    target, overlay = q.instance / prefix, SOURCE / pub
    m = model.decode((target / model.MANIFEST).read_bytes())
    m.update(rights="Authored neutral engineering example under MIT fixture terms",
             limitations="Synthetic-only. Separate engineering evidence, human science and real-content decisions.")
    for category in ("manuscript", "formal", "computation"):
        if (overlay / category).is_dir():
            shutil.copytree(overlay / category, target / category, dirs_exist_ok=True)
    if pub in FORMAL:
        m["plans"]["formal"] = FORMAL[pub]
        m["profiles"].append("formal")
        m["states"]["formal"] = "PARTIAL"
    if pub in COMPUTE:
        m["plans"]["computation"] = COMPUTE[pub]
        m["profiles"].append("computation")
        m["states"]["computation"] = "RECORDED"
        result = target / "results"
        result.mkdir()
        q.run(f"seal-authored-results-{pub}", [sys.executable, "-I", "-S", "-B", "computation/run.py",
               "computation/config.json", "computation/inputs", "results"], target)
    if pub == "P001":
        m["plans"]["manuscript"]["class"] = "rptmath"
        m["plans"]["manuscript"].update(packages=["amsmath", "amssymb", "amsthm", "graphicx",
                                                 "booktabs", "hyperref", "rptsupport"], bib_style="abbrv")
        for identity, kind, label in (("DEF-001", "definition", "def:double"),
                                      ("THM-001", "theorem", "lem:increment"), ("THM-002", "theorem", "thm:additive")):
            add_claim(m, identity, kind, label, "ordinary", ["manuscript/sections/body.tex"])
    elif pub == "P002":
        for number, label, declaration in (("001", "thm:square", "expand"), ("002", "thm:zero", "atZero")):
            add_claim(m, f"THM-{number}", "theorem", label, "compiled",
                      ["formal/EvenNotes/Polynomial.lean", "formal/review/Expected.lean"], "EvenNotes.Algebra." + declaration)
        add_claim(m, "THM-003", "theorem", "thm:one", "ordinary", ["manuscript/sections/body.tex"])
        m["external"] = model.decode((overlay / "external.json").read_bytes())
        add_claim(m, "THM-004", "theorem", "sec:external", "recorded", ["external:prior-odd-sum"], "external:prior-odd-sum")
    elif pub == "P003":
        add_claim(m, "NUM-001", "numerical", "tab:means", "reproduced", [
            "computation/run.py", "computation/oracle.py", "computation/inputs/values.csv",
            "results/means.json", "results/table.tex"], "group-means")
        m["external"] = model.decode((overlay / "external.json").read_bytes())
        add_claim(m, "NUM-002", "numerical", "sec:recorded", "recorded", ["external:mock-output"], "external:mock-output")
    elif pub == "P004":
        add_claim(m, "THM-001", "theorem", "thm:step", "compiled",
                  ["formal/GridNotes/Integer.lean", "formal/review/Expected.lean"], "GridNotes.Core.step")
        add_claim(m, "NUM-001", "numerical", "tab:sum", "reproduced", [
            "computation/run.py", "computation/oracle.py", "computation/inputs/magnitudes.json", "results/squares.json"
        ], "integer-square")
    else:
        m["prior"] = list(prior)
    selected = {i["path"] for i in m["artifacts"]}
    tex_files = set()
    for category in ("manuscript", "formal", "computation", "results"):
        for path in sorted((target / category).rglob("*")):
            if path.is_file():
                name = path.relative_to(target).as_posix()
                if name not in selected:
                    m["artifacts"].append({"path": name, "role": role(name), "size": 0, "sha256": ""})
                if category == "manuscript":
                    tex_files.add(name.removeprefix("manuscript/"))
                if category == "results" and path.suffix in tex2.FIGURES | {".tex"}:
                    tex_files.add("rpt-results/" + path.name)
    if pub == "P004":
        name = "shared/neutral-symbols.tex"
        data = (overlay / name).read_bytes()
        model.put(q.instance, name, data)
        m["shared"].append({"path": name, "role": "shared-tex", "size": 0, "sha256": ""})
        tex_files.add("rpt-shared/neutral-symbols.tex")
    m["plans"]["manuscript"]["files"] = sorted(tex_files - tex2.BASE)
    model.put(target, model.MANIFEST, model.encoded(m))
    q.cli(f"record-{pub}", q.instance, "record", pub)
    return target
