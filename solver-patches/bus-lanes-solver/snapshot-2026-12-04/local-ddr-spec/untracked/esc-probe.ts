// bun esc-probe.ts <input> <options.json> <out.json> net1,net2: the escapes reserved for those nets
import { readFileSync, writeFileSync } from "node:fs"
import { NegotiatedRouteSolver } from "./lib/negotiated-route-solver"
import { readSample } from "/home/user/bus-lanes-solver/scripts/negotiated/read-sample"
const [inputPath, optionsPath, out, names] = process.argv.slice(2)
const base = JSON.parse(readFileSync(optionsPath, "utf8"))
const spacing = base.busLanes?.ddrSpacing
const options = { ...base, matchedEngines: ["negotiated"], lanes: { ...base.lanes, router: { ...base.lanes?.router, ...(spacing ? { ddrSpacing: { withinBus: spacing.withinBus, pairToOthers: spacing.pairToOthers, breakoutMarginMm: spacing.breakoutMarginMm } } : {}), ...(base.returnPath ? { returnPath: { references: base.returnPath.references, stitchingViaMm: base.returnPath.stitchingViaMm, stitchingViaMmByNet: base.returnPath.stitchingViaMmByNet, capReachMm: base.returnPath.capReachMm, signalViasPerCap: base.returnPath.signalViasPerCap } } : {}) } } }
const solver = new NegotiatedRouteSolver(readSample(inputPath), options)
const find = (): any => { const seen = new Set<unknown>(); let f: any = null
  const w = (o: any, d: number) => { if (f || !o || typeof o !== "object" || seen.has(o) || d > 4) return; seen.add(o)
    if (Array.isArray(o.done) && typeof o.stageIndex === "number") { f = o; return } for (const k of Object.keys(o)) if (k !== "input" && k !== "srj") w(o[k], d + 1) }
  w(solver, 0); return f }
let ls: any = null
while (!(ls = find())) solver.step()
const lone = ls.routeAlone(names.split(","))
const stubs = lone.flatMap((t: any) => ls.escapeStubs(t))
const un = (t: any) => ls.transposed ? { ...t, route: t.route.map((p: any) => ({ ...p, x: p.y, y: p.x })) } : t
writeFileSync(out, JSON.stringify({ transposed: ls.transposed, lone: lone.map(un), stubs: stubs.map(un), boxes: ls.fieldBoxes }))
console.log("lone", lone.length, "stubs", stubs.map((t: any) => `${t.pcb_trace_id}: ${t.route.length} pts ${[...new Set(t.route.map((p: any) => p.layer).filter(Boolean))]}`).join("; "), "boxes", JSON.stringify(ls.fieldBoxes))
