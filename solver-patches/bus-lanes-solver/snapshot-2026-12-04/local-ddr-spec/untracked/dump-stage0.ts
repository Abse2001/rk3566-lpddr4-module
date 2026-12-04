import { readFileSync, writeFileSync } from "node:fs"
import { NegotiatedRouteSolver } from "./lib/negotiated-route-solver"
import { delayLength } from "./lib/negotiated-route-checks"
import { readSample } from "/home/user/bus-lanes-solver/scripts/negotiated/read-sample"
const [inputPath, optionsPath] = process.argv.slice(2)
const input = readSample(inputPath)
const base = JSON.parse(readFileSync(optionsPath, "utf8"))
const solver = new NegotiatedRouteSolver(input, { ...base, matchedEngines: ["negotiated"] })
let lane: any
const find = () => { const seen = new Set<unknown>(); const walk = (o: any, d: number) => { if (!o || typeof o !== "object" || seen.has(o) || d > 4) return; seen.add(o); if (Array.isArray(o.done) && typeof o.stageIndex === "number") lane = o; for (const k of Object.keys(o)) if (k !== "input" && k !== "srj") walk(o[k], d + 1) }; walk(solver, 0) }
const t0 = performance.now()
while (!solver.solved && !solver.failed && performance.now() - t0 < 200000) { solver.step(); find(); if (lane?.stageIndex >= 1) break }
const st = base.lanes.router
const LAYERS = ["top", "inner3", "bottom"]
for (const t of lane.done[0] as any[]) {
  if (!/CK/.test(t.connection_name ?? "")) continue
  let model = 0; const per: Record<string, number> = {}; const vias: string[] = []
  for (let i = 0; i < t.route.length; i++) { const a = t.route[i], b = t.route[i + 1]
    if (a.route_type === "via") { vias.push(`${a.from_layer}>${a.to_layer}`); model += Math.abs(st.layerZ[a.from_layer] - st.layerZ[a.to_layer]) * st.viaDelayFactor * Math.max(...Object.values(st.layerDelay) as number[]) }
    else if (b?.route_type === "wire" && a.layer === b.layer) { const d = Math.hypot(b.x - a.x, b.y - a.y); per[a.layer] = (per[a.layer] ?? 0) + d; model += d * (st.layerDelay[a.layer] ?? 1) } }
  console.log(t.connection_name, t.pcb_trace_id, "router-frozen", model.toFixed(3), "checker", delayLength(t, st).toFixed(3), JSON.stringify(per), vias.join(","), "types", [...new Set(t.route.map((p: any) => p.route_type))].join("/"))
}
