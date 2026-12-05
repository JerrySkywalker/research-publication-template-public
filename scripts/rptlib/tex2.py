"""The declared native mathematical LaTeX profile for trusted RPT source."""

import os
from pathlib import Path
import re
import struct
import zlib

from . import model, profiles

COMMON = {"amsmath", "amssymb", "amsthm", "graphicx", "booktabs", "hyperref"}
BUILTIN_CLASSES = {"article", "report", "amsart"}
AMSART_OPTIONS = {"10pt", "11pt", "12pt", "reqno", "leqno", "letterpaper", "a4paper"}
AMSART_FORWARD_OPTIONS = re.compile(r"\\PassOptionsToClass\s*\{[^{}]*\}\s*\{\s*amsart\s*\}")
BASE = {"main.tex", "preamble.tex", "references.bib", "sections/body.tex"}
FIGURES = {".png", ".jpg", ".jpeg", ".pdf"}
TEX_WRITES = re.compile(r"\\(?:write18|openin|openout|read|directlua|latelua|immediate|csname|inputlineno|scantokens)\b")
DEP = re.compile(r"\\(input|include|bibliography|bibliographystyle|includegraphics|documentclass|LoadClass|usepackage|RequirePackage)"
                 r"\s*(?:\[([^\[\]{}]*)\])?\s*\{([^{}]+)\}")
DEP_START = re.compile(r"\\(?:input|include|bibliography|bibliographystyle|includegraphics|documentclass|LoadClass|usepackage|RequirePackage)(?![A-Za-z@])")
REFS = re.compile(r"\\(?:ref|pageref|eqref|autoref)\*?\s*\{([^{}]+)\}")
CITES = re.compile(r"\\(?:cite|citep|citet|nocite)(?:\[[^\[\]]*\]){0,2}\s*\{([^{}]+)\}")
CLASS = re.compile(r"[a-z][a-z0-9-]{0,50}")


def inspect_figure(name, data):
    """Identify the bounded fixture formats and reject unreviewed metadata carriers."""
    suffix = Path(name).suffix.lower()
    if suffix == ".png":
        model.require(data[:8] == b"\x89PNG\r\n\x1a\n", f"invalid PNG: {name}")
        pos, dimensions, seen_data, ended = 8, None, False, False
        while pos + 12 <= len(data):
            size = int.from_bytes(data[pos:pos + 4], "big")
            end = pos + size + 12
            model.require(end <= len(data), f"truncated PNG chunk: {name}")
            tag, content = data[pos + 4:pos + 8], data[pos + 8:end - 4]
            model.require(tag in {b"IHDR", b"PLTE", b"IDAT", b"IEND", b"tRNS", b"sRGB", b"gAMA", b"pHYs"}
                          and zlib.crc32(tag + content) == int.from_bytes(data[end - 4:end], "big"),
                          f"unreviewed or invalid PNG chunk: {name}")
            if tag == b"IHDR":
                model.require(pos == 8 and size == 13, f"invalid PNG header: {name}")
                dimensions = struct.unpack(">II", content[:8])
            if tag == b"IDAT":
                seen_data = True
            if tag == b"IEND":
                ended = size == 0 and end == len(data)
                break
            pos = end
        model.require(ended and seen_data and dimensions and 0 < min(dimensions) <= max(dimensions) <= 4096,
                      f"invalid or oversized PNG: {name}")
        return {"format": "PNG", "dimensions": list(dimensions)}
    if suffix in {".jpeg", ".jpg"}:
        model.require(data.startswith(b"\xff\xd8") and data.endswith(b"\xff\xd9"), f"invalid JPEG: {name}")
        pos, dimensions = 2, None
        while pos + 4 < len(data):
            marker = data[pos:pos + 2]
            model.require(marker[0] == 255, f"invalid JPEG segment: {name}")
            if marker == b"\xff\xda":
                break
            size = int.from_bytes(data[pos + 2:pos + 4], "big")
            model.require(size >= 2 and pos + 2 + size < len(data), f"truncated JPEG segment: {name}")
            content = data[pos + 4:pos + 2 + size]
            allowed = marker in {b"\xff\xdb", b"\xff\xc0", b"\xff\xc4", b"\xff\xdd"}
            allowed |= marker == b"\xff\xe0" and content.startswith(b"JFIF\0") and len(content) == 14
            model.require(allowed, f"unreviewed JPEG segment or metadata: {name}")
            if marker == b"\xff\xc0":
                model.require(len(content) >= 5, f"missing JPEG geometry: {name}")
                dimensions = (int.from_bytes(content[3:5], "big"), int.from_bytes(content[1:3], "big"))
            pos += size + 2
        model.require(data[pos:pos + 2] == b"\xff\xda" and dimensions and 0 < min(dimensions) <= max(dimensions) <= 4096,
                      f"invalid or oversized JPEG: {name}")
        return {"format": "JPEG", "dimensions": list(dimensions)}
    model.require(suffix == ".pdf" and data.startswith(b"%PDF-") and data.rstrip().endswith(b"%%EOF"),
                  f"invalid PDF figure: {name}")
    model.require(not re.search(rb"/(?:EmbeddedFiles|JavaScript|Launch|OpenAction|Author|Subject|Keywords)\b", data),
                  f"PDF figure requires further metadata review: {name}")
    return {"format": "PDF", "review": "literal bytes scoped; separate content and metadata review required"}


