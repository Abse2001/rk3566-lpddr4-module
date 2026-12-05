# Local solver changes

These patches against [tscircuit/bus-lanes-solver](https://github.com/tscircuit/bus-lanes-solver) are recorded here
because they are not yet in that repository. Base: branch `feat/negotiated-lane-solver` at `4cd438f`.

```bash
git -C bus-lanes-solver checkout -b feat/delay-aware-pair-matching 4cd438f
git -C bus-lanes-solver am ../rk3566-module/solver-patches/bus-lanes-solver/*.patch
```

What they change in the negotiated-lane DDR router:

1. **Delay-aware lengths.** `layerZ`, `layerDelay` and `viaDelayFactor` make pair trims and bus windows match
   in time. Each via counts its barrel and each layer its delay per mm. Without them, a pair whose rear member
   dives under its partner's ball matched in plane length while being 50–63 ps apart on the RK3566.
2. **Symmetric vias.** A pair whose members carry unequal via counts moves off its terminal layer, so each
   member changes layer once at each end.
3. **Tuned by the copper produced.** A pair counts as tuned only by the lengths its trims achieve. The log
   prints each pair's emitted skew next to the model's.
4. **Tuning zone.** Only package pads (`componentId`) bound the tuning zone, so reserved escape stubs of other
   CPU balls can be passed in as obstacles.

The RK3566 runner (`source/route/run-lane.ts`) passes the JLC06121H-1080A (1.2 mm) stackup:
`layerZ`, `layerDelay` (inner3 1.19; 1.16 on the 1.6 mm stackup the DDR block was routed on) and `viaDelayFactor` 1.2.

## Solver state behind the in-spec LPDDR4 block

The in-spec block in `source/route/ddr.lane.routed.json` (branch `ddr-in-spec`) was solved with a later working state of the
solver that is not a patch series yet. The files are recorded whole in `bus-lanes-solver/in-spec-ddr/` (copies; they
replace the files of the same name in the solver's `lib/`, the two scripts are stand-alone):

- `lib/negotiated-lane-router.ts`, `lib/negotiated-lane-solver.ts`, `lib/negotiated-net-router.ts`
- `scripts/repair.ts`, `scripts/capacity.py`

What they add (short list; the code is the reference):

1. In-pad power vias centred.
2. Cross-layer pricing of later groups' lone paths (`laterLoneCost` / `laterLoneCrossLayers`).
3. Frozen-copper spacing symmetric at the breakout boundary.
4. Rip-up-and-reroute repair script (`scripts/repair.ts`): rips up the named nets and routes them again with every
   other trace of the routed board frozen.
5. Escape-capacity ILP (`scripts/capacity.py`): how many DDR balls can leave a BGA field at once on the signal layers.

## Full solver snapshot (2026-12-04)

`bus-lanes-solver/snapshot-2026-12-04/` holds both local solver branches in full, as patch sets that rebuild them
exactly (commits, uncommitted work, untracked scripts): `local-ddr-spec` (the grid DDR router behind the in-spec
RK3566 block, including later work than `in-spec-ddr/`) and `feat-hypergraph-ddr` (`NegotiatedRouteSolver` and the
fixture builders, including the AM3354 core builder). Its README says how to rebuild each one.

