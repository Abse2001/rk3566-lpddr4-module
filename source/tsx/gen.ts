// Writes board-data/ (repo root): the published board (index.circuit.json) as data for index.tsx, so tscircuit
// builds the same board from TSX. Nothing is rerouted: every trace point, via and plane outline is copied as is.
//   ports:  each pad's net (one <trace> to net.X per pad)
//   traces: routed copper, one <pcbtrace> per run, with its net
//   vias:   routed vias with their nets
//   pours:  planes; holes joined to the outline by zero-width cuts (keyholes), since <copperpour> takes one outline
// Usage: bun source/tsx/gen.ts
const R = import.meta.dir + "/../.."
const cj: any[] = await Bun.file(R + "/source/tsx/board-0.1.30.circuit.json").json()
type Pt = { x: number; y: number }
const by = (t: string) => cj.filter((e) => e.type === t)
const netName = new Map(by("source_net").map((e) => [e.source_net_id, e.name]))
const traceNet = new Map(by("source_trace").map((e) => [e.source_trace_id, netName.get(e.connected_source_net_ids[0])]))
const compName = new Map(by("source_component").map((e) => [e.source_component_id, e.name]))
const ports: { sel: string; net: string }[] = []
const portNet = new Map<string, string>()
for (const t of by("source_trace")) for (const p of t.connected_source_port_ids) portNet.set(p, traceNet.get(t.source_trace_id)!)
for (const sp of by("source_port")) { const net = portNet.get(sp.source_port_id); if (net) ports.push({ sel: `.${compName.get(sp.source_component_id)} > .${sp.name}`, net }) }
// tscircuit numbers the source traces of the <trace> elements in order (source_trace_0 = ports[0]): a routed trace
// points at the first one of its net, so it carries its net (source/tsx/compare.py checks the rendered nets)
const firstPort = new Map<string, number>(); ports.forEach((p, i) => { if (!firstPort.has(p.net)) firstPort.set(p.net, i) })
const traces = by("pcb_trace").map((t) => { const net = traceNet.get(t.source_trace_id)!; return { net, st: firstPort.has(net) ? `source_trace_${firstPort.get(net)}` : undefined, route: t.route } })
const noPort = [...new Set(traces.filter((t) => !t.st).map((t) => t.net))]; if (noPort.length) console.log("nets with copper but no pad:", noPort)
const vias = by("pcb_via").filter((v) => String(v.pcb_via_id).startsWith("r_via_")).map((v) => ({ x: v.x, y: v.y, d: v.outer_diameter, hole: v.hole_diameter, net: traceNet.get(v.source_trace_id) ?? netName.get(v.source_net_id), layers: v.layers }))
// ---- keyholes (same method as the AM3354 module's gen.ts) ----
const near = (a: Pt, b: Pt, t = 1e-9) => Math.hypot(a.x - b.x, a.y - b.y) <= t
const signedArea = (r: Pt[]) => { let a = 0; for (let i = 0; i < r.length; i++) { const p = r[i], q = r[(i + 1) % r.length]; a += p.x * q.y - q.x * p.y } return a / 2 }
const orient = (r: Pt[], ccw: boolean) => (signedArea(r) > 0) === ccw ? [...r] : [...r].reverse()
const cross = (o: Pt, a: Pt, b: Pt) => (a.x - o.x) * (b.y - o.y) - (a.y - o.y) * (b.x - o.x)
const crosses = (a: Pt, b: Pt, c: Pt, d: Pt) => { if (near(a, c) || near(a, d) || near(b, c) || near(b, d)) return false
  const d1 = cross(c, d, a), d2 = cross(c, d, b), d3 = cross(a, b, c), d4 = cross(a, b, d)
  return ((d1 > 0) !== (d2 > 0)) && ((d3 > 0) !== (d4 > 0)) && d1 !== 0 && d2 !== 0 && d3 !== 0 && d4 !== 0 }
