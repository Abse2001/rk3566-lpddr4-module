// Negotiated grid router for ordinary nets: supply rails, decoupling capacitors, slow signals.
// Board space in mm, +X right, +Y up. Input / output: SimpleRouteJson (tscircuit).
//
// Model
//  - A fine grid (pitch `p`) over the routing region on every routable layer; through vias only.
//  - Negotiated congestion: every net is routed over the others at a price that grows each pass, plus a
//    history price where conflicts keep coming back, until no two nets share space.
//  - A net is a tree. Its terminals are its pads and any supplied copper of the same net; pads already
//    joined by supplied copper count as one terminal.
//  - Width follows the net's current: three classes (signal, supply, high current). A wide net is drawn at
//    its class width wherever that fits and steps down cell by cell where it does not, at a price.
//  - A layer change of a current-carrying net takes as many vias as the current needs, in a row joined on
//    both layers; fewer where no row fits, at a price per missing via.
//  - A net with a known source grows from the source: trunk to the other parts first, two-pad parts
//    (capacitors, resistors) last as stubs. Trunk branches pay for the tree path back to the source.
//  - A plane net (its copper is a pour on a plane layer) only needs a via at each pad.

type Point = { x: number; y: number }
type Shape =
  | { kind: "rect"; x: number; y: number; w: number; h: number }
  | { kind: "circle"; x: number; y: number; r: number }
  | { kind: "seg"; x: number; y: number; x2: number; y2: number; r: number }

export interface NegotiatedNetRouterOptions {
  /** Grid pitch, mm. */
  p?: number
  /** Copper-to-copper clearance, mm. Defaults to the input's pad-edge clearance. */
  gap?: number
  /** Trace widths of the three classes, mm. */
  signalWidth?: number
  supplyWidth?: number
  highCurrentWidth?: number
  /** A net at or above this current takes the high-current class. */
  highCurrentAmps?: number
  viaDiameter?: number
  viaHoleDiameter?: number
  /** Current one via carries, A. */
  viaAmps?: number
  /** Design current per connection name, A. A listed net is at least supply class. */
  currents?: Record<string, number>
  /** Part (componentId) a net's current comes from, per connection name. */
  sources?: Record<string, string>
  /** Nets that must stay on one layer. */
  noVias?: string[]
  /** Nets whose copper is a pour: connection name to the layer of its pour. Each pad only needs a via. */
  planeNets?: Record<string, string>
  /** Layers that carry pours and take no traces. */
  planeLayers?: string[]
  /** Only these connections are routed; the rest are left alone. */
  onlyNets?: string[]
  /** Copper already on the board (pcb_trace objects), kept as it is. */
  preloadedTraces?: any[]
  /** Copper a route may cross but should go around where it can (pcb_trace objects): its cells cost
   * `avoidCost` more per step, as negotiation history does; nothing is blocked. */
  avoidTraces?: any[]
  avoidCost?: number
  maxIters?: number
  viaCost?: number
  narrowCost?: number
  missingViaCost?: number
  treeAlpha?: number
  presGrowth?: number
  presMax?: number
  histInc?: number
  searchCap?: number
  seed?: number
  /** Called with every log line as it is written. */
  onLog?: (line: string) => void
}

export type NegotiatedNetResult = {
  solved: boolean
  traces: any[]
  stuck: string[]
  log: string[]
  iterations: number
}

const layerNamesOf = (layerCount: number): string[] =>
  layerCount <= 1
    ? ["top"]
    : [
        "top",
        ...Array.from({ length: layerCount - 2 }, (_, i) => `inner${i + 1}`),
        "bottom",
      ]

/** IPC-2221 external-layer width (mm, 35 um copper, 10 C rise) for a current. */
const widthForAmps = (amps: number): number => {
  const areaMil2 = (amps / (0.048 * 10 ** 0.44)) ** (1 / 0.725)
  return (areaMil2 / 1.378) * 0.0254
}

