// bun repair.ts <input> <options> <routed.json> <out.json> NETS=a,b : rip up the named nets and route them again
// with every other trace of the routed board frozen.
import { readFileSync, writeFileSync } from "node:fs"
import { NegotiatedRouteSolver } from "./lib/negotiated-route-solver"
import { negotiatedLanePasses } from "./lib/negotiated-lane-router"
import { readSample } from "/home/user/bus-lanes-solver/scripts/negotiated/read-sample"
const [inputPath, optionsPath, routedPath, out] = process.argv.slice(2)
const nets = process.env.NETS!.split(",")
const base = JSON.parse(readFileSync(optionsPath, "utf8"))
const sp = base.busLanes?.ddrSpacing
const solver = new NegotiatedRouteSolver(readSample(inputPath), { ...base, matchedEngines: ["negotiated"], lanes: { ...base.lanes, router: { ...base.lanes?.router, ddrSpacing: { withinBus: sp.withinBus, pairToOthers: sp.pairToOthers, breakoutMarginMm: sp.breakoutMarginMm } } } })
const find = (): any => { const seen = new Set<unknown>(); let f: any = null
  const w = (o: any, d: number) => { if (f || !o || typeof o !== "object" || seen.has(o) || d > 4) return; seen.add(o)
    if (Array.isArray(o.done) && typeof o.stageIndex === "number") { f = o; return } for (const k of Object.keys(o)) if (k !== "input" && k !== "srj") w(o[k], d + 1) }
  w(solver, 0); return f }
let ls: any = null
while (!(ls = find())) solver.step()
const T = ls.transposed
const tp = (t: any) => (T ? { ...t, route: t.route.map((p: any) => ({ ...p, x: p.y, y: p.x })) } : t)
const routed = JSON.parse(readFileSync(routedPath, "utf8"))
const extra = process.env.EXTRA ? JSON.parse(readFileSync(process.env.EXTRA, 'utf8')) : []
const keep = [...routed.traces.filter((t: any) => !nets.includes(t.connection_name)), ...extra]
const addc = process.env.CONN ? JSON.parse(readFileSync(process.env.CONN, 'utf8')).map((c: any) => (T ? { ...c, pointsToConnect: c.pointsToConnect.map((p: any) => ({ ...p, x: p.y, y: p.x })) } : c)) : []
const esrj = { ...ls.working, connections: [...ls.working.connections, ...addc], traces: [] }
console.log("ddrSpacing", JSON.stringify(ls.routerOptions.ddrSpacing))
const gen = negotiatedLanePasses(esrj, { ...ls.routerOptions, territories: [], seed: 0, maxIters: +(process.env.ITERS ?? 200), maxViasPerSignal: 2, preloadedTraces: keep.map(tp), onlyNets: [...nets, ...addc.map((c: any) => c.name)] } as any)
let r = gen.next(); while (!r.done) r = gen.next()
const res: any = r.value
console.log("solved", res.solved, "stuck", (res.stuck ?? []).join(","), "traces", res.traces?.length)
if (res.solved) writeFileSync(out, JSON.stringify({ ...routed, traces: [...keep, ...res.traces.filter((t: any) => nets.includes(t.connection_name) || addc.some((c: any) => c.name === t.connection_name)).map(tp)] }))