const segDist = (p: Pt, a: Pt, b: Pt) => { const dx = b.x - a.x, dy = b.y - a.y, L = dx * dx + dy * dy, t = L ? Math.max(0, Math.min(1, ((p.x - a.x) * dx + (p.y - a.y) * dy) / L)) : 0; return Math.hypot(a.x + t * dx - p.x, a.y + t * dy - p.y) }
const cutVias: Pt[] = by("pcb_via").map((v) => ({ x: v.x, y: v.y }))
function keyhole(outer: Pt[], holes: Pt[][]): Pt[] {
  let ring = orient(outer, true)
  const rest = holes.map((h) => orient(h, false)).sort((a, b) => Math.max(...b.map((p) => p.x)) - Math.max(...a.map((p) => p.x)))
  while (rest.length) { const hole = rest.shift()!
    const m = hole.reduce((best, p, i) => (p.x > hole[best].x ? i : best), 0), M = hole[m]
    const edges: [Pt, Pt][] = []
    for (const r of [ring, hole, ...rest]) for (let i = 0; i < r.length; i++) edges.push([r[i], r[(i + 1) % r.length]])
    const order = ring.map((p, i) => ({ i, d: Math.hypot(p.x - M.x, p.y - M.y) })).sort((a, b) => a.d - b.d)
    const pick = order.find(({ i }) => !edges.some(([a, b]) => crosses(M, ring[i], a, b)) && !cutVias.some((v) => segDist(v, M, ring[i]) < 0.1))
      ?? order.find(({ i }) => !edges.some(([a, b]) => crosses(M, ring[i], a, b)))
    if (!pick) throw new Error("keyhole: no visible vertex for a hole")
    const P = ring[pick.i], loop = [...hole.slice(m), ...hole.slice(0, m), M]
    ring = [...ring.slice(0, pick.i + 1), ...loop, P, ...ring.slice(pick.i + 1)] }
  return ring }
const pours = by("pcb_copper_pour").map((p) => ({ layer: p.layer, net: netName.get(p.source_net_id), outline: keyhole(p.brep_shape.outer_ring.vertices, (p.brep_shape.inner_rings ?? []).map((r: any) => r.vertices)) }))
const missing = [...traces, ...vias, ...pours].filter((e: any) => !e.net).length
// Split into files of at most ~400 kB, put back together in order by board-data/index.ts. Each piece is a .ts
// module holding the data as one JSON string: TypeScript then sees a string, not a 3 MB literal type, which kept
// the tscircuit cloud build (bundle + type declarations) at ~10 GB of memory and made it fail.
const { rmSync, mkdirSync } = await import("node:fs")
const BD = R + "/board-data"; rmSync(BD, { recursive: true, force: true }); mkdirSync(BD)
const parts: Record<string, string[]> = { ports: [], traces: [], vias: [], pours: [] }
for (const [key, arr] of Object.entries({ ports, traces, vias, pours }) as [string, any[]][]) {
  let chunk: any[] = [], size = 0
  const flush = async () => { if (!chunk.length) return; const f = `${key}-${parts[key].length}`; parts[key].push(f); await Bun.write(`${BD}/${f}.ts`, `// Generated by source/tsx/gen.ts\nexport default JSON.parse(${JSON.stringify(JSON.stringify(chunk))}) as any[]\n`); chunk = []; size = 0 }
  for (const x of arr) { const n = JSON.stringify(x).length; if (size + n > 400_000) await flush(); chunk.push(x); size += n }
  await flush()
}
const all = Object.values(parts).flat()
await Bun.write(BD + "/index.ts", "// Generated by source/tsx/gen.ts: the routed board as data, in pieces.\n" +
  all.map((f) => `import ${f.replace("-", "_")} from "./${f}"`).join("\n") + "\n" +
  Object.entries(parts).map(([k, fs]) => `export const ${k}: any[] = [${fs.map((f) => `...(${f.replace("-", "_")} as any[])`).join(", ")}]`).join("\n") + "\n" +
  "export default { ports, traces, vias, pours }\n")
console.log("board-data files:", all.length)
console.log(`ports ${ports.length}, traces ${traces.length}, vias ${vias.length}, pours ${pours.length}; copper without a net: ${missing}`)
