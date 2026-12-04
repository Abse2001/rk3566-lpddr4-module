// Adds decoupling capacitors to a board so that every DDR layer change whose reference plane changes
// net has one within reach (ReturnPathRules: capReachMm, signalViasPerCap). A board-level change: the
// placement gains parts, the routing problem gains their pads.
//
// Each added capacitor copies the footprint of one the board already carries between the same two
// nets, and goes where it serves the most uncovered layer changes of the given route while its pads
// stay clear of every pad and of that route's copper, so the route it was placed for still fits.
//
// With --pads-only the route's copper is not kept clear (the board is routed again afterwards): for
// layer changes under a package, where the route leaves no room.
//
// Usage: bun scripts/negotiated/add-return-path-caps.ts <fixture dir> <routed.json> [--pads-only]
import { readFileSync, writeFileSync } from "node:fs"
import { gzipSync } from "node:zlib"
import { returnPathReport } from "../../lib/negotiated-route-checks"
import type { SimpleRouteJson, Trace } from "../../lib/types"
import { readSample } from "./read-sample"

const [dir, routedPath, mode] = process.argv.slice(2)
const padsOnly = mode === "--pads-only"
const input: SimpleRouteJson = readSample(`${dir}/input.srj.json.gz`)
const options = JSON.parse(readFileSync(`${dir}/options.json`, "utf8"))
const routed: SimpleRouteJson = JSON.parse(readFileSync(routedPath, "utf8"))
const supplied = new Set((input.traces ?? []).map((t) => JSON.stringify(t)))
const drawn = (routed.traces ?? []).filter(
  (t) => !supplied.has(JSON.stringify(t)),
) as Trace[]
const rules = options.returnPath
const PAD_GAP = 0.2
const COPPER_GAP = 0.25
const STEP = 0.1

type Pad = SimpleRouteJson["obstacles"][number]
const wires = drawn.flatMap((t) =>
  t.route.slice(1).flatMap((p, i) => {
    const q = t.route[i]
    return p.route_type === "wire" && q.route_type === "wire"
      ? [{ a: q, b: p, half: p.width / 2 }]
      : []
  }),
)
const vias = drawn.flatMap((t) =>
  t.route.filter((p) => p.route_type === "via"),
) as { x: number; y: number; via_diameter?: number }[]
const rectGap = (
  x: number,
  y: number,
  w: number,
  h: number,
  p: { x: number; y: number },
) =>
  Math.hypot(
    Math.max(Math.abs(p.x - x) - w / 2, 0),
    Math.max(Math.abs(p.y - y) - h / 2, 0),
  )
const padFits = (pad: Pad): boolean => {
  const { x, y } = pad.center
  const b = input.bounds
  if (
    x - pad.width / 2 < b.minX + PAD_GAP ||
    x + pad.width / 2 > b.maxX - PAD_GAP ||
    y - pad.height / 2 < b.minY + PAD_GAP ||
    y + pad.height / 2 > b.maxY - PAD_GAP
  )
    return false
  for (const o of input.obstacles) {
    // the pad's plane via runs through every layer: pads on the other side count too
    const gapX = Math.abs(o.center.x - x) - (o.width + pad.width) / 2
    const gapY = Math.abs(o.center.y - y) - (o.height + pad.height) / 2
    if (Math.max(gapX, gapY) < PAD_GAP) return false
  }
  if (padsOnly) return true
  for (const v of vias)
    if (
      rectGap(x, y, pad.width, pad.height, v) <
      (v.via_diameter ?? 0.3) / 2 + COPPER_GAP
    )
      return false
  for (const w of wires) {
    const n = Math.max(
      1,
      Math.ceil(Math.hypot(w.b.x - w.a.x, w.b.y - w.a.y) / 0.05),
    )
    for (let k = 0; k <= n; k++)
      if (
        rectGap(x, y, pad.width, pad.height, {
          x: w.a.x + ((w.b.x - w.a.x) * k) / n,
          y: w.a.y + ((w.b.y - w.a.y) * k) / n,
        }) <
        w.half + COPPER_GAP
      )
        return false
  }
  return true
}

