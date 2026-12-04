// bun run-grid.ts <input> <options.json> <out.routed.json>
import { readFileSync, writeFileSync } from "node:fs"
import { NegotiatedRouteSolver } from "./lib/negotiated-route-solver"
import { readSample } from "/home/user/bus-lanes-solver/scripts/negotiated/read-sample"
const [inputPath, optionsPath, out] = process.argv.slice(2)
const input = readSample(inputPath)
const base = JSON.parse(readFileSync(optionsPath, "utf8"))
const spacing = process.env.SPACING === "0" ? null : base.busLanes?.ddrSpacing
const options = { ...base, matchedEngines: ["negotiated"], lanes: { ...base.lanes, router: { ...base.lanes?.router, ...(spacing ? { ddrSpacing: { withinBus: spacing.withinBus, pairToOthers: spacing.pairToOthers, breakoutMarginMm: spacing.breakoutMarginMm } } : {}), ...(base.returnPath ? { returnPath: { references: base.returnPath.references, stitchingViaMm: process.env.STITCH !== '0' ? base.returnPath.stitchingViaMm : undefined, stitchingViaMmByNet: base.returnPath.stitchingViaMmByNet, capReachMm: base.returnPath.capReachMm, signalViasPerCap: base.returnPath.signalViasPerCap } } : {}) } } }
if (process.env.NETLOG) (options as any).nets = { ...(options as any).nets, onLog: (l: string) => /no path|from the terminal|FAILED/.test(l) && console.log("NET", l) }
const solver = new NegotiatedRouteSolver(input, options)
const t0 = performance.now(), limit = +(process.env.LIMIT ?? 1800)
// lane-stage log lines are printed as they appear
const shown = new Set<string>()
const report = () => {
  const seen = new Set<unknown>()
  const walk = (o: any, depth: number) => {
    if (!o || typeof o !== "object" || seen.has(o) || depth > 4) return
    seen.add(o)
    if (Array.isArray(o.log) && o.log.some((l: unknown) => typeof l === "string" && l.startsWith("stage")))
      for (const l of o.log) if (!shown.has(l) && (process.env.ALLLOG ? /^stage/ : /^stage( \d|-detail (defect|FAILED|\s+pair|.*moves off))/).test(l) || /stage-detail window/.test(l)) { shown.add(l); console.log(`[${Math.round((performance.now() - t0) / 1000)}s] LOG`, String(l).slice(0, 330)) }
    for (const k of Object.keys(o)) if (k !== "input" && k !== "srj") walk(o[k], depth + 1)
  }
  walk(solver, 0)
}
let lastReport = 0, steps = 0
// stage checkpoint (CKPT=file): finished stages of the lane solver are saved, and loaded on a restart
const ckpt = process.env.CKPT
const laneSolver = (): any => { const seen = new Set<unknown>(); let found: any = null
  const walk = (o: any, d: number) => { if (found || !o || typeof o !== "object" || seen.has(o) || d > 4) return; seen.add(o)
    if (Array.isArray(o.done) && typeof o.stageIndex === "number") { found = o; return }
    for (const k of Object.keys(o)) if (k !== "input" && k !== "srj") walk(o[k], d + 1) }
  walk(solver, 0); return found }
