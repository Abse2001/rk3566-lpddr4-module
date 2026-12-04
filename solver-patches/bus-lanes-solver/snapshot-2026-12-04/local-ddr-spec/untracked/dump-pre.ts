// bun dump-pre.ts <input> <options> <out.json>: the copper placed before the DDR lane stage, in board frame
import { readFileSync, writeFileSync } from "node:fs"
import { NegotiatedRouteSolver } from "./lib/negotiated-route-solver"
import { readSample } from "/home/user/bus-lanes-solver/scripts/negotiated/read-sample"
const [inputPath, optionsPath, out] = process.argv.slice(2)
const base = JSON.parse(readFileSync(optionsPath, "utf8")), spacing = base.busLanes?.ddrSpacing
const options = { ...base, matchedEngines: ["negotiated"], lanes: { ...base.lanes, router: { ...base.lanes?.router, ...(spacing ? { ddrSpacing: { withinBus: spacing.withinBus, pairToOthers: spacing.pairToOthers, breakoutMarginMm: spacing.breakoutMarginMm } } : {}) } } }
const solver = new NegotiatedRouteSolver(readSample(inputPath), options)
const find = (): any => { const seen = new Set<unknown>(); let f: any = null
  const w = (o: any, d: number) => { if (f || !o || typeof o !== "object" || seen.has(o) || d > 4) return; seen.add(o)
    if (Array.isArray(o.done) && typeof o.stageIndex === "number") { f = o; return } for (const k of Object.keys(o)) if (k !== "input" && k !== "srj") w(o[k], d + 1) }
  w(solver, 0); return f }
let ls: any = null
while (!(ls = find())) solver.step()
const un = (t: any) => (ls.transposed ? { ...t, route: t.route.map((p: any) => ({ ...p, x: p.y, y: p.x })) } : t)
const tr = (ls.working.traces ?? []).map(un)
writeFileSync(out, JSON.stringify(tr))
const kinds: any = {}
for (const t of tr) for (const p of t.route) kinds[p.route_type + ":" + (p.layer ?? p.from_layer ?? "")] = (kinds[p.route_type + ":" + (p.layer ?? p.from_layer ?? "")] ?? 0) + 1
console.log(tr.length, "traces", JSON.stringify(kinds), "nets", [...new Set(tr.map((t: any) => t.connection_name))].slice(0, 8).join(","))
