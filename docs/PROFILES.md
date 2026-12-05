# Supported native profiles

| Profile | Bounded implementation |
| --- | --- |
| Manuscript | Windows MiKTeX pdfLaTeX with BibTeX, or WSL Tectonic. Article, report, AMS article and declared local classes/styles. Literal sections, appendix, bibliography, table and figures. |
| Formal | Independent TOML projects. Lean 4.36.0 Core and Mathlib, and separately pinned Lean 4.35.0 with Mathlib. Compiled type and material definition locks, accepted imports and transitive axiom audit. |
| Computation | Native CPython stdlib. Reviewed run.py and independent oracle.py, explicit input/config/lock, exact results or finite JSON numbers with declared absolute tolerance. |
| Recorded-only | Exact public HTTPS location, revision, digest, size and limits. No automatic retrieval or execution. |

The manuscript plan declares the class, engine, package names, bibliography style and file closure. The AMS variant accepts **amsart** with amsplain or an existing reviewed bibliography style. Supported AMS class options are 10pt, 11pt, 12pt, reqno, leqno, letterpaper and a4paper. A declared local class may inherit amsart. The example exercises AMS mathematics, theorem, lemma, definition and proof environments, references, a table and a small PNG. Existing PDF and baseline JPEG support remains available. The driver checks dependency observations and compiled labels and citations. Each PDF is hashed individually. Use trusted source. Shell escape and external build hooks are disabled.

## Independent native Lean pins

| Formal plan public selector | Lean commit | Approved public graph | Native environment |
| --- | --- | --- | --- |
| core | 611c117bfaf7b7ae1cfcf246ce6fba31e8f509e9 (4.36.0) | Built-in Lean Core | RPT_LEAN_BIN |
| mathlib-4.36.0 | 611c117bfaf7b7ae1cfcf246ce6fba31e8f509e9 | fc4f59e577feb1a4956671bc04ac18aaaf8cd842 and eight locked public packages | RPT_LEAN_BIN, RPT_PUBLIC_LEAN_CACHE |
| mathlib-4.35.0 | eb6cafb7290e8bd5f2937522d8d804f58f02bafc | 56a005855ea17e0b0958f73ec801ae140b0a1679 and eight locked public packages | RPT_LEAN_435_BIN, RPT_PUBLIC_LEAN_435_CACHE |

The selected publication declares its own toolchain file, Lake config, package lock, accepted modules, expected types and material definitions, and permitted axioms. The driver verifies compiler and Lake identity and checks the complete materialized public package graph before and after each native build. Keep separate package pools per version and operating system. A pool may contain official matching compiled cache artifacts. Prepare it separately from builds with the exact reviewed package graph. On Windows, use a short existing parent for native proof build outputs and a short native package-pool path. Record matching per-checkout core.autocrlf only when needed for an already reviewed CRLF copy. The driver omits ambient Git system and global settings. A missing, dirty or mismatched graph cannot supply native verification. Unlisted toolchains require a new compatibility qualification.

For computations, the driver compares native results to both stored bytes and an independently authored oracle, either exactly or within explicitly declared finite tolerances. Other executors and external results can be recorded with limits. Engineering check results describe the declared operations and inputs.
