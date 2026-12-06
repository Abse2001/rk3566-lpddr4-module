# Current-board checkpoint before 0.20 mm clearance work

Published to https://tscircuit.com/abse/rk3566-lpddr4-module as **0.1.32** on 6 December 2026. Existing routing and copper are unchanged. The clean package fabrication build succeeded and its rendered circuit matches the reviewed hardware, ignoring build-only `_st` metadata.

- `circuit-source-v0.1.32.zip`: only board source and build/fabrication dependencies; no simulation or solver files. Run `npm install` and `npm run fabricate` to regenerate output.
- `gerbers-v0.1.32.zip`: all 15 freshly regenerated Gerber/drill files.
- `checkpoint.json`: exact archive/source/fabrication hashes, hardware provenance and known limitations. The tscircuit CLI incremented package metadata from 0.1.31 to 0.1.32; board source geometry did not change.

Selected order intent: six layers, 1.2 mm, FR-4 TG135, **ENIG**. The user selected ENIG after the earlier audit identified the OSP/fine-BGA conflict. This resolves that finish selection issue.

**Stored for fabrication review, not approved for ordering.** Current via-hole-to-foreign-copper clearances reach 0.15 mm, while JLCPCB publishes a 0.20 mm minimum for the affected categories. No board-specific exception has been verified. Actual manufacturer stackup must also be reconciled with the impedance/timing model. Simulations do not prove boot or display output.

**Assembly files require updating.** The repository's older `fab/bom.csv` and `fab/cpl.csv` omit the HDMI additions; they must not be used to order this revision. They are excluded from these archives and the published circuit package. Generate a current BOM and verify supplier placement rotations before ordering assembly.

The original review and simulation history remains in GitHub under `research/hdmi-eco/`; it is excluded from tscircuit. No order has been placed and no 0.20 mm rerouting has started.

## Prebuilt distribution follow-up: v0.1.33

Republished with `tsci push index.tsx --include-dist` at the user's request. The registry accepted the archive but the CLI timed out; its fallback encountered existing-file conflicts. The registry also discards `dist/circuit.json` during archive upload. The already-built circuit was therefore uploaded compressed at the supported `dist/index/circuit.json` path, and `ready_to_build` was set to false to avoid an automatic cloud rebuild.

All **16** remote distribution files (compiled circuit plus 15 fabrication files) were fetched directly and verified byte-for-byte against local output. The compiled circuit contains the same 24,360 elements. No routing changed. `dist-publication-v0.1.33.json` records the artifact hashes and verified release setting. The existing v0.1.32 source/fabrication archives remain the geometry checkpoint; v0.1.33 changes publication metadata and adds prebuilt distribution only.

## Publication status repaired on the same v0.1.33 release

The first automatic cloud job failed because the installed core package could not resolve `@tscircuit/schematic-trace-solver`. The original include-dist upload alone did not provide a successful publication job.

The published configuration now uses the supported `buildCommand` override to stage the existing compiled `index.circuit.json` and Gerber files into `dist`. This does not run the PCB renderer, autorouter or any simulation. The exact publication-only configuration is saved as `tscircuit-publication.config.json`; it belongs with the prebuilt package containing `index.circuit.json`, not a source-only checkout lacking that ignored artifact.

Retried publication on release `4157aae3-3aa2-44a5-8474-fe9cee10de4c`: build `0efca123-4f01-44c0-a068-2d09b12270e9` completed successfully, exit code 0, uploading all 16 output files. `publication-retry-success.json` retains the completion evidence. Earlier failed build history is retained; the latest build has no error. Manufacturing readiness is unchanged.