let lastLs: any = null, runs = 0, lastRes = 0, lastWish = 0
const loadFrom = process.env.CKPT_LOAD
let savedDone: any = null
let saved = -1, loaded = !loadFrom || !(await Bun.file(loadFrom).exists())
let lastStatus = 0, saidStitches = false
while (!solver.solved && !solver.failed && performance.now() - t0 < limit * 1000) {
  solver.step(); steps++
  if (process.env.STATUS && steps % 2000 === 0) { const now = Math.round((performance.now() - t0) / 1000); if (now - lastStatus >= +process.env.STATUS) { lastStatus = now; const chain: string[] = []; let a: any = solver; while (a) { chain.push(`${a.constructor.name}${a.iterations !== undefined ? '#' + a.iterations : ''}${a.progress !== undefined ? ' ' + (+a.progress).toFixed(3) : ''}`); a = a.activeSubSolver ?? (a === solver ? null : a.grid ?? a.mesh ?? a.router ?? null); if (chain.length > 8) break } console.log(`[${now}s] STATUS steps ${steps}:`, chain.join(" > "), "rss", Math.round(process.memoryUsage().rss / 1e6), "MB") } }
  const ls = laneSolver()
  if (process.env.DROP_DUMP && !(globalThis as any).__drops && (solver as any).matchedLaneSolver && (solver as any).planeDropSolver) { (globalThis as any).__drops = true; writeFileSync(process.env.DROP_DUMP, JSON.stringify((solver as any).planeDropSolver.traces ?? [])); console.log("DROPS dumped", ((solver as any).planeDropSolver.traces ?? []).length) }
  if (!saidStitches && (solver as any).matchedLaneSolver) { saidStitches = true; const e = (solver as any).matchedLaneSolver.escapeStitches ?? []; console.log(`ESCAPE STITCHES ${e.length}:`, e.map((t: any) => `(${t.route[0].x.toFixed(2)}, ${t.route[0].y.toFixed(2)})`).join(' ')) }
  // a rerun of the lane stage (after a route reservation) checkpoints to CKPT.<n>
  if (ls && ls !== lastLs) { if (lastLs) { runs++; saved = -1 } lastLs = ls }
  const ckFile = runs ? `${ckpt}.${runs}` : ckpt
  if (ls && !loaded && ls.stageIndex === 0 && (process.env.CKPT_LOAD || !ls.routing)) { const c = JSON.parse(readFileSync(process.env.CKPT_LOAD ?? ckpt!, "utf8")); ls.routing = null; ls.attempt = 0; ls.done = c.done; if (c.states) ls.states = c.states; if (c.stageNets && c.stageNets.length !== ls.stages.length) { const base = ls.stages; ls.stages = c.stageNets.map((names: string[], k: number) => ({ ...(base[Math.min(k, base.length - 1)]), connectionNames: [...names] })); ls.splitDone = c.stageNets.map(() => true) } else c.done.forEach((traces: any[], k: number) => { const names = new Set(traces.map((t: any) => t.connection_name).filter(Boolean)); ls.stages.forEach((st: any, j: number) => { if (j !== k) st.connectionNames = st.connectionNames.filter((n: string) => !names.has(n)) }); for (const n of names) if (!ls.stages[k].connectionNames.includes(n) && ls.stages.some((st: any) => st.connectionNames)) ls.stages[k].connectionNames.push(n) }); console.log('CKPT stages', ls.stages.map((st: any) => st.connectionNames.length).join('/')); ls.stageIndex = c.done.length; loaded = true; if (process.env.CKPT_ESC) { const e = JSON.parse(readFileSync(process.env.CKPT_ESC, "utf8")); for (const t of e.stubs) { const w = ls.transposed ? { ...t, route: t.route.map((p: any) => ({ ...p, x: p.y, y: p.x })) } : t; ls.escapes.set(w.connection_name, [...(ls.escapes.get(w.connection_name) ?? []), w]); ls.escapeTried.add(w.connection_name) } console.log("CKPT escapes", e.stubs.length) } if (process.env.CKPT_WINDOWS) { Object.assign(ls.windows, JSON.parse(process.env.CKPT_WINDOWS)); console.log("CKPT windows", process.env.CKPT_WINDOWS) } if (process.env.CKPT_ATTEMPT) { ls.attempt = +process.env.CKPT_ATTEMPT; ls.warmTried[ls.stageIndex] = true } console.log("CKPT loaded", c.done.length, "stages") }
  if (ls && ckpt && ls.stageIndex > 0 && ls.done.length >= ls.stageIndex && savedDone !== ls.done[ls.stageIndex - 1]) { savedDone = ls.done[ls.stageIndex - 1]; saved = ls.stageIndex; writeFileSync(ckFile!, JSON.stringify({ done: ls.done.slice(0, ls.stageIndex), states: ls.states, stageNets: ls.stages.map((st: any) => st.connectionNames) })) }
  if ((solver as any).wishRound !== lastWish) { lastWish = (solver as any).wishRound; console.log(`[${Math.round((performance.now() - t0) / 1000)}s] NEGOTIATION ROUND ${lastWish}: ${(solver as any).wishRoutes.length} wanted paths of ${new Set((solver as any).wishRoutes.map((t: any) => t.connection_name)).size} nets, priced ${(solver as any).wishCost?.()} per mm`) }
  if ((solver as any).reservedRoutes?.length !== lastRes) { lastRes = (solver as any).reservedRoutes.length; console.log(`[${Math.round((performance.now() - t0) / 1000)}s] RESERVED`, (solver as any).reservedRoutes.map((t: any) => `${t.connection_name}: ${t.route.length} pts, ${t.route.filter((p: any) => p.route_type === "via").length} vias, layers ${[...new Set(t.route.map((p: any) => p.layer).filter(Boolean))].join("/")}`).join("; ")) }
  if (performance.now() - lastReport > 15000) { lastReport = performance.now(); report() }
}
report()
console.log("STEPS", steps); console.log("RESULT", solver.solved, solver.failed, String(solver.error ?? "").slice(0, 3000), "secs", Math.round((performance.now() - t0) / 1000))
if (solver.solved) writeFileSync(out, JSON.stringify(solver.getOutput()))
else try { writeFileSync(out + ".partial", JSON.stringify(solver.getOutput())) } catch {}
// NETLOG=1: on failure, print the log of every ordinary-net stage
if (process.env.NETLOG && solver.failed) { const seen = new Set<unknown>()
  const walk = (o: any, d: number) => { if (!o || typeof o !== "object" || seen.has(o) || d > 5) return; seen.add(o)
    if (o.constructor?.name?.includes("Net") && Array.isArray(o.log)) for (const l of o.log.slice(-60)) console.log("NETLOG", o.constructor.name, String(l).slice(0, 300))
    for (const k of Object.keys(o)) if (k !== "input" && k !== "srj") walk(o[k], d + 1) }
  walk(solver, 0) }