def sources(root, prefix, m):
    local, files = {}, {}
    for row in m["artifacts"]:
        name = row["path"]
        if name.startswith("manuscript/"):
            local[name.removeprefix("manuscript/")] = (f"{prefix}/{name}", row)
        elif name.startswith("results/") and Path(name).suffix in FIGURES | {".tex"}:
            local["rpt-results/" + name.removeprefix("results/")] = (f"{prefix}/{name}", row)
    for row in m["shared"]:
        path = row["path"]
        where = "rpt-shared/" + path.removeprefix("shared/")
        model.require(where not in local, f"duplicate staged TeX path: {where}")
        local[where] = (path, row)
    portable_names = [p.casefold() for p in local]
    model.require(len(portable_names) == len(set(portable_names)), "ambiguous TeX path aliases")
    for name, (path, row) in local.items():
        data = model.raw(root, path)
        model.require(model.digest(data) == row["sha256"], f"changed TeX input: {path}")
        files[name] = data
    return files


def approved(plan, files, m):
    model.keys(plan, {"engine", "class", "packages", "bib_style", "files"}, "manuscript plan")
    model.require(plan["engine"] in {"native", "pdflatex", "tectonic"}, "unsupported native engine declaration")
    model.require(isinstance(plan["files"], list) and sorted(set(plan["files"])) == plan["files"] and
                  set(plan["files"]) == files.keys() - BASE, "declared TeX files differ from staged closure")
    model.require(isinstance(plan["class"], str) and CLASS.fullmatch(plan["class"]), "invalid TeX class declaration")
    local_classes = {p.removesuffix(".cls") for p in files if p.endswith(".cls") and "/" not in p}
    local_styles = {p.removesuffix(".sty") for p in files if p.endswith(".sty") and "/" not in p}
    bib_styles = {"plain", "abbrv", "unsrt", "alpha", "amsplain"} | {
        p.removesuffix(".bst") for p in files if p.endswith(".bst") and "/" not in p}
    model.require(plan["class"] in BUILTIN_CLASSES | local_classes, "unapproved document class")
    model.require(isinstance(plan["packages"], list) and len(set(plan["packages"])) == len(plan["packages"]) and
                  set(plan["packages"]) <= COMMON | local_styles, "unapproved LaTeX package or style")
    model.require(plan["bib_style"] in bib_styles, "unapproved bibliography style")
    return local_classes


