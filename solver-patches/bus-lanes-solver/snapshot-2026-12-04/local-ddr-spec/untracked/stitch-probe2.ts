import { readFileSync } from "node:fs"
import { gunzipSync } from "node:zlib"
import { NegotiatedRouteSolver } from "./lib/negotiated-route-solver"
const R = "/home/user/bus-lanes-solver/tests/fixtures/rk3566-core"
const input = JSON.parse(gunzipSync(readFileSync(`${R}/input.srj.json.gz`)).toString())
const options = JSON.parse(readFileSync(`${R}/options.json`, "utf8"))
const solver: any = new NegotiatedRouteSolver(input, { ...options, matchedEngines: ["negotiated"], lanes: { ...options.lanes, router: { ...options.lanes?.router, returnPath: options.returnPath } } })
while (!solver.matchedLaneSolver && !solver.failed) solver.step()
const drops = solver.planeDropSolver.traces as any[]
const vias = drops.flatMap((t) => t.route.filter((p: any) => p.route_type === "via").map((p: any) => ({ x: p.x, y: p.y, net: t.connection_name, d: p.via_diameter })))
for (const [name, x, y] of [["Y10", 1.52, 19.4], ["Y3", 1.52, 13.8]] as const) {
  const near = vias.filter((v) => Math.hypot(v.x - x, v.y - y) < 1.3).map((v) => `${v.net}@(${v.x.toFixed(2)},${v.y.toFixed(2)}) ${Math.hypot(v.x - x, v.y - y).toFixed(2)}mm d${v.d}`)
  console.log(name, near)
}
console.log("stitches", solver.matchedLaneSolver.escapeStitches.length, "input.traces", (input.traces ?? []).length, "drops", drops.length)
const wiresNear = drops.flatMap((t) => t.route.slice(1).map((p: any, i: number) => [t.route[i], p]).filter(([a, b]: any) => a.route_type === "wire" && b.route_type === "wire" && Math.hypot(a.x - 1.52, a.y - 19.4) < 1.0).map(([a, b]: any) => `${t.connection_name} ${a.layer} (${a.x.toFixed(2)},${a.y.toFixed(2)})-(${b.x.toFixed(2)},${b.y.toFixed(2)}) w${b.width}`))
console.log(wiresNear)
{
  const r = 0.125, clr = 0.1
  for (const [name, cx, cy] of [["Y10", 1.52, 19.4], ["Y3", 1.52, 13.8]] as const) {
    const why: Record<string, number> = {}; let free = 0; const samples: string[] = []
    for (let y = cy - 0.76; y <= cy + 0.76; y += 0.05) for (let x = cx - 0.76; x <= cx + 0.76; x += 0.05) {
      const d0 = Math.hypot(x - cx, y - cy); if (d0 > 0.762 || d0 < 0.35) continue
      let block = ""
      for (const o of input.obstacles) { const dx = Math.max(Math.abs(x - o.center.x) - o.width / 2, 0), dy = Math.max(Math.abs(y - o.center.y) - o.height / 2, 0)
        if (Math.hypot(dx, dy) < r + clr) { block = `pad ${o.componentId} ${o.layers.join("+")} ${(o.connectedTo ?? []).find((c: string) => !c.includes(".")) ?? "-"}`; break } }
      if (!block) for (const v of vias) if (Math.hypot(v.x - x, v.y - y) < r + v.d / 2 + clr) { block = `via ${v.net}`; break }
      if (block) why[block] = (why[block] ?? 0) + 1; else { free++; if (samples.length < 4) samples.push(`(${x.toFixed(2)},${y.toFixed(2)})`) }
    }
    console.log(name, "free candidate spots (before reserved escapes and traces):", free, samples, JSON.stringify(Object.entries(why).sort((a, b) => b[1] - a[1]).slice(0, 12)))
  }
}
{
  const { stitchReservedSites } = await import("./lib/stitch-return-paths")
  const rules = options.returnPath
  const one = stitchReservedSites({ ...input, traces: [] }, drops as never, [{ x: 1.52, y: 19.4, from_layer: "top", to_layer: "bottom" }], rules)
  console.log("direct call for Y10:", JSON.stringify(one.map((t: any) => t.route[0])))
  const ms: any = solver.matchedLaneSolver
  console.log("rules seen by stage:", JSON.stringify(rules), "allowedLayers", input.allowedLayers)
}
