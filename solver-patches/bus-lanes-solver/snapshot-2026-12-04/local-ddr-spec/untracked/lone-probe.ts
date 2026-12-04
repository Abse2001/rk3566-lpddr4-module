// bun lone-probe.ts <input> <options> <esc.json> net: the net's lone length with and without the escapes
import { readFileSync } from "node:fs"
import { NegotiatedRouteSolver } from "./lib/negotiated-route-solver"
import { readSample } from "/home/user/bus-lanes-solver/scripts/negotiated/read-sample"
const [inputPath, optionsPath, escPath, net] = process.argv.slice(2)
const base = JSON.parse(readFileSync(optionsPath, "utf8")), spacing = base.busLanes?.ddrSpacing
const options = { ...base, matchedEngines: ["negotiated"], lanes: { ...base.lanes, router: { ...base.lanes?.router, ...(spacing ? { ddrSpacing: { withinBus: spacing.withinBus, pairToOthers: spacing.pairToOthers, breakoutMarginMm: spacing.breakoutMarginMm } } : {}), ...(base.returnPath ? { returnPath: { references: base.returnPath.references, stitchingViaMm: base.returnPath.stitchingViaMm, stitchingViaMmByNet: base.returnPath.stitchingViaMmByNet, capReachMm: base.returnPath.capReachMm, signalViasPerCap: base.returnPath.signalViasPerCap } } : {}) } } }
const solver = new NegotiatedRouteSolver(readSample(inputPath), options)
const find = (): any => { const seen = new Set<unknown>(); let f: any = null
  const w = (o: any, d: number) => { if (f || !o || typeof o !== "object" || seen.has(o) || d > 4) return; seen.add(o)
    if (Array.isArray(o.done) && typeof o.stageIndex === "number") { f = o; return } for (const k of Object.keys(o)) if (k !== "input" && k !== "srj") w(o[k], d + 1) }
  w(solver, 0); return f }
let ls: any = null
while (!(ls = find())) solver.step()
const e = JSON.parse(readFileSync(escPath, "utf8"))
const tr = (t: any) => ls.transposed ? { ...t, route: t.route.map((p: any) => ({ ...p, x: p.y, y: p.x })) } : t
const len = (t: any) => { let s = 0; const r = t.route; for (let k = 1; k < r.length; k++) if (r[k].route_type === "wire" && r[k - 1].route_type === "wire" && r[k].layer === r[k - 1].layer) s += Math.hypot(r[k].x - r[k - 1].x, r[k].y - r[k - 1].y); return s }
const pre = [...(ls.working.traces ?? [])]
for (const [label, extra] of [["without", []], ["with escapes", e.stubs.map(tr)]] as const) {
  const got = ls.routeAlone([net], { preloadedTraces: [...pre, ...extra] })
  console.log(net, label, got.map((t: any) => len(t).toFixed(2)).join(","))
}
