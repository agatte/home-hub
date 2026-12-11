# Maintained HD artifact scripts (#217)

These are the maintained source copies of three scripts in the private
`local-neutral-interaction-hd` delivery. They are **not a standalone renderer**
and must not be launched from this repository folder. The remaining package,
its `common.py`, scene, frames and media stay private under the artifact root.

[Operational runbook](../../docs/dashboard/APARTMENT_CANVAS_RUNBOOK.md).
The D-mapped installed `media.py` and `prepare_media.py` were imported unchanged,
including both owner-verified cutover fixes. `run.ps1` additionally refuses any
artifact parent other than `C:\Work\ApartmentCanvasData` before writing, and
checks native Git failures. No old-root fallback or render-policy change.

Maintain these copies first. Before updating the private package, preserve its
current scripts in a new D-side evidence directory, review/test the change, and
copy only the three named files after exact-source and quiescence checks. Confirm
SHA-256 equality between maintained and installed copies. Do not overwrite an
unreviewed divergent local version or regenerate from an old task prompt.

Compatibility contract:
- The source frame must match its recorded SHA-256 and frame index. An existing
  encoder file may be the same file or a byte-identical copy; a different hash
  remains an error. No metadata-only or filename-only acceptance.
- Only `source.path`, `source.prior_seal`, and `reference_scene.path` may translate
  from their exact expected legacy Sandbox paths. Complete manifest equality
  still follows; unrelated paths, hashes, decoder settings and other fields
  must match. Historical manifests are not rewritten on disk.

`tests/test_apartment_canvas_storage_cutover.py` executes the actual source's
preparation function and manifest-comparison block with synthetic fixtures.
It needs no private media or rendering dependencies. The real D-side launcher
sample/full verification separately exercises the complete installed scripts.

The archived `cutover-originals` and old C: artifact tree are never update targets.
Keep historical package seals unchanged; they do not describe revised scripts,
operational notes or newly appended logs. Record new evidence separately.
