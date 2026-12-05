# Collection contract

One UTF-8 JSON-compatible YAML manifest per publication records its identity, exact source, artifact roles, byte sizes, SHA-256 and claims. PUBLICATIONS.md, PUBLICATION.md and CLAIMS.md are derived views. New items use schema 2. Use P001-style paper IDs and DOC for the thesis. Artifact, template, schema and venue versions have separate meanings.

| Coverage | Evidence |
| --- | --- |
| Ordinary proof | Exact manuscript source and claim label. |
| Compiled declaration | Accepted declaration and module, independent expected expression and applicable definitions, pinned tools and graph, and the observed native receipt. |
| Reproduced result | Declared method, exact inputs and expected outputs, selected work and the observed verification receipt. |
| Recorded source | A typed public locator with revision, byte identity, access and scope recorded as provided. |

## Referencing an external native receipt

Keep schema 2. In an external record, use the public HTTPS receipt URI, the exact source revision in version (a commit for proof evidence), SHA-256 and size of the observed receipt bytes, and the exact qualified declaration in locator for a proof. In limits, identify the source file and config/lock digest, native toolchain version, checked claim or output and what was accessible or reproduced. If the receipt includes a native output hash, record it there with the observed platform and command. Use public-unavailable when access is missing and state what was unavailable. A recorded claim binds the external ID and its coverage. The CLI does not fetch or execute external URLs and does not attest that the recorded declaration or result was reproduced locally. It cannot certify the correspondence between a compiled declaration and manuscript prose.

Each local build receipt identifies exact inputs, output digests and observed operations. Record refreshes known byte identities and invalidates affected verification or review for a changed subject. Earlier sealed publication tags and receipts remain available. Manuscript state, formal coverage, computational evidence, disclosure and venue status remain independent. Human review, author and rights confirmation, release approval and actual submission require separate authority. [Profiles](PROFILES.md) · [Safe upgrade](MIGRATION.md)
