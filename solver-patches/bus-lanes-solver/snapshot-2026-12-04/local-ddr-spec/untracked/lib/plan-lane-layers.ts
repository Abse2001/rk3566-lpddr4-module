import type { SimpleRouteJson } from "./types"

type Pt = { x: number; y: number }

/**
 * Plans the layer each matched net (a differential pair counts once) crosses between the packages on.
 * Two nets whose straight terminal-to-terminal lines cross cannot both run directly on one layer: one
 * has to go round the other's end. The plan spreads crossing nets over the layers so that as few
 * crossings as possible stay on a shared layer, preferring the terminals' own layer (no vias) on a tie.
 * The negotiation prices leaving the plan; it does not forbid it.
 * Returns the layer by connection name, and the crossings the plan leaves on a shared layer.
 */
export const planLaneLayers = (
  input: SimpleRouteJson,
  names: string[],
  layers: string[],
  /** groups of buses whose lines never cross (see the lane solver): two nets of different groups that
   * run within `nearMm` of each other share a corridor, and are kept apart like a crossing, at `nearWeight` */
  groups?: { groupOf: Record<string, number>; nearMm?: number; nearWeight?: number },
): {
  layerByNet: Record<string, string>
  sharedCrossings: number
  crossings: number
  sharedCorridors: number
  corridors: number
} => {
  const wanted = new Set(names)
  const pairOf = new Map<string, string[]>()
  for (const p of input.differentialPairs ?? [])
    for (const n of p.connectionNames) pairOf.set(n, p.connectionNames)
  const units: { names: string[]; a: Pt; b: Pt; home: string; group: number }[] = []
  const seen = new Set<string>()
  for (const c of input.connections) {
    if (!wanted.has(c.name) || seen.has(c.name) || c.pointsToConnect.length !== 2) continue
    const group = (pairOf.get(c.name) ?? [c.name]).filter((n) => wanted.has(n))
    for (const n of group) seen.add(n)
    const ends = group.map(
      (n) =>
        [...input.connections.find((k) => k.name === n)!.pointsToConnect].sort(
          (p, q) => p.x - q.x || p.y - q.y,
        ) as [any, any],
    )
    const mid = (k: 0 | 1) => ({
      x: ends.reduce((s, e) => s + e[k].x, 0) / ends.length,
      y: ends.reduce((s, e) => s + e[k].y, 0) / ends.length,
    })
    units.push({
      names: group,
      a: mid(0),
      b: mid(1),
      home: ends[0][0].layer ?? "top",
      group: groups?.groupOf[group[0]] ?? -1,
    })
  }
  const side = (p: Pt, q: Pt, r: Pt) => (q.x - p.x) * (r.y - p.y) - (q.y - p.y) * (r.x - p.x)
  const cross = (u: (typeof units)[number], v: (typeof units)[number]) =>
    side(u.a, u.b, v.a) * side(u.a, u.b, v.b) < 0 && side(v.a, v.b, u.a) * side(v.a, v.b, u.b) < 0
  const segDist = (u: (typeof units)[number], v: (typeof units)[number]) => {
    if (cross(u, v)) return 0
    const ptSeg = (p: Pt, a: Pt, b: Pt) => {
      const dx = b.x - a.x,
        dy = b.y - a.y,
        L2 = dx * dx + dy * dy
      const t = L2 ? Math.max(0, Math.min(1, ((p.x - a.x) * dx + (p.y - a.y) * dy) / L2)) : 0
      return Math.hypot(p.x - a.x - t * dx, p.y - a.y - t * dy)
    }
    return Math.min(ptSeg(u.a, v.a, v.b), ptSeg(u.b, v.a, v.b), ptSeg(v.a, u.a, u.b), ptSeg(v.b, u.a, u.b))
  }
  const adj = units.map(() => [] as number[])
  // nets of different groups sharing a corridor, with the weight of that sharing
  const near = units.map(() => [] as number[])
  const nearMm = groups?.nearMm ?? 0.6,
    nearWeight = groups?.nearWeight ?? 0.3
  let crossings = 0
  for (let i = 0; i < units.length; i++)
    for (let j = i + 1; j < units.length; j++) {
      if (cross(units[i], units[j])) {
        adj[i].push(j)
        adj[j].push(i)
        crossings++
      } else if (
        groups &&
        units[i].group >= 0 &&
        units[j].group >= 0 &&
        units[i].group !== units[j].group &&
        segDist(units[i], units[j]) < nearMm
      ) {
        near[i].push(j)
        near[j].push(i)
      }
    }
  const layerOf = units.map(() => -1)
  // leaving the terminals' layer costs a via at each end: worth a small fraction of a crossing
  const cost = (i: number, l: number) =>
    adj[i].filter((j) => layerOf[j] === l).length +
    nearWeight * near[i].filter((j) => layerOf[j] === l).length +
    (layers[l] === units[i].home ? 0 : 0.25)
  const best = (i: number) => {
    let pick = 0
    for (let l = 1; l < layers.length; l++) if (cost(i, l) < cost(i, pick) - 1e-9) pick = l
    return pick
  }
  // most constrained first, then repair until no net gains by moving
  for (const i of units.map((_, i) => i).sort((p, q) => adj[q].length - adj[p].length))
    layerOf[i] = best(i)
  for (let round = 0, moved = true; moved && round < 50; round++) {
    moved = false
    for (let i = 0; i < units.length; i++) {
      const l = best(i)
      if (cost(i, l) < cost(i, layerOf[i]) - 1e-9) {
        layerOf[i] = l
        moved = true
      }
    }
  }
  let sharedCrossings = 0
  for (let i = 0; i < units.length; i++)
    for (const j of adj[i]) if (j > i && layerOf[i] === layerOf[j]) sharedCrossings++
  const layerByNet: Record<string, string> = {}
  units.forEach((u, i) => {
    for (const n of u.names) layerByNet[n] = layers[layerOf[i]]
  })
  let sharedCorridors = 0
  for (let i = 0; i < units.length; i++)
    for (const j of near[i]) if (j > i && layerOf[i] === layerOf[j]) sharedCorridors++
  return { layerByNet, sharedCrossings, crossings, sharedCorridors, corridors: near.flat().length / 2 }
}