const added: string[] = []
for (let round = 0; round < 40; round++) {
  const open = returnPathReport(input, drawn, rules).uncapped
  if (!open.length) break
  const [netA, others] = open[0].between.split("|")
  const netB = others.split("/")[0]
  const same = open.filter((u) => u.between === open[0].between)
  // the footprint of a capacitor the board already has between these nets
  const model = [
    ...Map.groupBy(
      input.obstacles.filter((o) => o.componentId),
      (o) => o.componentId!,
    ).values(),
  ].find(
    (pads) =>
      pads.length === 2 &&
      [netA, netB].every((net) =>
        pads.some((p) => p.connectedTo.includes(net)),
      ),
  )
  if (!model) throw new Error(`no ${netA}-${netB} capacitor to copy`)
  const centre = {
    x: (model[0].center.x + model[1].center.x) / 2,
    y: (model[0].center.y + model[1].center.y) / 2,
  }
  const offsets = model.map((p) => ({
    dx: p.center.x - centre.x,
    dy: p.center.y - centre.y,
  }))
  const reach = rules.capReachMm
  let best: { score: number; pads: Pad[] } | null = null
  const xs = same.map((u) => u.at.x)
  const ys = same.map((u) => u.at.y)
  const used = new Set(input.obstacles.map((o) => o.componentId))
  let serial = 1
  while (used.has(`C_RETURN_${netA}_${serial}`)) serial++
  const id = `C_RETURN_${netA}_${serial}`
  for (let y = Math.min(...ys) - reach; y <= Math.max(...ys) + reach; y += STEP)
    for (
      let x = Math.min(...xs) - reach;
      x <= Math.max(...xs) + reach;
      x += STEP
    ) {
      const near = same
        .map((u) => Math.hypot(u.at.x - x, u.at.y - y))
        .filter((d) => d <= reach - 0.05)
      if (!near.length) continue
      // most layer changes served (a capacitor serves signalViasPerCap), then the nearest
      const score =
        Math.min(near.length, rules.signalViasPerCap) * 1000 -
        near
          .sort((p, q) => p - q)
          .slice(0, rules.signalViasPerCap)
          .reduce((s, d) => s + d, 0)
      if (best && score <= best.score) continue
      for (const turned of [false, true]) {
        const pads = model.map(
          (p, k): Pad => ({
            ...p,
            center: {
              x: +(x + (turned ? offsets[k].dy : offsets[k].dx)).toFixed(4),
              y: +(y + (turned ? offsets[k].dx : offsets[k].dy)).toFixed(4),
            },
            width: turned ? p.height : p.width,
            height: turned ? p.width : p.height,
            componentId: id,
            connectedTo: p.connectedTo.map((c) =>
              c.startsWith(`${p.componentId}.`)
                ? c.replace(`${p.componentId}.`, `${id}.`)
                : c,
            ),
          }),
        )
        if (!pads.every(padFits)) continue
        best = { score, pads }
        break
      }
    }
  if (!best) {
    console.log(
      `no room for a ${netA}-${netB} capacitor near (${open[0].at.x}, ${open[0].at.y})`,
    )
    break
  }
  for (const pad of best.pads) {
    input.obstacles.push(pad)
    const net = [netA, netB].find((n) => pad.connectedTo.includes(n))!
    input.connections
      .find((c) => c.name === net)
      ?.pointsToConnect.push({
        x: pad.center.x,
        y: pad.center.y,
        layer: pad.layers[0],
        pointId: pad.connectedTo.find((c) => c.startsWith(`${id}.`)),
      } as never)
  }
  added.push(
    `${id} at (${best.pads.map((p) => `${p.center.x}, ${p.center.y}`).join(" / ")})`,
  )
}
const left = returnPathReport(input, drawn, rules).uncapped.length
console.log(
  `added ${added.length} capacitors, ${left} layer changes still uncovered`,
)
for (const line of added) console.log(" ", line)
writeFileSync(`${dir}/input.srj.json.gz`, gzipSync(JSON.stringify(input)))
const provenancePath = `${dir}/provenance.json`
const provenance = JSON.parse(readFileSync(provenancePath, "utf8"))
provenance.returnPathCapacitors = [
  ...(provenance.returnPathCapacitors ?? []),
  ...added,
]
writeFileSync(provenancePath, `${JSON.stringify(provenance, null, 1)}\n`)
