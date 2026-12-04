// bun fanout-probe.ts <input> <options> <out.json>: plan every single net's fanout (ball -> field edge) jointly
import { readFileSync, writeFileSync } from "node:fs"
import { NegotiatedRouteSolver } from "./lib/negotiated-route-solver"
import { negotiatedLanePasses } from "./lib/negotiated-lane-router"
import { drawnCopperIssues } from "./lib/negotiated-route-checks"
import { readSample } from "/home/user/bus-lanes-solver/scripts/negotiated/read-sample"
const [inputPath, optionsPath, out] = process.argv.slice(2)
const base = JSON.parse(readFileSync(optionsPath, "utf8")), spacing = base.busLanes?.ddrSpacing
const options = { ...base, matchedEngines: ["negotiated"], lanes: { ...base.lanes, router: { ...base.lanes?.router, ...(spacing ? { ddrSpacing: { withinBus: spacing.withinBus, pairToOthers: spacing.pairToOthers, breakoutMarginMm: spacing.breakoutMarginMm } } : {}), ...(base.returnPath ? { returnPath: { references: base.returnPath.references, stitchingViaMm: base.returnPath.stitchingViaMm, stitchingViaMmByNet: base.returnPath.stitchingViaMmByNet, capReachMm: base.returnPath.capReachMm, signalViasPerCap: base.returnPath.signalViasPerCap } } : {}) } } }
const solver = new NegotiatedRouteSolver(readSample(inputPath), options)
const find = (): any => { const seen = new Set<unknown>(); let f: any = null
  const w = (o: any, d: number) => { if (f || !o || typeof o !== "object" || seen.has(o) || d > 4) return; seen.add(o)
    if (Array.isArray(o.done) && typeof o.stageIndex === "number") { f = o; return } for (const k of Object.keys(o)) if (k !== "input" && k !== "srj") w(o[k], d + 1) }
  w(solver, 0); return f }
let ls: any = null
while (!(ls = find())) solver.step()
const t0 = performance.now()
ls.step() // territories: every net's lone route
const lone = ls.routerOptions.territories.flatMap((t: any) => t.routes)
const paired = new Set((ls.working.differentialPairs ?? []).flatMap((p: any) => p.connectionNames))
const singles = lone.filter((t: any) => !paired.has(t.connection_name))
const stubs = singles.flatMap((t: any) => ls.escapeStubs(t))
console.log("lone", lone.length, "singles", singles.length, "stubs", stubs.length, "secs", ((performance.now() - t0) / 1000).toFixed(0))
const end = (p: any) => ({ x: p.x, y: p.y, layer: p.layer ?? "top" })
const conns = stubs.map((s: any) => {
  const w = s.route.filter((p: any) => p.route_type === "wire")
  return { name: s.pcb_trace_id, pointsToConnect: [end(w[0]), end(w[w.length - 1])] }
})
const esrj = { ...ls.working, connections: conns, buses: [], differentialPairs: [] }
const t1 = performance.now()
const gen = negotiatedLanePasses(esrj, { ...ls.routerOptions, territories: [], seed: 0, maxIters: 300, preloadedTraces: [...(ls.working.traces ?? [])], onlyNets: conns.map((c: any) => c.name) } as any)
let r = gen.next(); let passes = 0
while (!r.done) { r = gen.next(); passes++ }
const res: any = r.value
console.log("escape routing solved", res.solved, "passes", passes, "secs", ((performance.now() - t1) / 1000).toFixed(0), "unreachable", (res.unreachable ?? []).length, "stuck", (res.stuck ?? []).slice(0, 10).join(","))
const traces = (res.solved ? res.traces : res.partial ?? [])
const un = (t: any) => ls.transposed ? { ...t, route: t.route.map((p: any) => ({ ...p, x: p.y, y: p.x })) } : t
const issues = drawnCopperIssues(ls.input, traces.map(un)) as any[]
console.log("spec check issues", issues.length, issues.slice(0, 4).map((i: any) => i.message).join(" | "))
writeFileSync(out, JSON.stringify({ stubs: stubs.map(un), traces: traces.map(un), solved: res.solved }))
