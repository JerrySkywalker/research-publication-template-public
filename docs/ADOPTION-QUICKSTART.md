# Adopt RPT v0.1.1 | 采用 RPT v0.1.1

Obtain the reviewed portable Git ZIP, exact candidate commit and independently communicated SHA-256 from the [v0.1.1 release](https://github.com/JerrySkywalker/research-publication-template-public/releases/tag/v0.1.1). Start with the generic CLI in an authorized exact source checkout or a trusted tool directory extracted from the reviewed ZIP. The tool initializes a fresh independent Git repository with no remote and records the immutable origin.

从 v0.1.1 发行获取源码 ZIP 和 SHA-256，核对其提交和摘要。使用对应 CLI 建立无远端的独立合集，保留生成来源。

```text
python scripts/rpt.py init --source EXACT_ZIP --sha256 EXACT_ZIP_SHA256 --commit EXACT_COMMIT --out FRESH_COLLECTION --name "Publication collection"
cd FRESH_COLLECTION
python scripts/rpt.py new P001 first-paper --title "Neutral mathematical manuscript"
python scripts/rpt.py validate
python scripts/rpt.py build P001 --profile manuscript --out FRESH_OUTPUT
```

Use Python 3.11 or newer and the declared native TeX engine. Each output must be a fresh path with an existing parent. On Windows, use a short parent path for native Lean builds and keep its package-pool path short. Optional proofs and computation are absent in a plain scaffold. See [declared profiles](PROFILES.md), [collection states](COLLECTION.md) and the separate source examples. The following commands run the exact generic source harness. Use the corresponding native command and an alternate TeX path without Lean for the plain case.

```text
python tests/qualify_general.py --engine pdflatex --plain-path "NATIVE_TEX_PATH_WITHOUT_LEAN" --out FRESH_EVIDENCE --smoke P001 P002 P003 P004
python tests/qualify_general.py --engine tectonic --plain-path "NATIVE_TEX_PATH_WITHOUT_LEAN" --out FRESH_EVIDENCE --smoke P001 P002 P003 P004
```

Set RPT_LEAN_BIN to the reviewed matching native Lean/Lake bin directory and RPT_PUBLIC_LEAN_CACHE to the reviewed native public package pool for P002. The first official cache fill may need public network access. Test mathematical LaTeX, pinned Mathlib, two numerical methods and combined configuration with the supplied neutral fixtures. The plain test requires neither Lean nor compute.

两端分别使用原生 Git、Python 和 TeX。Windows 原生 Lean 构建应使用较短的输出父路径及依赖缓存路径。仅在相应配置中提供已核验的 Lean 4.36.0 和 Mathlib 缓存。四篇合成论文覆盖普通数学文稿、Mathlib、数值计算和组合配置。

For a populated reviewed publication use the appropriate scoped command. Refresh exact declared digest records before an authorized changed revision. Each routine records engineering observations separately from human decisions.

```text
python scripts/rpt.py validate P002
python scripts/rpt.py build P002 --profile formal --out FRESH_LEAN_OUTPUT
python scripts/rpt.py build P003 --profile computation --out FRESH_COMPUTE_OUTPUT
python scripts/rpt.py build P004 --profile all --out FRESH_COMBINED_OUTPUT
```

Existing collections retain their original manifest versions and approval records. Use the [reviewed upgrade procedure](MIGRATION.md) before replacing template-owned files. Do not change older release identities or assume publication rights.

For reviewed neutral fixtures only, see [local staging](DISCLOSURE.md). Use a complete staged build. The independent fixture decision file remains outside staging and is checked against a separately trusted digest.

```text
python scripts/rpt.py propose P001 --build COMPLETED_BUILD
python scripts/rpt.py package P001 --build COMPLETED_BUILD --approval FIXTURE_DECISION_JSON --approval-sha256 EXACT_DECISION_SHA256 --out SELECTED_BUNDLE
python scripts/rpt.py verify-package --archive SELECTED_BUNDLE --sha256 EXACT_BUNDLE_SHA256
python scripts/rpt.py extract --archive SELECTED_BUNDLE --sha256 EXACT_BUNDLE_SHA256 --out FRESH_CONSUMER --git
```

可复用提示词：“在获得授权的隔离工作区，用已核验的 RPT 已发行源码创建无远端的本地合成合集。构建一篇无敏感内容的数学示例并核查证据和依赖。实际披露和发布留待独立审批。” 工程运行结果不授予作者、权利、科研和对外操作权限。