/** Routes the connections of `input` that are not length-matched; see the model above. */
export function routeNegotiatedNets(
  input: any,
  options: NegotiatedNetRouterOptions = {},
): NegotiatedNetResult {
  const log: string[] = []
  const say = (line: string): void => {
    log.push(line)
    options.onLog?.(line)
  }
  const P = options.p ?? 0.05
  const EPS = 1e-9
  const W0 = options.signalWidth ?? input.minTraceWidth ?? 0.1
  const W1 = Math.max(W0, options.supplyWidth ?? 0.3)
  const W2 = Math.max(W1, options.highCurrentWidth ?? 0.8)
  const CLASS_W = [W0, W1, W2]
  const GAP =
    (options.gap ??
      input.minTraceToPadEdgeClearance ??
      input.defaultObstacleMargin ??
      0.1) + 0.012
  const VIA_D = options.viaDiameter ?? input.minViaPadDiameter ?? 0.3
  const VIA_H = options.viaHoleDiameter ?? input.minViaHoleDiameter ?? 0.15
  const VIA_AMPS = options.viaAmps ?? 0.6
  const VIA_COST = (options.viaCost ?? 0.5) / P
  const NARROW_K = options.narrowCost ?? 3
  const MISSING_K = options.missingViaCost ?? 4
  const TREE_ALPHA = options.treeAlpha ?? 0.5
  const HW = 1.3
  const SEARCH_CAP = options.searchCap ?? 1.2e7
  const currents = options.currents ?? {}
  const noVias = new Set(options.noVias ?? [])
  const planeNets = options.planeNets ?? {}
  const only = options.onlyNets ? new Set(options.onlyNets) : null

  // ---------------- layers ----------------
  const LAYERS = layerNamesOf(input.layerCount ?? 2)
  const NL = LAYERS.length
  const planeLayer = new Set(options.planeLayers ?? [])
  const allowed = new Set<string>(input.allowedLayers ?? LAYERS)
  const routable = LAYERS.map((l) => allowed.has(l) && !planeLayer.has(l))
  const layerIndex = (name: string): number => {
    const l = LAYERS.indexOf(name)
    if (l < 0) throw new Error(`Unknown layer ${name}`)
    return l
  }

  // ---------------- grid ----------------
  const B = input.bounds
  const X0 = B.minX
  const Y0 = B.minY
  const NX = Math.round((B.maxX - B.minX) / P) + 1
  const NY = Math.round((B.maxY - B.minY) / P) + 1
  const NN = NX * NY
  const gx = (x: number) => Math.round((x - X0) / P)
  const gy = (y: number) => Math.round((y - Y0) / P)
  const wx = (i: number) => X0 + i * P
  const wy = (j: number) => Y0 + j * P
  const inGrid = (i: number, j: number) => i >= 0 && j >= 0 && i < NX && j < NY

  const dist = (s: Shape, px: number, py: number): number => {
    if (s.kind === "circle") return Math.hypot(px - s.x, py - s.y) - s.r
    if (s.kind === "rect") {
      const dx = Math.abs(px - s.x) - s.w / 2
      const dy = Math.abs(py - s.y) - s.h / 2
      return dx > 0 || dy > 0
        ? Math.hypot(Math.max(dx, 0), Math.max(dy, 0))
        : Math.max(dx, dy)
    }
    const vx = s.x2 - s.x
    const vy = s.y2 - s.y
    const L = vx * vx + vy * vy
    const k = L
      ? Math.max(0, Math.min(1, ((px - s.x) * vx + (py - s.y) * vy) / L))
      : 0
    return Math.hypot(px - s.x - k * vx, py - s.y - k * vy) - s.r
  }
  const cellsWithin = (s: Shape, reach: number): number[] => {
    let x0: number
    let x1: number
    let y0: number
    let y1: number
    if (s.kind === "rect") {
      x0 = s.x - s.w / 2
      x1 = s.x + s.w / 2
      y0 = s.y - s.h / 2
      y1 = s.y + s.h / 2
    } else if (s.kind === "circle") {
      x0 = s.x - s.r
      x1 = s.x + s.r
      y0 = s.y - s.r
      y1 = s.y + s.r
    } else {
      x0 = Math.min(s.x, s.x2) - s.r
      x1 = Math.max(s.x, s.x2) + s.r
      y0 = Math.min(s.y, s.y2) - s.r
      y1 = Math.max(s.y, s.y2) + s.r
    }
    const out: number[] = []
    const i0 = Math.max(0, gx(x0 - reach) - 1)
    const i1 = Math.min(NX - 1, gx(x1 + reach) + 1)
    const j0 = Math.max(0, gy(y0 - reach) - 1)
    const j1 = Math.min(NY - 1, gy(y1 + reach) + 1)
    for (let j = j0; j <= j1; j++)
      for (let i = i0; i <= i1; i++)
        if (dist(s, wx(i), wy(j)) < reach - EPS) out.push(j * NX + i)
    return out
  }

  // ---------------- fixed copper: pads, supplied traces ----------------
  type Obj = {
    nets: string[]
    layers: number[]
    shape: Shape
    via: boolean
    pad: boolean
    componentId?: string
    cells?: Int32Array[] // per class: cells a trace centre of that class may not use
    viaCells?: Int32Array
    body?: Int32Array
  }
  const objs: Obj[] = []
  for (const o of input.obstacles ?? []) {
    if (o.isCopperPour) continue
    const shape: Shape =
      o.shape === "circle"
        ? { kind: "circle", x: o.center.x, y: o.center.y, r: o.width / 2 }
        : {
            kind: "rect",
            x: o.center.x,
            y: o.center.y,
            w: o.width,
            h: o.height,
          }
    objs.push({
      nets: o.connectedTo ?? [],
      layers: (o.layers ?? []).map(layerIndex),
      shape,
      via: false,
      pad: true,
      componentId: o.componentId,
    })
  }
  const supplied = [...(input.traces ?? []), ...(options.preloadedTraces ?? [])]
  for (const t of supplied) {
    const net = t.connection_name ?? t.source_trace_id ?? t.pcb_trace_id
    const r = t.route ?? []
    for (let k = 0; k < r.length; k++) {
      const a = r[k]
      if (a.route_type === "via") {
        objs.push({
          nets: [net],
          layers: LAYERS.map((_, l) => l),
          shape: {
            kind: "circle",
            x: a.x,
            y: a.y,
            r: (a.via_diameter ?? VIA_D) / 2,
          },
          via: true,
          pad: false,
        })
        continue
      }
      const b = r[k + 1]
      if (!b || b.route_type !== "wire" || b.layer !== a.layer) continue
      objs.push({
        nets: [net],
        layers: [layerIndex(a.layer)],
        shape: {
          kind: "seg",
          x: a.x,
          y: a.y,
          x2: b.x,
          y2: b.y,
          r: (a.width ?? W0) / 2,
        },
        via: false,
        pad: false,
      })
    }
  }
  const block = CLASS_W.map(() => LAYERS.map(() => new Uint16Array(NN)))
  const blockV = new Uint16Array(NN)
  const viaInPad = input.allowViaInPad === true
  const R_V = GAP + VIA_D / 2
  for (const o of objs) {
    o.cells = CLASS_W.map((w) =>
      Int32Array.from(cellsWithin(o.shape, GAP + w / 2)),
    )
    o.viaCells = Int32Array.from(cellsWithin(o.shape, R_V))
    o.body = Int32Array.from(cellsWithin(o.shape, 0))
    for (const l of o.layers)
      for (let k = 0; k < CLASS_W.length; k++)
        for (const c of o.cells[k]) block[k][l][c]++
    for (const c of o.viaCells) blockV[c]++
  }
  // board edge
  const EDGE = input.minBoardEdgeClearance ?? 0.3
  for (let j = 0; j < NY; j++)
    for (let i = 0; i < NX; i++) {
      const d = Math.min(
        wx(i) - B.minX,
        B.maxX - wx(i),
        wy(j) - B.minY,
        B.maxY - wy(j),
      )
      const c = j * NX + i
      for (let k = 0; k < CLASS_W.length; k++)
        if (d < EDGE + CLASS_W[k] / 2)
          for (let l = 0; l < NL; l++) block[k][l][c] += 1000
      if (d < EDGE + VIA_D / 2) blockV[c] += 1000
    }
  // a pad that takes no via keeps vias out of its copper even for its own net
  const padNoVia = new Uint8Array(NN)
  if (!viaInPad)
    for (const o of objs) if (o.pad) for (const c of o.body!) padNoVia[c] = 1

  const objsByNet = new Map<string, Obj[]>()
  for (const o of objs)
    for (const n of o.nets) {
      const list = objsByNet.get(n)
      if (list) list.push(o)
      else objsByNet.set(n, [o])
    }
  const lift = (aliases: string[], s: 1 | -1): void => {
    const seen = new Set<Obj>()
    for (const a of aliases)
      for (const o of objsByNet.get(a) ?? []) {
        if (seen.has(o)) continue
        seen.add(o)
        for (const l of o.layers)
          for (let k = 0; k < CLASS_W.length; k++)
            for (const c of o.cells![k]) block[k][l][c] += s
        for (const c of o.viaCells!) blockV[c] += s
      }
  }

  // ---------------- nets ----------------
  type Term = {
    nodes: Int32Array
    x: number
    y: number
    part?: string
    passive: boolean
  }
  type Net = {
    name: string
    aliases: string[]
    cls: number
    amps: number
    noVia: boolean
    plane: boolean
    source?: string
    terms: Term[]
    path: Int32Array[]
    vias: number[]
    conflicts: number
    failed: boolean
    order: number
    rowSpan: Map<number, [number, number]>
    /** Nodes inside the net's own pads and supplied copper: its trace there is never a conflict. */
    own: Set<number>
  }
  let rng = ((options.seed ?? 1) * 2654435761) % 4294967296
  const rand = (): number => {
    rng = (rng * 1664525 + 1013904223) % 4294967296
    return rng / 4294967296
  }
  const partPads = new Map<string, number>()
  for (const o of objs)
    if (o.pad && o.componentId)
      partPads.set(o.componentId, (partPads.get(o.componentId) ?? 0) + 1)
  const nets: Net[] = []
  for (const c of input.connections ?? []) {
    if (only && !only.has(c.name)) continue
    const aliases = [c.name, c.source_trace_id, c.netConnectionName].filter(
      (a): a is string => typeof a === "string",
    )
    // groups of this net's fixed copper that touch each other: one terminal each
    const mine = [...new Set(aliases.flatMap((a) => objsByNet.get(a) ?? []))]
    const group = mine.map((_, k) => k)
    const find = (k: number): number => {
      while (group[k] !== k) {
        group[k] = group[group[k]]
        k = group[k]
      }
      return k
    }
    const where = new Map<number, number>() // node -> object index
    mine.forEach((o, k) => {
      for (const l of o.layers)
        for (const cell of o.body!) {
          const id = l * NN + cell
          const other = where.get(id)
          if (other === undefined) where.set(id, k)
          else group[find(k)] = find(other)
        }
    })
    const terms = new Map<number, { nodes: number[]; o: Obj[] }>()
    mine.forEach((o, k) => {
      const g = find(k)
      const t = terms.get(g) ?? { nodes: [], o: [] }
      for (const l of o.layers)
        for (const cell of o.body!) t.nodes.push(l * NN + cell)
      t.o.push(o)
      terms.set(g, t)
    })
    // a terminal point with no pad under it (a bare point) is its own terminal
    for (const pt of c.pointsToConnect ?? []) {
      const l = layerIndex(pt.layer)
      const id = l * NN + gy(pt.y) * NX + gx(pt.x)
      if (!where.has(id)) terms.set(-1 - terms.size, { nodes: [id], o: [] })
    }
    // only groups that hold a requested point are terminals; other copper of the net is free to join
    const wanted = (c.pointsToConnect ?? []).map(
      (pt: any) => layerIndex(pt.layer) * NN + gy(pt.y) * NX + gx(pt.x),
    )
    const list: Term[] = []
    for (const t of terms.values()) {
      const set = new Set(t.nodes)
      if (!wanted.some((id: number) => set.has(id))) continue
      const padObj = t.o.find((o) => o.pad)
      let sx = 0
      let sy = 0
      for (const id of t.nodes) {
        const cell = id % NN
        sx += wx(cell % NX)
        sy += wy((cell / NX) | 0)
      }
      const part = padObj?.componentId
      list.push({
        nodes: Int32Array.from(set),
        x: sx / t.nodes.length,
        y: sy / t.nodes.length,
        part,
        passive: part !== undefined && (partPads.get(part) ?? 9) <= 2,
      })
    }
    const amps = currents[c.name] ?? 0
    const plane = planeNets[c.name] !== undefined
    const need = amps > 0 ? widthForAmps(amps) : 0
    const cls =
      plane || amps <= 0
        ? c.nominalTraceWidth && c.nominalTraceWidth > (W0 + W1) / 2
          ? 1
          : 0
        : amps >= (options.highCurrentAmps ?? 1) || need > W1 + EPS
          ? 2
          : 1
    if (plane ? list.length >= 1 : list.length >= 2)
      nets.push({
        name: c.name,
        aliases,
        cls,
        amps,
        noVia: noVias.has(c.name),
        plane,
        source: options.sources?.[c.name],
        terms: list,
        path: [],
        vias: [],
        conflicts: 0,
        failed: false,
        order: rand(),
        own: new Set(list.flatMap((t) => Array.from(t.nodes))),
        rowSpan: new Map(),
      })
  }
  say(
    `grid ${NX}x${NY}x${NL}, ${nets.length} nets, ${nets.reduce((s, n) => s + n.terms.length, 0)} terminals`,
  )

  // ---------------- occupancy (routed copper of the nets) ----------------
  const occT = LAYERS.map(() => new Uint16Array(NN))
  const occV = new Uint16Array(NN)
  const histT = LAYERS.map(() => new Float32Array(NN))
  const histV = new Float32Array(NN)
  // copper to go around where possible: priced like history, so a route crosses it only where it must
  if (options.avoidTraces?.length) {
    const cost = options.avoidCost ?? 40
    for (const t of options.avoidTraces) {
      const r = t.route ?? []
      for (let k = 0; k < r.length; k++) {
        const a = r[k]
        if (a.route_type === "via") {
          const shape: Shape = { kind: "circle", x: a.x, y: a.y, r: (a.via_diameter ?? VIA_D) / 2 }
          for (const c of cellsWithin(shape, GAP + W0 / 2)) { for (let l = 0; l < NL; l++) histT[l][c] += cost; histV[c] += cost }
          continue
        }
        const b = r[k + 1]
        if (!b || b.route_type !== "wire" || b.layer !== a.layer) continue
        const shape: Shape = { kind: "seg", x: a.x, y: a.y, x2: b.x, y2: b.y, r: (a.width ?? W0) / 2 }
        const l = layerIndex(a.layer)
        if (l < 0) continue
        for (const c of cellsWithin(shape, GAP + W0 / 2)) histT[l][c] += cost
        for (const c of cellsWithin(shape, R_V)) histV[c] += cost
      }
    }
  }
  const disk = (r: number): number[] => {
    const o: number[] = []
    const k = Math.ceil(r / P)
    for (let dj = -k; dj <= k; dj++)
      for (let di = -k; di <= k; di++)
        if (Math.hypot(di, dj) * P < r - EPS) o.push(di, dj)
    return o
  }
  // keep-outs are sized for a signal-width intruder; a wider one checks its extra half width (D_EX)
  const D_T = CLASS_W.map((w) => disk(w / 2 + GAP + W0 / 2))
  const D_TV = CLASS_W.map((w) => disk(w / 2 + GAP + VIA_D / 2))
  const D_VT = disk(VIA_D / 2 + GAP + W0 / 2)
  const D_VV = disk(
    VIA_D + Math.max(GAP, input.minViaHoleEdgeToViaHoleEdgeClearance ?? 0),
  )
  const D_EX = CLASS_W.map((w) =>
    w > W0 + EPS ? disk((w - W0) / 2 + P / 2) : null,
  )
  const stampDisk = (
    arr: Uint16Array,
    c: number,
    offs: number[],
    s: number,
  ): void => {
    const i = c % NX
    const j = (c / NX) | 0
    for (let k = 0; k < offs.length; k += 2) {
      const ii = i + offs[k]
      const jj = j + offs[k + 1]
      if (inGrid(ii, jj)) arr[jj * NX + ii] += s
    }
  }
  // width level at a cell: 0 = the net's class, counting down to signal width
  const classAt = (n: Net, lv: number): number => Math.max(0, n.cls - lv)
  const thinOf = (p: Int32Array): Uint8Array | undefined => (p as any).thin
  const stampNet = (n: Net, s: 1 | -1): void => {
    for (const p of n.path) {
      const th = thinOf(p)
      for (let k = 0; k < p.length; k++) {
        const l = (p[k] / NN) | 0
        const c = p[k] - l * NN
        const cl = classAt(n, th ? th[k] : 0)
        stampDisk(occT[l], c, D_T[cl], s)
        stampDisk(occV, c, D_TV[cl], s)
      }
    }
    for (const c of n.vias) {
      for (let l = 0; l < NL; l++) stampDisk(occT[l], c, D_VT, s)
      stampDisk(occV, c, D_VV, s)
    }
  }
  const staticLevel = (n: Net, l: number, c: number): number => {
    let lv = 0
    while (lv < n.cls && block[n.cls - lv][l][c]) lv++
    return lv
  }
  const clearWide = (n: Net, l: number, c: number, lv: number): boolean => {
    const extra = D_EX[classAt(n, lv)]
    if (!extra) return true
    const i = c % NX
    const j = (c / NX) | 0
    const a = occT[l]
    for (let k = 0; k < extra.length; k += 2) {
      const ii = i + extra[k]
      const jj = j + extra[k + 1]
      if (inGrid(ii, jj) && a[jj * NX + ii]) return false
    }
    return true
  }
  const levelAt = (n: Net, l: number, c: number): number => {
    let lv = staticLevel(n, l, c)
    while (lv < n.cls && !clearWide(n, l, c, lv)) lv++
    return lv
  }

  // ---------------- vias by current ----------------
  const VP = Math.ceil(Math.max(0.45, VIA_D + GAP) / P)
  let stub = false
  const viasFor = (n: Net): number =>
    n.plane || !n.amps || stub
      ? 1
      : Math.max(1, Math.ceil(n.amps / VIA_AMPS - 1e-9))
  const viaOk = (c: number): boolean => !blockV[c] && !padNoVia[c]
  const DIRS = [
    [1, 0],
    [-1, 0],
    [0, 1],
    [0, -1],
  ]
  const viaRow = (
    n: Net,
    site: { c: number; l: number; l2: number },
  ): { cost: number; vias: number[]; link: number[] } => {
    const need = viasFor(n) - 1
    if (!need) return { cost: 0, vias: [], link: [] }
    const mid = Math.min(1, n.cls)
    let best = {
      cost: need * VIA_COST * MISSING_K,
      vias: [] as number[],
      link: [] as number[],
    }
    const i = site.c % NX
    const j = (site.c / NX) | 0
    for (const [dx, dy] of DIRS) {
      const vias: number[] = []
      const link: number[] = []
      let cost = 0
      for (let k = 1; k <= need; k++) {
        const seg: number[] = []
        let ok = true
        for (let s = 1; s <= VP; s++) {
          const ii = i + dx * ((k - 1) * VP + s)
          const jj = j + dy * ((k - 1) * VP + s)
          if (!inGrid(ii, jj)) {
            ok = false
            break
          }
          const cc = jj * NX + ii
          if (
            block[mid][site.l][cc] ||
            block[mid][site.l2][cc] ||
            occT[site.l][cc] ||
            occT[site.l2][cc]
          ) {
            ok = false
            break
          }
          seg.push(cc)
        }
        if (!ok) break
        const vc = seg[seg.length - 1]
        if (!viaOk(vc) || occV[vc]) break
        vias.push(vc)
        for (const cc of seg) link.push(cc)
        cost += VIA_COST * (1 + histV[vc])
      }
      cost += (need - vias.length) * VIA_COST * MISSING_K
      if (cost < best.cost) best = { cost, vias, link }
    }
    return best
  }

  // ---------------- search ----------------
  const gCost = new Float32Array(NL * NN)
  const from = new Int32Array(NL * NN)
  const seen = new Uint32Array(NL * NN)
  const isGoal = new Uint32Array(NL * NN)
  let stamp = 0
  const heapK: number[] = []
  const heapV: number[] = []
  const push = (k: number, v: number): void => {
    let i = heapK.length
    heapK.push(k)
    heapV.push(v)
    while (i > 0) {
      const p = (i - 1) >> 1
      if (heapK[p] <= k) break
      heapK[i] = heapK[p]
      heapV[i] = heapV[p]
      i = p
    }
    heapK[i] = k
    heapV[i] = v
  }
  let lastKey = 0
  const pop = (): number => {
    const top = heapV[0]
    lastKey = heapK[0]
    const k = heapK.pop()!
    const v = heapV.pop()!
    const n = heapK.length
    if (n) {
      let i = 0
      for (;;) {
        let c = 2 * i + 1
        if (c >= n) break
        if (c + 1 < n && heapK[c + 1] < heapK[c]) c++
        if (heapK[c] >= k) break
        heapK[i] = heapK[c]
        heapV[i] = heapV[c]
        i = c
      }
      heapK[i] = k
      heapV[i] = v
    }
    return top
  }
  let pres = 0.5
  type SearchJob = {
    sources: number[]
    seeds: Map<number, number> | null
    goals: Int32Array | null // null: any cell that takes a via (plane drop)
    /** Plane drop: vias the net already has; reaching one is as good as a new via and saves it. */
    ownVias?: Set<number>
    gx0: number
    gy0: number
  }
  // A search looks first in a window around the goal and the nearest part of the tree, then in wider ones:
  // most connections are local, and an unbounded search over the whole board costs far more.
  type Window = { i0: number; i1: number; j0: number; j1: number }
  const WHOLE: Window = { i0: 0, i1: NX - 1, j0: 0, j1: NY - 1 }
  const search = (n: Net, job: SearchJob): number[] | null => {
    let ni = gx(job.gx0)
    let nj = gy(job.gy0)
    if (job.goals) {
      let best = Infinity
      for (const s of job.sources) {
        const c = s % NN
        const d = Math.hypot(wx(c % NX) - job.gx0, wy((c / NX) | 0) - job.gy0)
        if (d < best) {
          best = d
          ni = c % NX
          nj = (c / NX) | 0
        }
      }
    }
    const gi = gx(job.gx0)
    const gj = gy(job.gy0)
    for (const marginMm of [2, 6]) {
      const m = Math.round(marginMm / P)
      const window: Window = {
        i0: Math.max(0, Math.min(ni, gi) - m),
        i1: Math.min(NX - 1, Math.max(ni, gi) + m),
        j0: Math.max(0, Math.min(nj, gj) - m),
        j1: Math.min(NY - 1, Math.max(nj, gj) + m),
      }
      const found = searchIn(n, job, window)
      if (found) return found
    }
    return searchIn(n, job, WHOLE)
  }
  const searchIn = (
    n: Net,
    job: SearchJob,
    window: Window,
  ): number[] | null => {
    stamp++
    heapK.length = 0
    heapV.length = 0
    if (job.goals) for (const g of job.goals) isGoal[g] = stamp
    const wide = n.cls > 0
    const multi = viasFor(n) > 1
    const h = (c: number): number =>
      job.goals
        ? (Math.hypot(wx(c % NX) - job.gx0, wy((c / NX) | 0) - job.gy0) / P) *
          HW
        : 0
    for (const s of job.sources) {
      const sc = s % NN
      const si = sc % NX
      const sj = (sc / NX) | 0
      if (si < window.i0 || sj < window.j0 || si > window.i1 || sj > window.j1)
        continue
      const g0 = job.seeds ? TREE_ALPHA * (job.seeds.get(s) ?? 0) : 0
      gCost[s] = g0
      from[s] = -1
      seen[s] = stamp
      push(g0 + h(s % NN), s)
    }
    const trace = (id: number): number[] => {
      const out: number[] = []
      for (let k = id; k !== -1; k = from[k]) out.push(k)
      return out.reverse()
    }
    let expanded = 0
    let candidate = -1
    let candidateCost = Infinity
    while (heapK.length) {
      const id = pop()
      const l = (id / NN) | 0
      const c = id - l * NN
      const g = gCost[id]
      if (lastKey > g + h(c) + 1e-4) continue
      if (++expanded > SEARCH_CAP) return null
      if (job.goals) {
        if (isGoal[id] === stamp) return trace(id)
      } else {
        // a drop ends at a via of the net that is already there, or at the nearest site for a new
        // one, which costs a via more: a pad next to a via of its own net shares it
        if (candidate >= 0 && g >= candidateCost) return trace(candidate)
        if (job.ownVias?.has(c)) return trace(id)
        if (candidate < 0 && viaOk(c) && !occV[c]) {
          candidate = id
          candidateCost = g + VIA_COST
        }
      }
      const i = c % NX
      const j = (c / NX) | 0
      for (let d = 0; d < 8; d++) {
        const di = d < 4 ? [1, -1, 0, 0][d] : [1, 1, -1, -1][d - 4]
        const dj = d < 4 ? [0, 0, 1, -1][d] : [1, -1, 1, -1][d - 4]
        const ii = i + di
        const jj = j + dj
        if (
          ii < window.i0 ||
          jj < window.j0 ||
          ii > window.i1 ||
          jj > window.j1
        )
          continue
        const cc = jj * NX + ii
        const nid = l * NN + cc
        const goal = isGoal[nid] === stamp && job.goals !== null
        if (block[0][l][cc] && !goal) continue
        if (!routable[l] && !goal) continue
        const lv = wide ? levelAt(n, l, cc) : 0
        const cong = (1 + histT[l][cc]) * (1 + pres * occT[l][cc])
        const ng =
          g +
          (d < 4 ? 1 : Math.SQRT2) *
            cong *
            (stub ? 1 : 1 + (NARROW_K * lv) / Math.max(1, n.cls))
        if (seen[nid] !== stamp || ng < gCost[nid]) {
          seen[nid] = stamp
          gCost[nid] = ng
          from[nid] = id
          push(ng + h(cc), nid)
        }
      }
      if (n.noVia || !viaOk(c)) continue
      for (let l2 = 0; l2 < NL; l2++) {
        if (l2 === l || !routable[l2]) continue
        const nid = l2 * NN + c
        if (block[0][l2][c] && isGoal[nid] !== stamp) continue
        const ng =
          g +
          VIA_COST * (1 + histV[c]) * (1 + pres * occV[c]) +
          (multi ? viaRow(n, { c, l, l2 }).cost : 0)
        if (seen[nid] !== stamp || ng < gCost[nid]) {
          seen[nid] = stamp
          gCost[nid] = ng
          from[nid] = id
          push(ng + h(c), nid)
        }
      }
    }
    return candidate >= 0 ? trace(candidate) : null
  }

  const withThin = (n: Net, p: number[]): Int32Array => {
    const a = Int32Array.from(p)
    if (n.cls > 0)
      (a as any).thin = Uint8Array.from(p, (id) =>
        levelAt(n, (id / NN) | 0, id % NN),
      )
    return a
  }
  const routeNet = (n: Net): boolean => {
    lift(n.aliases, -1)
    const paths: Int32Array[] = []
    const vias: number[] = []
    const rowSpan = new Map<number, [number, number]>() // extra via of a row -> the two layers it joins
    const collect = (p: number[]): void => {
      for (let k = 1; k < p.length; k++) {
        const a = p[k - 1]
        const b = p[k]
        if (a % NN !== b % NN || a === b) continue
        const c = a % NN
        vias.push(c)
        if (viasFor(n) <= 1) continue
        const la = (a / NN) | 0
        const lb = (b / NN) | 0
        const row = viaRow(n, { c, l: la, l2: lb })
        for (const v of row.vias) {
          vias.push(v)
          rowSpan.set(v, [la, lb])
        }
        if (!row.link.length) continue
        for (const L of [la, lb]) {
          const arr = Int32Array.from([
            L * NN + c,
            ...row.link.map((cc) => L * NN + cc),
          ])
          // the link is at most supply width and, like any trace, as wide as the room at each cell allows
          const th = Uint8Array.from(arr, (id) =>
            Math.max(n.cls - 1, 0, levelAt(n, L, id % NN)),
          )
          ;(arr as any).thin = th
          paths.push(arr)
        }
      }
    }
    let ok = true
    if (n.plane) {
      // package pads first: their vias are where the two-pad parts beside them can join
      const ownVias = new Set<number>()
      for (const t of [...n.terms].sort(
        (a, b) => Number(a.passive) - Number(b.passive),
      )) {
        const p = search(n, {
          sources: Array.from(t.nodes),
          seeds: null,
          goals: null,
          ownVias,
          gx0: t.x,
          gy0: t.y,
        })
        if (!p) {
          ok = false
          continue
        }
        const end = p[p.length - 1] % NN
        const drop = withThin(n, p)
        ;(drop as any).newVia = !ownVias.has(end)
        paths.push(drop)
        collect(p)
        vias.push(end)
        ownVias.add(end)
      }
    } else {
      const isSource = (t: Term): boolean =>
        n.source !== undefined && t.part === n.source
      const phased = n.source !== undefined && n.terms.some(isSource)
      const phase = (t: Term): number =>
        !phased ? 0 : t.passive && !isSource(t) ? 1 : 0
      let left = [...n.terms]
      if (phased)
        left = [...left.filter(isSource), ...left.filter((t) => !isSource(t))]
      const tree: number[] = Array.from(left.shift()!.nodes)
      const tcost = new Map<number, number>()
      for (const id of tree) tcost.set(id, 0)
      while (left.length) {
        let cx = 0
        let cy = 0
        for (const id of tree) {
          const cell = id % NN
          cx += wx(cell % NX)
          cy += wy((cell / NX) | 0)
        }
        cx /= tree.length
        cy /= tree.length
        left.sort(
          (a, b) =>
            phase(a) - phase(b) ||
            Math.hypot(a.x - cx, a.y - cy) - Math.hypot(b.x - cx, b.y - cy),
        )
        const t = left.shift()!
        stub = phased && phase(t) === 1
        const p = search(n, {
          sources: tree,
          seeds: phased && !stub ? tcost : null,
          goals: t.nodes,
          gx0: t.x,
          gy0: t.y,
        })
        if (!p) {
          stub = false
          ok = false
          if (options.onLog) {
            // what surrounds the two ends: can a via go in them, can a trace leave them
            for (const end of [t, n.terms.find((other) => other !== t) ?? t]) {
              const cells = [...new Set(Array.from(end.nodes, (id) => id % NN))]
              const layer = (end.nodes[0] / NN) | 0
              const viaSites = cells.filter((c) => viaOk(c)).length
              let exits = 0
              for (const c of cells)
                for (const [dx, dy] of DIRS) {
                  const ii = (c % NX) + dx
                  const jj = ((c / NX) | 0) + dy
                  if (
                    inGrid(ii, jj) &&
                    !cells.includes(jj * NX + ii) &&
                    !block[0][layer][jj * NX + ii]
                  )
                    exits++
                }
              say(
                `    ${n.name}: ${end === t ? "no path to" : "from"} the terminal at (${end.x.toFixed(2)}, ${end.y.toFixed(2)})${end.part ? ` of ${end.part}` : ""}: ${cells.length} cells on ${LAYERS[layer]}, ${viaSites} take a via (via-in-pad ${viaInPad ? "allowed" : "not allowed"}), ${exits} free exits on its layer`,
              )
            }
          }
          continue
        }
        if (phased) {
          const t0 = tcost.get(p[0]) ?? 0
          const g0 = gCost[p[0]]
          for (const id of p)
            if (!tcost.has(id)) tcost.set(id, t0 + gCost[id] - g0)
          const tend = tcost.get(p[p.length - 1]) ?? 0
          for (const id of t.nodes) if (!tcost.has(id)) tcost.set(id, tend)
        }
        paths.push(withThin(n, p))
        collect(p)
        stub = false
        for (const id of p) tree.push(id)
        for (const id of t.nodes) tree.push(id)
      }
    }
    lift(n.aliases, 1)
    n.path = paths
    n.vias = [...new Set(vias)]
    n.rowSpan = rowSpan
    n.failed = !ok
    return ok
  }
  const conflictsOf = (n: Net): number => {
    stampNet(n, -1)
    let k = 0
    for (const p of n.path) {
      const th = thinOf(p)
      for (let q = 0; q < p.length; q++) {
        const l = (p[q] / NN) | 0
        const c = p[q] - l * NN
        if (n.own.has(p[q])) continue
        if (occT[l][c] || (n.cls > 0 && !clearWide(n, l, c, th ? th[q] : 0))) {
          k++
          if (options.onLog && k <= 2)
            say(
              `    conflict ${n.name}: ${occT[l][c] ? "trace in another net's keep-out" : "wide body near another net"} at (${wx(c % NX).toFixed(2)}, ${wy((c / NX) | 0).toFixed(2)}) ${LAYERS[l]}`,
            )
          histT[l][c] += options.histInc ?? 0.4
        }
      }
    }
    for (const c of n.vias)
      if (occV[c]) {
        k++
        if (options.onLog && k <= 2)
          say(
            `    conflict ${n.name}: via at (${wx(c % NX).toFixed(2)}, ${wy((c / NX) | 0).toFixed(2)}) in another net's keep-out`,
          )
        histV[c] += options.histInc ?? 0.4
      }
    stampNet(n, 1)
    return k
  }

  // ---------------- negotiation ----------------
  const MAXIT = options.maxIters ?? 60
  nets.sort((a, b) => b.cls - a.cls || a.order - b.order)
  let dirty = nets
  let it = 0
  for (; it < MAXIT; it++) {
    for (const n of dirty) {
      const netStarted = performance.now()
      stampNet(n, -1)
      routeNet(n)
      stampNet(n, 1)
      if (options.onLog)
        say(
          `  ${n.name}: ${n.terms.length} terminals, class ${n.cls}, ${n.failed ? "NO PATH" : "routed"}, ${n.vias.length} vias, ${Math.round(performance.now() - netStarted)} ms`,
        )
    }
    let total = 0
    const bad: Net[] = []
    for (const n of nets) {
      n.conflicts = conflictsOf(n)
      if (n.conflicts || n.failed) bad.push(n)
      total += n.conflicts
    }
    say(
      `iter ${it} pres=${pres.toFixed(2)} conflicts=${total} nets=${bad.length} failed=${nets.filter((n) => n.failed).length}`,
    )
    if (!bad.length) break
    // Other nets only ever add cost to a search, they never close a way. A net without a path is
    // shut in by the fixed copper, which no further pass will move.
    if (nets.some((n) => n.failed)) break
    dirty = bad
    pres = Math.min(pres * (options.presGrowth ?? 1.3), options.presMax ?? 20)
  }
  const stuck = nets.filter((n) => n.conflicts || n.failed).map((n) => n.name)
  if (stuck.length) {
    say(`FAILED: ${stuck.join(", ")}`)
    return { solved: false, traces: [], stuck, log, iterations: it + 1 }
  }

  // ---------------- output ----------------
  const traces: any[] = []
  for (const n of nets) {
    const viaAt = new Set(n.vias)
    n.path.forEach((p, k) => {
      const th = thinOf(p)
      const route: any[] = []
      for (let q = 0; q < p.length; q++) {
        const l = (p[q] / NN) | 0
        const c = p[q] - l * NN
        const x = +wx(c % NX).toFixed(4)
        const y = +wy((c / NX) | 0).toFixed(4)
        if (q && ((p[q - 1] / NN) | 0) !== l) {
          route.push({
            route_type: "via",
            x,
            y,
            from_layer: LAYERS[(p[q - 1] / NN) | 0],
            to_layer: LAYERS[l],
            via_diameter: VIA_D,
            via_hole_diameter: VIA_H,
          })
        }
        // a point next to a narrower cell is drawn at that narrower width: the segments on both
        // sides of a narrow cell are narrow, whichever end a reader takes a segment's width from
        const levelOn = (at: number): number =>
          at >= 0 && at < p.length && ((p[at] / NN) | 0) === l && th
            ? th[at]
            : 0
        const level = Math.max(levelOn(q - 1), levelOn(q), levelOn(q + 1))
        route.push({
          route_type: "wire",
          x,
          y,
          layer: LAYERS[l],
          width: CLASS_W[classAt(n, level)],
        })
      }
      // a plane drop ends in its via, down to the layer of the net's pour
      const last = p[p.length - 1]
      if (
        n.plane &&
        (p as any).newVia &&
        viaAt.has(last % NN) &&
        route.length
      ) {
        const w = route[route.length - 1]
        const pour = planeNets[n.name]
        route.push(
          {
            route_type: "via",
            x: w.x,
            y: w.y,
            from_layer: w.layer,
            to_layer: pour,
            via_diameter: VIA_D,
            via_hole_diameter: VIA_H,
          },
          { route_type: "wire", x: w.x, y: w.y, layer: pour, width: w.width },
        )
      }
      traces.push({
        type: "pcb_trace",
        pcb_trace_id: `net_${n.name}_${k}`,
        connection_name: n.name,
        source_trace_id: n.name,
        route: simplifyRoute(route),
      })
    })
    // extra vias of a row (the first one is in the path): each joins the link's two layers
    let k = 0
    for (const [c, [la, lb]] of n.rowSpan) {
      const x = +wx(c % NX).toFixed(4)
      const y = +wy((c / NX) | 0).toFixed(4)
      const width = CLASS_W[Math.min(1, n.cls)]
      traces.push({
        type: "pcb_trace",
        pcb_trace_id: `net_${n.name}_via${k++}`,
        connection_name: n.name,
        source_trace_id: n.name,
        route: [
          { route_type: "wire", x, y, layer: LAYERS[la], width },
          {
            route_type: "via",
            x,
            y,
            from_layer: LAYERS[la],
            to_layer: LAYERS[lb],
            via_diameter: VIA_D,
            via_hole_diameter: VIA_H,
          },
          { route_type: "wire", x, y, layer: LAYERS[lb], width },
        ],
      })
    }
  }
  // A via that lands inside a round pad of its own net sits at the pad centre: the grid cell it was
  // found on is off the pad lattice, and an off-centre via in a fine-pitch ball field takes room from
  // the neighbouring balls (their own via-in-pad and the channels between them). The pad is the
  // net's own copper, so the move stays on it.
  for (const t of traces) {
    const r = t.route
    for (const v of r) {
      if (v.route_type !== "via") continue
      const pad = objs.find(
        (o) =>
          o.pad &&
          o.shape.kind === "circle" &&
          o.nets.includes(t.connection_name) &&
          Math.hypot(o.shape.x - v.x, o.shape.y - v.y) < (o.shape as any).r,
      )
      if (!pad) continue
      const { x: vx, y: vy } = v
      for (const q of r)
        if (q.x === vx && q.y === vy) {
          q.x = pad.shape.x
          q.y = pad.shape.y
        }
    }
  }
  return { solved: true, traces, stuck: [], log, iterations: it + 1 }
}

/** Drops the interior points of straight same-width runs. */
function simplifyRoute(route: any[]): any[] {
  const out: any[] = []
  for (let k = 0; k < route.length; k++) {
    const a = out[out.length - 1]
    const b = route[k]
    const c = route[k + 1]
    const straight =
      a &&
      c &&
      a.route_type === "wire" &&
      b.route_type === "wire" &&
      c.route_type === "wire" &&
      a.layer === b.layer &&
      b.layer === c.layer &&
      a.width === b.width &&
      b.width === c.width &&
      Math.abs((b.x - a.x) * (c.y - b.y) - (b.y - a.y) * (c.x - b.x)) < 1e-9 &&
      (b.x - a.x) * (c.x - b.x) + (b.y - a.y) * (c.y - b.y) > 0
    if (!straight) out.push(b)
  }
  return out
}

export type { Point as NegotiatedNetPoint }