def validate(root, prefix, m):
    files = sources(root, prefix, m)
    plan = m["plans"]["manuscript"]
    local_classes = approved(plan, files, m)
    labels, refs, cites, bibs, classes, styles, used_packages = [], set(), set(), set(), [], [], set()
    graphics = {}
    for name, data in sorted(files.items()):
        suffix = Path(name).suffix
        if suffix in FIGURES:
            graphics[name] = inspect_figure(name, data)
            continue
        if suffix not in {".tex", ".cls", ".sty"}:
            continue
        content = profiles.clean_tex(data)
        model.require(not TEX_WRITES.search(content), f"unsupported executable TeX construct: {name}")
        model.require(not AMSART_FORWARD_OPTIONS.search(content), f"undeclared forwarded amsart options: {name}")
        deps = DEP.findall(content)
        model.require(len(deps) == len(DEP_START.findall(content)), f"unsupported indirect TeX dependency: {name}")
        for kind, options, value in deps:
            model.require(not options or re.fullmatch(r"[A-Za-z0-9 .,/=%_-]+", options), f"unsafe TeX options: {name}")
            if kind in {"documentclass", "LoadClass"} and value == "amsart" and options:
                chosen = [option.strip() for option in options.split(",")]
                model.require(len(chosen) == len(set(chosen)) and set(chosen) <= AMSART_OPTIONS,
                              "unqualified amsart class option")
            if kind == "documentclass":
                model.require(name == "main.tex", "document class outside main manuscript")
                classes.append(value)
            elif kind == "LoadClass":
                model.require(name.removesuffix(".cls") in local_classes and value in BUILTIN_CLASSES,
                              "local class inherits an unreviewed class")
            elif kind in {"usepackage", "RequirePackage"}:
                names = {item.strip() for item in value.split(",")}
                model.require(names <= set(plan["packages"]), f"undeclared TeX package: {value}")
                used_packages.update(names)
            elif kind == "bibliographystyle":
                styles.append(value)
            elif kind == "bibliography":
                paths = {f"{item.strip()}.bib" for item in value.split(",")}
                model.require(paths <= files.keys(), "missing or undeclared bibliography source")
                bibs.update(paths)
            elif kind == "includegraphics":
                model.require(value in files and Path(value).suffix in FIGURES, f"missing or undeclared graphics input: {value}")
            else:
                model.require(value in files and value.endswith(".tex"), f"missing or undeclared TeX input: {value}")
        labels += profiles.TEX_LABEL.findall(content)
        refs |= set(REFS.findall(content))
        for group in CITES.findall(content):
            cites |= {item.strip() for item in group.split(",")}
    model.require(classes == [plan["class"]] and styles == [plan["bib_style"]] and
                  used_packages == set(plan["packages"]), "actual TeX declarations differ from plan")
    model.require(len(labels) == len(set(labels)), "duplicate TeX label")
    model.require(refs <= set(labels) and {c["label"] for c in m["claims"]} <= set(labels), "unresolved label or claim")
    known = []
    for path in sorted(bibs):
        text = files[path].decode("utf-8")
        model.require(not re.search(r"(?im)^\s*@preamble\b", text), "unreviewed bibliography preamble")
        known.extend(re.findall(r"(?m)^@[A-Za-z]+\s*\{\s*([^,\s]+)\s*,", text))
    model.require(bool(cites) and len(known) == len(set(known)) and cites <= set(known), "unresolved or duplicate bibliography key")
    return files, set(labels), cites, graphics


def observed(work, engine, files):
    """Audit native recorder input paths and package observations."""
    cwd = work / "manuscript"
    allow_generated = {f"main.{suffix}" for suffix in ("aux", "bbl", "blg", "out", "toc", "lof", "lot", "log")}
    local, runtime = set(), set()
    if engine == "pdflatex":
        tex = Path(profiles.program(engine))
        roots = [tex.parents[3]]
        roots += [Path(os.environ[k]) / "MiKTeX" for k in ("LOCALAPPDATA", "APPDATA", "PROGRAMDATA") if k in os.environ]
        for line in (cwd / "main.fls").read_text("utf-8", errors="replace").splitlines():
            if not line.startswith("INPUT "):
                continue
            source = (cwd / line[6:]).resolve()
            if source.is_relative_to(cwd):
                name = source.relative_to(cwd).as_posix()
                model.require(name in files or name in allow_generated, f"undeclared recorder input: {name}")
                if name in files:
                    local.add(name)
            else:
                model.require(any(source.is_relative_to(path.resolve()) for path in roots),
                              f"recorder input outside trusted native distribution: {source.name}")
                runtime.add(source.name)
    else:
        depfile = cwd / "rpt-deps.mk"
        text = depfile.read_text("utf-8")
        tokens = text.split(":", 1)[1].replace("\\\n", " ").split()
        for token in tokens:
            source = (cwd / token).resolve()
            model.require(source.is_relative_to(cwd), "Tectonic observed a nonlocal source dependency")
            name = source.relative_to(cwd).as_posix()
            model.require(name in files or name in allow_generated, f"undeclared Tectonic input: {name}")
            if name in files:
                local.add(name)
        log = (cwd / "main.log").read_text("utf-8", errors="replace")
        runtime = set(re.findall(r"(?m)^(?:Package|Document Class): ([A-Za-z0-9-]+)", log))
    model.require("main.tex" in local, "native recorder failed to identify main manuscript")
    return {"local_sources": sorted(local), "distribution_entries": sorted(runtime)}


def build(root, prefix, m, work, log, engine):
    files, labels, cites, graphics = validate(root, prefix, m)
    plan = m["plans"]["manuscript"]
    model.require(plan["engine"] in {"native", engine}, "selected native engine disagrees with manuscript plan")
    for name, data in files.items():
        model.put(work / "manuscript", name, data)
    result = profiles.build_tex(work, log, m, labels, cites, engine, recorder=True)
    result.update(observed_dependencies=observed(work, engine, files), figures=graphics,
                  declared_sha256={name: model.digest(data) for name, data in sorted(files.items())})
    return result
