// bun mid-probe.ts <input> <options> <fanU1.json> <fanU2.json> <out.json> [maxIters]
// Planned fanout test: escapes from the capacity plan are frozen as each net's own copper; the router only
// joins the two escape ends of every net (middle segment), then the whole result is spec-checked.
import { readFileSync, writeFileSync } from "node:fs"
import { NegotiatedRouteSolver } from "./lib/negotiated-route-solver"
import { negotiatedLanePasses } from "./lib/negotiated-lane-router"
import { drawnCopperIssues } from "./lib/negotiated-route-checks"
import { readSample } from "/home/user/bus-lanes-solver/scripts/negotiated/read-sample"
const [inputPath, optionsPath, fa, fb, out, iters] = process.argv.slice(2)
const base = JSON.parse(readFileSync(optionsPath, "utf8")), spacing = process.env.SPACING === "0" ? null : base.busLanes?.ddrSpacing
const options = { ...base, matchedEngines: ["negotiated"], lanes: { ...base.lanes, router: { ...base.lanes?.router, ...(spacing ? { ddrSpacing: { withinBus: spacing.withinBus, pairToOthers: spacing.pairToOthers, breakoutMarginMm: spacing.breakoutMarginMm } } : {}) } } }
const solver = new NegotiatedRouteSolver(readSample(inputPath), options)
const find = (): any => { const seen = new Set<unknown>(); let f: any = null
  const w = (o: any, d: number) => { if (f || !o || typeof o !== "object" || seen.has(o) || d > 4) return; seen.add(o)
    if (Array.isArray(o.done) && typeof o.stageIndex === "number") { f = o; return } for (const k of Object.keys(o)) if (k !== "input" && k !== "srj") w(o[k], d + 1) }
  w(solver, 0); return f }
let ls: any = null
while (!(ls = find())) solver.step()
const T = ls.transposed
const tp = (p: any) => (T ? { ...p, x: p.y, y: p.x } : p)
const only = process.env.ONLY?.split(",")
const fans: any[] = [...JSON.parse(readFileSync(fa, "utf8")), ...JSON.parse(readFileSync(fb, "utf8"))].filter((f) => f.connection_name && (!only || only.includes(f.connection_name)))
const byNet = new Map<string, any[]>()
for (const f of fans) byNet.set(f.connection_name, [...(byNet.get(f.connection_name) ?? []), f])
const pre = fans.map((f) => ({ type: "pcb_trace", pcb_trace_id: f.pcb_trace_id, connection_name: f.connection_name, route: f.route.map(tp) }))
const conns = ls.working.connections.flatMap((c: any) => {
  const fs = byNet.get(c.name) ?? []
  if (!fs.length) return []
  // a planned end replaces the terminal it starts from; the other end stays the package ball
  const near = (p: any, f: any) => { const s0 = tp(f.route[0]); return Math.hypot(s0.x - p.x, s0.y - p.y) < 0.05 }
  return [{ ...c, pointsToConnect: c.pointsToConnect.map((p: any) => { const f = fs.find((g) => near(p, g)); if (!f) return p; const e = tp(f.exit); return { x: e.x, y: e.y, layer: e.layer } }) }]
})
const viasOf = new Map([...byNet].map(([n, fs]) => [n, fs.reduce((s, f) => s + f.vias, 0)]))
console.log("nets with both escapes", conns.length, "of", ls.working.connections.filter((c: any) => c.pointsToConnect.length === 2).length,
  "escape vias", JSON.stringify([...viasOf.values()].reduce((m: any, v) => ((m[v] = (m[v] ?? 0) + 1), m), {})))
const names = new Set(conns.map((c: any) => c.name))
const esrj = { ...ls.working, connections: conns,
  buses: (ls.working.buses ?? []).map((b: any) => ({ ...b, connectionNames: b.connectionNames.filter((n: string) => names.has(n)) })),
  differentialPairs: [] }
const t1 = performance.now()
const gen = negotiatedLanePasses(esrj, { ...ls.routerOptions, territories: [], seed: 0, maxIters: +(iters ?? 300), exactViasByBus: {}, maxViasPerSignal: 2, ...(process.env.PLAN ? { planLayerByNet: JSON.parse(readFileSync(process.env.PLAN, "utf8")) } : {}),
  preloadedTraces: [...(ls.working.traces ?? []), ...pre], onlyNets: conns.map((c: any) => c.name) } as any)
let r = gen.next(); let passes = 0
while (!r.done) { r = gen.next(); passes++ }
const res: any = r.value
console.log("middle routing solved", res.solved, "passes", passes, "secs", ((performance.now() - t1) / 1000).toFixed(0), "stuck", (res.stuck ?? []).length, (res.stuck ?? []).slice(0, 12).join(","))
const traces = res.solved ? res.traces : res.partial ?? []
const un = (t: any) => (T ? { ...t, route: t.route.map((p: any) => ({ ...p, x: p.y, y: p.x })) } : t)
const all = [...traces.map(un), ...fans.map((f) => ({ type: "pcb_trace", pcb_trace_id: f.pcb_trace_id, connection_name: f.connection_name, route: f.route }))]
const issues = drawnCopperIssues(ls.input, all) as any[]
console.log("spec check issues", issues.length, issues.slice(0, 5).map((i: any) => i.message).join(" | "))
writeFileSync(out, JSON.stringify({ traces: traces.map(un), fans, solved: res.solved, issues: issues.slice(0, 200) }))
