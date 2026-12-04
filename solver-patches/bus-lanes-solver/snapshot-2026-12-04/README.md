# Solver snapshot (2026-12-04)

The DDR routing for both modules was done with local branches of
[tscircuit/bus-lanes-solver](https://github.com/tscircuit/bus-lanes-solver) that are not upstream. They are kept here
as patch sets so nobody has to push to tscircuit's repository. Each folder rebuilds one branch exactly (checked by
re-applying it and diffing against the working copy):

| Folder | Branch | Upstream base | What it is |
|---|---|---|---|
| `local-ddr-spec/` | `local-ddr-spec` (27 commits + uncommitted work) | `69e2159` (v0.0.65) | The grid (A*) negotiated DDR router used for the in-spec RK3566 LPDDR4 block: delay-aware length matching, at most two vias per signal, equal vias on pair members, spacing classes (3W in a bus, 4W to others, 2 mm breakout margin), frozen-copper spacing, return-path stitching, rip-up-and-reroute repair (`repair.ts`), escape capacity ILP. |
| `feat-hypergraph-ddr/` | `feat/hypergraph-ddr` (17 commits + uncommitted work) | `43e32af` (v0.0.69) | `NegotiatedRouteSolver` and the fixture builders, including `scripts/negotiated/build-am3354-core.ts`, which builds the AM3354 DDR problem from the module plan (the AM3354 DDR core was routed with this branch). |

Rebuild a branch:

```bash
git clone https://github.com/tscircuit/bus-lanes-solver && cd bus-lanes-solver
git checkout -b local-ddr-spec 69e2159            # base from BASE.txt
git am ../solver/local-ddr-spec/commits/*.patch   # path to this folder
git apply --binary ../solver/local-ddr-spec/uncommitted.diff
cp -r ../solver/local-ddr-spec/untracked/. .      # probe and runner scripts
bun install
```

Files over 3 MB that were untracked (run outputs) are not included.
