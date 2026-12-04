import { segmentDistance } from "./geometry"
// Negotiated two-layer DDR router with mid-route vias, reserved tuning lanes and coupled pairs.
// Board space in mm, +X right, +Y up. Input/Output: SimpleRouteJson (tscircuit).
//
// Model
//  - Fine grid (cfg.p) over both signal layers; negotiated congestion (rip-up and reroute with history).
//  - A "zone" between the two packages holds horizontal tuning lanes. Every net crosses the zone on
//    exactly one lane; the strip above the lane is reserved for that net's length-tuning bumps.
//  - A differential pair is routed as ONE fat centreline on a single layer without vias; its two
//    traces are the +/- offsets of that centreline, joined to their pads by short stubs.
//  - Vias are priced per bus, so important signals keep them to a minimum and the rest absorb them.
type Pt = { x: number; y: number }
/** The routes of a solved run, on its grid: what a repeated run can start from (`warm`). */
export interface LaneRouteState {
  /** the grid the paths are on; a state from another grid is ignored */
  signature: string
  /** the attempt of its stage that found the routes (kept by the lane solver) */
  attempt?: number
  nets: Record<
    string,
    {
      path: number[]
      laneAt?: number
      laneLayer?: number
      fatLayer?: number
      exactVias?: number
      lenWeight: number
      src: number
      dst: number
    }
  >
}

export type NegotiatedLaneResult = {
  state?: LaneRouteState
  solved: boolean
  traces: any[]
  partial?: any[]
  stuck: string[]
  /** For a bus whose window was pinned by members fixed in an earlier stage (a strobe routed with the
   * pairs) while this stage's members need another: the window they need, [lo, top]. An earlier stage
   * run again with it tunes its members to it, instead of these members having to fit the pinned one. */
  wantWindows?: Record<string, [number, number]>
  /** On failure: the small parts and fixed vias next to the cells the nets fought over most, with a
   * suggested move (dx, dy in mm, this router's frame) that would clear a trace past them. The router
   * never moves them; whoever owns the placement can. */
  blockers?: { what: string; at: Pt; score: number; move: Pt }[]
  /** of `stuck`: nets with no path on the open board only because no reference via can be placed within
   * reach of any layer change they could make (return-path stitching) */
  unstitched?: string[]
  /** of `stuck`: nets with no path on the open board even without return-path stitching, i.e. walled in
   * by the fixed copper itself; no order of this run can place them */
  unreachable?: string[]
  log: string[]
  iterations: number
}
/** Routes the connections of `input` on the top and bottom layers; see the model above. */
export function routeNegotiatedLanes(
  input: any,
  options: Record<string, any> = {},
): NegotiatedLaneResult {
  const passes = negotiatedLanePasses(input, options)
  for (;;) {
    const pass = passes.next()
    if (pass.done) return pass.value
  }
}

/** The same routing one negotiation pass at a time: every `next()` runs a pass and yields the search
 * nodes expanded so far, the last one returns the result. */
export function* negotiatedLanePasses(
  input: any,
  options: Record<string, any> = {},
): Generator<number, NegotiatedLaneResult> {
  const srj = structuredClone(input)
  const cfg = {
    p: 0.05,
    region: null as null | {
      minX: number
      maxX: number
      minY: number
      maxY: number
    },
    zone: [0, 0] as [number, number],
    zoneRows: null as null | [number, number],
    layers: null as null | string[],
    // Delay-aware lengths. All matching (pair trims, bus windows) compares electrical length in mm of
    // top-layer trace: a millimetre on layer L counts layerDelay[L] (its delay per mm relative to the
    // top layer: a stripline is slower than a microstrip), and a via counts its barrel between the two
    // layers it joins, |layerZ[a] - layerZ[b]| * viaDelayFactor * (delay of the slowest layer). Without
    // these, a pair whose rear member dips under its partner's ball matches in plane length while one
    // member is a via barrel or two longer in time.
    layerZ: null as null | Record<string, number>,
    layerDelay: null as null | Record<string, number>,
    viaDelayFactor: 1.2,
    w: 0.102,
    pairGap: 0.18,
    viaD: 0.3,
    viaHole: 0.15,
    viaCost: 1.0,
    viaCostByBus: {} as Record<string, number>,
    maxIters: 200,
    evalEvery: 4,
    histInc: 1.0,
    presGrowth: 1.25,
    presMax: 30,
    ownCopperRadius: 0.9,
    exitReserve: 1.0,
    exitViaFree: 0.8,
    exitPairGather: 1.0,
    pairTwistCost: 6,
    overLengthWeight: 3,
    pairLead: 0.3,
    laneConflictLen: null as number | null,
    unknot: true,
    joinStubs: true,
    linkOnZoneEdge: false,
    unloop: true,
    cutNotches: true,
    pairNoFold: false,
    stubBoost: 1.6,
    laneSpread: 1.8,
    laneOrderCost: 3,
    laneLayerCost: 2,
    debugNoPath: false,
    gap: 0.102,
    viaGap: null as number | null,
    exactPitch: false,
    incremental: true,
    lengthCap: true,
    finishAt: 8,
    finishAfter: 12,
    finishRadius: 1.6,
    finishMax: 14,
    finishTries: 300,
    // per mm, the price an endgame look-ahead try puts on the lone routes of the nets still to be placed
    finishLookahead: +(process.env.FINISH_LOOK ?? 4),
    // an endgame that keeps failing gets half its budget each time (at most finishDecayMax halvings)
    finishDecayMax: +(process.env.FINISH_DECAY ?? 30),
    // a run whose members keep settling over a window pinned by an earlier stage ends early (wantWindows)
    pinnedWindowExit: process.env.PINNED_EXIT !== "0",
    /** buses whose earlier stage could not meet the window this stage asked for: no early end for them */
    noPinnedExit: [] as string[],
    pinnedExitAfter: 3,
    pinnedOverMm: 1,
    // a lone route (a lower bound up to the search's via and layer preferences) over its pinned window by
    // more than this proves the window too short
    loneOverMm: 0.25,
    // the least work an endgame gets: late in a negotiation a pass re-routes only the few nets in conflict,
    // and a share of that is not enough to try even one order of the nets around a knot
    finishMinWork: +(process.env.FINISH_MIN ?? 0),
    /** the endgame's search work (node expansions) as a share of what the last `finishAfter` negotiation
     * rounds spent: a local repair never costs more than the negotiation it repairs */
    finishWorkShare: 1,
    /** Copper of other nets that wants this room (pcb_trace objects): its cells cost `avoidCost` more per
     * mm, as negotiation history does, so a route crosses it only where that is cheaper than going round.
     * Nothing is blocked. A net whose earlier route crosses it is routed again (see `warm`). */
    avoidTraces: [] as any[],
    avoidCost: 1,
    /** Priced copper also costs this fraction of its price on the other signal layers: laying copper
     * across another net's path takes that layer from it wherever the two would cross, whichever layer
     * its lone route happened to use. 0 prices the path's own layer only. */
    avoidCrossLayers: 0,
    /** Routes of an earlier, solved run of the same stage on the same grid (`NegotiatedLaneResult.state`).
     * A net whose earlier route is still clear of the fixed copper keeps it; only the others, and
     * whatever they then conflict with, are negotiated. For a run repeated after the fixed copper
     * changed a little (a path reserved for another net). */
    warm: null as LaneRouteState | null,
    /** directed-search factor on the distance estimate (as in negotiated FPGA routers, VPR's astar_fac):
     * above 1 the search heads for the target instead of flooding around congestion; a path may cost
     * up to this factor more than the cheapest */
    astarFac: +(process.env.ASTAR_FAC ?? 1),
    // the search's estimate of the cost still to go is at least this per mm on the fastest layer: a net
    // whose length is barely priced (a short member of a wide window) otherwise searches like Dijkstra
    hFloor: +(process.env.H_FLOOR ?? 1.2),
    stallIters: 60,
    /** each pass also reroutes the nets that pass within this many mm of a conflict: the neighbours that
     * must yield for it are asked to, instead of only the nets in conflict (0: only those) */
    neighbourRip: 0,
    /** passes a pair's stubs may go without a path before the pair takes its next way out */
    repickAfter: 3,
    /** an untunable pair has the nets on its stubs' short way rerouted, their cells priced up */
    untunableYield: true,
    /** cap a skew-only bus member's search at its bus's current window top plus this margin (mm) */
    windowCap: false,
    windowCapMargin: 1.0,
    overKeepPressure: false,
    // the pressure reached is divided by this when long nets reopen the negotiation: enough for the nets on
    // their short routes to move, without ripping up the whole settled board (a restart from presRestart)
    overPresDiv: +(process.env.OVER_PDIV ?? 1e9),
    // long nets reopening the negotiation route at the restart pressure, the rest at the pressure reached
    overPrivilege: process.env.OVER_PRIV !== "0",
    // likewise for the nets a stall kick rips up
    kickPrivilege: process.env.KICK_PRIV === "1",
    /** place skew-only bus windows on the members' first, near-direct lengths */
    windowFromFirst: true,
    // A route searches first within the box of its two ends grown by this (mm, or a third of their
    // distance if more), and on the whole board only if that finds nothing: a net in a congested place
    // otherwise floods every layer and via count of the board before it settles for a conflict
    searchMargin: 4,
    // during negotiation a route gives up after this many expansions and keeps the path it had (in
    // conflict, priced by history next pass) instead of flooding the board for a slightly cheaper one
    negRouteSteps: 200000,
    // groups of buses that never cross, each with the hull of its terminals (from the lane solver): a
    // net pays territoryCost per mm inside another group's hull and outside its own, so groups that
    // meet in one column divide it instead of fighting over all of it
    territories: [] as { nets: string[]; hull: { x: number; y: number }[]; routes?: any[] }[],
    territoryCost: 1,
    /** with each group's lone routes (`routes`): per layer, a cell belongs to the group whose lone copper
     * on that layer is nearest, within this reach (mm); beyond it, or on a layer only one group's lone
     * routes use, nothing is priced */
    territoryReachMm: 3,
    // per mm, the price of copper inside a package's ball field, on any layer (on top of its length): a
    // route there seals the escapes and dogbone sites of every ball it passes, so it enters by the nearest edge
    fieldCost: 1,
    // a member over its window this many times, at full length weight, cannot get back to its
    // first length: the window follows the shortest length it has reached since
    windowFollowAfter: 6,
    /** the most a window follows its long member by at a time (mm) */
    windowFollowStep: 2,
    /** search steps one route may take inside the endgame */
    finishRouteSteps: +(process.env.FINISH_STEPS ?? 150000),
    maxKicks: 8,
    kickRadius: 1.0,
    kickGrowth: 0.25,
    stuckRounds: 1e9,
    stuckBoost: 1.6,
    capMargin: 1.5,
    seed: 0,
    slackK: 4,
    pairFarLayerCost: 3,
    stubViaCost: 0.6,
    pairWeight: 6,
    overBoost: 1.6,
    overWeightMax: 60,
    presRestart: 2,
    minWeight: 0.2,
    weightMax: 10,
    weightGrow: 1.1,
    skewMargin: 0.12,
    windowMargin: 0.08,
    allowViaInPad: false,
    // A via may still sit in a ball pad too crowded for via-in-pad everywhere (see inPadOk) when
    // nothing else gets the ball out; each such via costs this much on top of the net's via cost.
    crowdedViaInPadCost: 4,
    congestionByBus: {} as Record<string, number>,
    exactViasByBus: {} as Record<string, number>,
    /** the layers a bus's members may use (an equal layer mix inside a class: equal length is then equal
     * delay without a delay model); the terminals' layer is always allowed */
    layersByBus: {} as Record<string, string[]>,
    /** the planned layer of a net's run between the packages, by connection name, and what crossing the
     * tuning zone on another layer costs (mm of trace) */
    planLayerByNet: {} as Record<string, string>,
    planLayerCost: 6,
    /** the way out a pair takes, by the name of its first connection: an index into its ranked ways out */
    pickByPair: {} as Record<string, number>,
    // The most vias one DDR signal may carry, from end to end: TI (AM335x, E2E guidance) allows two
    // on each DDR3 signal and Rockchip (RK356x design guide) two layer changes.
    maxViasPerSignal: 2,
    // The processor vendor's spacing classes, centre to centre in trace widths, kept outside the
    // package breakouts: { withinBus, pairToOthers }. Null keeps only the copper clearance.
    ddrSpacing: null as {
      withinBus: number
      pairToOthers: number
      /** how far beyond a package's pads its breakout reaches, mm; one ball pitch by default */
      breakoutMarginMm?: number
    } | null,
    // Return-path stitching (Rockchip RK356x design guide: a via of the reference plane within 30 mil
    // of every signal via; TI AM335x likewise keeps the return path where signals change layer): the
    // plane nets each signal layer references, and the reach in mm. A layer change then reserves a
    // free via site, within reach, for every reference it keeps that has no via there yet, and the
    // site is emitted as a via of that net. Null reserves nothing.
    returnPath: null as {
      references: Record<string, string[]>
      stitchingViaMm?: number
      /** the reach for single nets that are allowed another one, by connection name, mm */
      stitchingViaMmByNet?: Record<string, number>
      /** a layer change whose reference changes net wants a capacitor between the two planes this near */
      capReachMm?: number
      /** layer changes one return-path capacitor serves */
      signalViasPerCap?: number
    } | null,
    // added to a layer change that has no capacitor within capReachMm for a reference that changes net
    uncappedViaCost: 4,
    preloadedTraces: [] as any[],
    phases: null as string[][] | null,
    keepouts: [] as any[],
    onlyNets: null as string[] | null,
    verbose: false,
    busWindow: null as Record<string, [number, number]> | null,
    labels: {} as Record<string, string>,
    ...options,
  }
  const origProblem = {
    connections: srj.connections,
    buses: srj.buses ?? [],
    differentialPairs: srj.differentialPairs ?? [],
  }
  const label = (n: string) => cfg.labels[n] ?? n
  if (cfg.onlyNets)
    srj.connections = srj.connections.filter((c: any) =>
      cfg.onlyNets!.includes(c.name),
    )
  {
    const keep = new Set(srj.connections.map((c: any) => c.name))
    srj.differentialPairs = (srj.differentialPairs ?? []).filter((p: any) =>
      p.connectionNames.every((n: string) => keep.has(n)),
    )
  }
  const logLines: string[] = []
  const log = (...a: any[]) => {
    logLines.push(a.join(" "))
    if (cfg.verbose) console.log(...a)
  }
  let iterations = 0
  const t0 = performance.now()

  // ---------- grid ----------
  // Signal layers, top first. Vias are through vias: a via blocks every layer at its site.
  const P = cfg.p,
    LAYERS: string[] = cfg.layers?.length ? cfg.layers : ["top", "bottom"],
    NL = LAYERS.length
  const layerOf = (id: number) => (id / NN) | 0
  const perLayer = <T,>(f: (l: number) => T): T[] => LAYERS.map((_, l) => f(l))
  const LD = LAYERS.map((l) => cfg.layerDelay?.[l] ?? 1)
  const LDmin = Math.min(...LD)
  const LZ = LAYERS.map((l) => cfg.layerZ?.[l])
  /** electrical length of a via between layer indices a and b, in mm of top-layer trace */
  const viaEq = (a: number, b: number) =>
    a === b || LZ[a] === undefined || LZ[b] === undefined
      ? 0
      : Math.abs(LZ[a]! - LZ[b]!) * cfg.viaDelayFactor * Math.max(...LD)
  // With a delay model the buses are matched in delay, but a bus's minLength / maxLength stay what the
  // vendor rules state: physical trace length. `withPhys` measures in mm of copper (no layer delay, no
  // barrels) for those bounds.
  const delayMode = LD.some((v) => v !== 1) || LZ.some((z) => z !== undefined)
  let physMode = false
  const ld = (l: number) => (physMode ? 1 : LD[l])
  const withPhys = <T,>(f: () => T): T => {
    physMode = true
    try {
      return f()
    } finally {
      physMode = false
    }
  }
  const allPts = [
    ...srj.obstacles.map((o: any) => o.center),
    ...origProblem.connections.flatMap((c: any) => c.pointsToConnect),
  ]
  const region = cfg.region ?? {
    minX: Math.min(...allPts.map((p: Pt) => p.x)) - 6,
    maxX: Math.max(...allPts.map((p: Pt) => p.x)) + 2,
    minY: Math.min(...allPts.map((p: Pt) => p.y)) - 6,
    maxY: Math.max(...allPts.map((p: Pt) => p.y)) + 6,
  }
  const anchor = origProblem.connections[0].pointsToConnect[0] // pads sit on the grid
  const X0 = anchor.x - Math.ceil((anchor.x - region.minX) / P) * P,
    Y0 = anchor.y - Math.ceil((anchor.y - region.minY) / P) * P
  const NX = Math.round((region.maxX - X0) / P) + 1,
    NY = Math.round((region.maxY - Y0) / P) + 1,
    NN = NX * NY
  const gx = (x: number) => Math.round((x - X0) / P),
    gy = (y: number) => Math.round((y - Y0) / P)
  const wx = (i: number) => X0 + i * P,
    wy = (j: number) => Y0 + j * P
  const nodeOf = (p: Pt) => gy(p.y) * NX + gx(p.x)

  // ---------- clearances (centre to centre, mm) ----------
  const GAP = cfg.gap // copper-to-copper spacing (TI minimum = one trace width)
  const H = (cfg.w + cfg.pairGap) / 2 // pair member offset from the pair centreline
  const R_TT = 0.235 // thin trace centre to thin trace centre on the grid (>= w + GAP)
  // With trace + gap equal to a whole number of cells, two tracks fit side by side at exactly that
  // pitch (e.g. two between adjacent 0.8 mm-pitch vias): see `exact` below.
  const EXACT =
    cfg.exactPitch &&
    Math.abs((cfg.w + GAP) / P - Math.round((cfg.w + GAP) / P)) < 1e-6
  const R_TV = cfg.viaD / 2 + GAP + cfg.w / 2 + (EXACT ? 0.0035 : 0.02)
  const R_VV =
    Math.max(
      cfg.viaD + GAP,
      cfg.viaHole + (srj.minViaHoleEdgeToViaHoleEdgeClearance ?? 0.24),
    ) + 0.001
  const C_TP = (srj.minTraceToPadEdgeClearance ?? 0.12) + cfg.w / 2 + 0.006
  const C_VP = (srj.minViaEdgeToPadEdgeClearance ?? 0.15) + cfg.viaD / 2 + 0.006
  const disk = (r: number) => {
    const o: number[] = []
    const n = Math.ceil(r / P)
    for (let dy = -n; dy <= n; dy++)
      for (let dx = -n; dx <= n; dx++)
        if (Math.hypot(dx, dy) * P < r - 1e-9) o.push(dx, dy)
    return o
  }
  // stamp radii: [into thin raster, into fat raster] for thin copper, fat copper and vias
  // Exact thin-to-thin stamp. Node distances >= r guarantee copper distance >= sqrt(r^2 - (P/sqrt2)^2/... )
  // only up to half a diagonal step, so r is the pitch plus that allowance; the four cells straight
  // across at exactly one pitch are then let through. They are safe: a neighbour that close on a
  // diagonal step has an adjacent node well inside r, which is still blocked.
  const exact = (pitch: number) => {
    const n = Math.round(pitch / P)
    return disk(Math.hypot(pitch, P * Math.SQRT1_2) + 1e-4).filter(
      (_, k, o) => {
        const i = k - (k % 2),
          dx = o[i],
          dy = o[i + 1]
        return !(
          (Math.abs(dx) === n && dy === 0) ||
          (Math.abs(dy) === n && dx === 0)
        )
      },
    )
  }
  const VG = cfg.viaGap ?? GAP,
    viaPitch = cfg.viaD / 2 + VG + cfg.w / 2
  const EXACT_V =
    EXACT && Math.abs(viaPitch / P - Math.round(viaPitch / P)) < 1e-6
  const viaThin = EXACT_V ? exact(viaPitch) : disk(R_TV)
  const D = {
    thinT: EXACT ? exact(cfg.w + GAP) : disk(R_TT),
    thinF: disk(R_TT + H),
    fatT: disk(R_TT + H),
    fatF: disk(R_TT + 2 * H),
    viaT: viaThin,
    viaF: disk(R_TV + H),
    trV: viaThin,
    fatV: disk(R_TV + H),
    viaV: disk(R_VV),
  }

  // ---------- static rasters ----------
  const staticT = LAYERS.map(() => new Uint8Array(NN)),
    staticF = LAYERS.map(() => new Uint8Array(NN)),
    staticV = new Uint8Array(NN),
    // the part of staticV stamped by solid (non-pour) pads with their via-to-pad clearance
    padV = new Uint8Array(NN)
  function obstacleCells(o: any, clear: number): number[] {
    const cells: number[] = [],
      hx = o.width / 2,
      hy = o.height / 2
    const i0 = Math.max(0, gx(o.center.x - hx - clear) - 1),
      i1 = Math.min(NX - 1, gx(o.center.x + hx + clear) + 1),
      j0 = Math.max(0, gy(o.center.y - hy - clear) - 1),
      j1 = Math.min(NY - 1, gy(o.center.y + hy + clear) + 1)
    for (let j = j0; j <= j1; j++)
      for (let i = i0; i <= i1; i++) {
        const dx = Math.abs(wx(i) - o.center.x),
          dy = Math.abs(wy(j) - o.center.y)
        const d =
          o.shape === "circle"
            ? Math.hypot(dx, dy) - hx
            : Math.hypot(Math.max(0, dx - hx), Math.max(0, dy - hy))
        if (d < clear) cells.push(j * NX + i)
      }
    return cells
  }
  // res: the far-layer via-site reservation under a bus ball (via-in-pad only)
  type PadStamp = {
    t: Int32Array[]
    v: Int32Array
    f?: Int32Array[]
    res?: Int32Array[]
    cv?: number
  }
  const padKey = (p: Pt) => `${p.x.toFixed(3)},${p.y.toFixed(3)}`
  const padStamps = new Map<string, PadStamp>()
  const connPads = new Set<string>(
    origProblem.connections.flatMap((c: any) => c.pointsToConnect.map(padKey)),
  )
  // Via-in-pad is used only where it leaves the ball field passable: two neighbouring balls with
  // vias in their pads must still let a trace through between the vias. In a finer-pitch field (e.g. a
  // 0.4 mm perimeter band) a via in every pad walls off every layer under it, so those balls leave on
  // their pad layer or step out to a via beside the field instead.
  const inPadPitch = cfg.viaD + cfg.w + 2 * GAP - 1e-6
  const inPadOk = new Set<string>()
  if (cfg.allowViaInPad) {
    const cellOf = (x: number) => Math.floor(x / inPadPitch)
    const hash = new Map<string, any[]>()
    const pads = srj.obstacles.filter(
      (o: any) => !o.isCopperPour && o.layers.length === 1,
    )
    for (const o of pads) {
      const k = `${o.layers[0]}|${cellOf(o.center.x)},${cellOf(o.center.y)}`
      ;(hash.get(k) ?? hash.set(k, []).get(k)!).push(o)
    }
    for (const o of pads) {
      let crowded = false
      for (let dx = -1; dx <= 1 && !crowded; dx++)
        for (let dy = -1; dy <= 1 && !crowded; dy++)
          for (const q of hash.get(
            `${o.layers[0]}|${cellOf(o.center.x) + dx},${cellOf(o.center.y) + dy}`,
          ) ?? [])
            if (
              q !== o &&
              Math.hypot(q.center.x - o.center.x, q.center.y - o.center.y) <
                inPadPitch
            )
              crowded = true
      if (!crowded) inPadOk.add(padKey(o.center))
    }
  }
  // Centre cells of crowded ball pads (see inPadOk) where the pad's own net may still drop a costed via.
  // Such a via is checked exactly against the solid pads around it at the copper gap rather than the
  // wider via-to-pad stamp; anything else stamped there (frozen copper, pours, keepouts) still blocks it.
  // crowdOpen is raised while the owning net's pads are lifted.
  const crowdedV = new Uint8Array(NN),
    crowdOpen = new Uint8Array(NN)
  const solidPads = srj.obstacles.filter((o: any) => !o.isCopperPour)
  const viaClearsPads = (o: any) =>
    solidPads.every((q: any) => {
      if (q === o) return true
      const dx = Math.abs(q.center.x - o.center.x),
        dy = Math.abs(q.center.y - o.center.y),
        hx = Math.abs(q.width) / 2,
        hy = Math.abs(q.height) / 2
      if (dx > hx + 2 || dy > hy + 2) return true
      const d =
        q.shape === "circle"
          ? Math.hypot(dx, dy) - hx
          : Math.hypot(Math.max(0, dx - hx), Math.max(0, dy - hy))
      return d >= GAP + cfg.viaD / 2 + 0.006
    })
  for (const o of srj.obstacles) {
    const ls = o.layers
      .map((l: string) => LAYERS.indexOf(l))
      .filter((l: number) => l >= 0)
    const t = obstacleCells(o, C_TP),
      f = obstacleCells(o, C_TP + H),
      v = obstacleCells(o, C_VP)
    // without via-in-pad a net's own pad keeps vias out like any other pad
    // with via-in-pad a net's via may sit on the centre of its own pad, nowhere else inside the pad's clearance
    const k = padKey(o.center)
    const crowdedSite =
      cfg.allowViaInPad &&
      !inPadOk.has(k) &&
      connPads.has(k) &&
      ls.length === 1 &&
      Math.min(Math.abs(o.width), Math.abs(o.height)) >= cfg.viaD - 1e-9 &&
      viaClearsPads(o)
    if (crowdedSite) crowdedV[nodeOf(o.center)] = 1
    const st: PadStamp = {
      t: perLayer(() => new Int32Array(0)),
      v: new Int32Array(
        inPadOk.has(k) ? v.filter((q) => q === nodeOf(o.center)) : [],
      ),
      ...(crowdedSite ? { cv: nodeOf(o.center) } : {}),
    }
    for (const l of ls) {
      st.t[l] = new Int32Array(t)
      for (const c of t) staticT[l][c]++
      for (const c of f) staticF[l][c]++
    }
    for (const c of v) staticV[c]++
    if (!o.isCopperPour) for (const c of v) padV[c]++
    if (connPads.has(padKey(o.center)) && o.layers.includes("top"))
      padStamps.set(padKey(o.center), st)
  }
  // A via on the centre of a ball pad it fits inside lies within the pad, so on the pad's own layer
  // any copper that clears the pad clears the via too: there the pad's clearance is the via's, and
  // copper on that layer passing the ball must not also block its via site. Value: the pad's layer.
  const inPadSite = new Int8Array(NN).fill(-1)
  if (cfg.allowViaInPad)
    for (const o of srj.obstacles) {
      if (!padStamps.has(padKey(o.center)) || !inPadOk.has(padKey(o.center)))
        continue
      if (Math.min(Math.abs(o.width), Math.abs(o.height)) < cfg.viaD - 1e-9)
        continue
      const ls = o.layers
        .map((l: string) => LAYERS.indexOf(l))
        .filter((l: number) => l >= 0)
      if (ls.length === 1) inPadSite[nodeOf(o.center)] = ls[0]
    }
  // via-in-pad only: keep a via site under every bus ball free of other nets' copper on the far layer
  if (cfg.allowViaInPad)
    for (const c of origProblem.connections)
      for (const p of c.pointsToConnect) {
        const st = padStamps.get(padKey(p))
        if (!st || !inPadOk.has(padKey(p))) continue
        const cells = obstacleCells(
          { shape: "circle", center: p, width: cfg.viaD, height: cfg.viaD },
          GAP + cfg.w / 2 + 0.02,
        )
        st.res ??= perLayer(() => new Int32Array(0))
        for (let l = 1; l < NL; l++) {
          const have = new Set(st.t[l]),
            added = cells.filter((q) => !have.has(q))
          for (const q of added) staticT[l][q]++
          st.t[l] = Int32Array.from(new Set([...st.t[l], ...cells]))
          st.res[l] = Int32Array.from(new Set([...st.res[l], ...added]))
        }
      }
  const applyPad = (st: PadStamp, s: number) => {
    for (let l = 0; l < NL; l++) {
      for (const c of st.t[l]) staticT[l][c] += s
      if (st.f) for (const c of st.f[l]) staticF[l][c] += s
    }
    for (const c of st.v) staticV[c] += s
    if (st.cv !== undefined) crowdOpen[st.cv] -= s
  }
  // a terminal may be a pad or the end of supplied (fanout) copper on either signal layer
  const LOf = (p: any) => Math.max(0, LAYERS.indexOf(p.layer ?? "top"))
  const layerAllowed = (n: { bus?: any }, l: number) => {
    const allowed = cfg.layersByBus[n.bus?.busId]
    return !allowed || allowed.includes(LAYERS[l])
  }
  const termNode = (p: any) => nodeOf(p) + LOf(p) * NN

  // Areas a layer's signals must stay out of, e.g. where the adjacent plane is not their reference.
  for (const k of cfg.keepouts as {
    layer: string
    minX: number
    maxX: number
    minY: number
    maxY: number
  }[]) {
    const l = LAYERS.indexOf(k.layer)
    if (l < 0) continue
    for (
      let j = Math.max(0, gy(k.minY));
      j <= Math.min(NY - 1, gy(k.maxY));
      j++
    )
      for (
        let i = Math.max(0, gx(k.minX));
        i <= Math.min(NX - 1, gx(k.maxX));
        i++
      ) {
        staticT[l][j * NX + i]++
        staticF[l][j * NX + i]++
      }
  }

  // ---------- zone / lanes ----------
  const zXL = gx(cfg.zone[0]),
    zXR = gx(cfg.zone[1]),
    laneLen = (zXR - zXL) * P
  const inZone = (i: number) => i > zXL && i < zXR
  const rowsRange = cfg.zoneRows ?? [region.minY + 0.5, region.maxY - 0.5]
  const laneBlocked = LAYERS.map((name) => {
    const b = new Uint8Array(NY).fill(1)
    for (let j = gy(rowsRange[0]); j <= gy(rowsRange[1]); j++)
      if (j >= 0 && j < NY) b[j] = 0
    for (const o of srj.obstacles) {
      if (
        !o.layers.includes(name) ||
        o.center.x + o.width / 2 + C_TP < wx(zXL) ||
        o.center.x - o.width / 2 - C_TP > wx(zXR)
      )
        continue
      for (
        let j = Math.max(0, gy(o.center.y - o.height / 2 - C_TP));
        j <= Math.min(NY - 1, gy(o.center.y + o.height / 2 + C_TP));
        j++
      )
        b[j] = 1
    }
    return b
  })
  const occLane = LAYERS.map(() => new Uint16Array(NY)),
    histLane = LAYERS.map(() => new Float32Array(NY))
  const LP = 0.21,
    BW = LP,
    BG = LP,
    CH = 0.08 // single-trace bump width / gap / chamfer
  const PW = 0.5,
    PG = 0.5,
    PCH = 0.13,
    TRIM = 0.62,
    TRIM_LEN = 1.9 // pair bump width / gap / chamfer, trim amplitude and length
  const kSingle = Math.max(1, Math.floor((laneLen - 0.5) / (BW + BG))),
    kPair = Math.max(1, Math.floor((laneLen - TRIM_LEN - 0.9 + PG) / (PW + PG)))
  const bumpExtra = (a: number, ch = CH) => {
    const c = Math.min(ch, a / 2)
    return 2 * a - (8 - 4 * Math.SQRT2) * c
  }
  const bumpAmp = (e: number, ch = CH) =>
    e >= bumpExtra(2 * ch, ch)
      ? (e + (8 - 4 * Math.SQRT2) * ch) / 2
      : e / (2 - (4 - 2 * Math.SQRT2))
  const PAIR_MIN_AMP = 0.46,
    PAIR_MIN_EXTRA = bumpExtra(PAIR_MIN_AMP, PCH)

  // ---------- preloaded (frozen) copper ----------
  const preTraces: any[] = cfg.preloadedTraces ?? []
  const fixedLen = new Map<string, number>(),
    ownCopper = new Map<string, PadStamp[]>()
  const fixedOf = (name: string) => fixedLen.get(name) ?? 0
  const frozenLen = new Map<string, number>(),
    frozenPhys = new Map<string, number>()
  const routedNames = new Set<string>(srj.connections.map((c: any) => c.name))
  function collectCells(cells: number[], offs: number[]): number[] {
    const seen = new Set<number>()
    for (const c of cells) {
      const ci = c % NX,
        cj = (c / NX) | 0
      for (let k = 0; k < offs.length; k += 2) {
        const i = ci + offs[k],
          j = cj + offs[k + 1]
        if (i >= 0 && j >= 0 && i < NX && j < NY) seen.add(j * NX + i)
      }
    }
    return [...seen]
  }
  // exact frozen geometry: [ax, ay, bx, by, halfWidth] per layer, and [x, y, radius] for vias
  const frozenSegs: number[][][] = perLayer(() => []),
    frozenVias: number[][] = []
  // Frozen copper of matched signals routed by an earlier stage, with its spacing class in trace
  // widths: [ax, ay, bx, by, class] per layer.
  const frozenClassSegs: number[][][] = perLayer(() => [])
  const pairedNames = new Set<string>(
    (input.differentialPairs ?? []).flatMap((p: any) => p.connectionNames),
  )
  const busNames = new Set<string>(
    (input.buses ?? []).flatMap((b: any) => b.connectionNames),
  )
  const frozenClass = (name?: string): number =>
    !cfg.ddrSpacing || !name || routedNames.has(name)
      ? 0
      : pairedNames.has(name)
        ? cfg.ddrSpacing.pairToOthers
        : busNames.has(name)
          ? cfg.ddrSpacing.withinBus
          : 0
  {
    const pts: number[][] = perLayer(() => []),
      vias: number[] = []
    const segs = frozenSegs,
      viaGeo = frozenVias
    const blockRows = (l: number, x: number, y: number, r: number) => {
      if (x < wx(zXL) - 0.3 || x > wx(zXR) + 0.3) return
      for (
        let j = Math.max(0, Math.floor((y - r - Y0) / P));
        j <= Math.min(NY - 1, Math.ceil((y + r - Y0) / P));
        j++
      )
        laneBlocked[l][j] = 1
    }
    const inside = (x: number, y: number) =>
      x >= region.minX &&
      x <= region.maxX &&
      y >= region.minY &&
      y <= region.maxY
    for (const t of preTraces)
      for (let i = 0; i < t.route.length; i++) {
        const a = t.route[i]
        if (a.route_type === "via") {
          if (inside(a.x, a.y)) {
            vias.push(nodeOf(a))
            viaGeo.push([a.x, a.y, (a.via_diameter ?? cfg.viaD) / 2])
            for (let l = 0; l < NL; l++) blockRows(l, a.x, a.y, R_TV)
          }
          continue
        }
        const b = t.route[i + 1],
          l = LAYERS.indexOf(a.layer)
        if (l < 0) continue
        const hw = (a.width ?? cfg.w) / 2
        if (!b || b.route_type !== "wire" || b.layer !== a.layer) {
          if (inside(a.x, a.y)) {
            pts[l].push(nodeOf(a))
            segs[l].push([a.x, a.y, a.x, a.y, hw])
          }
          continue
        }
        segs[l].push([a.x, a.y, b.x, b.y, hw])
        const spacing = frozenClass(t.connection_name)
        if (spacing) frozenClassSegs[l].push([a.x, a.y, b.x, b.y, spacing])
        const n = Math.max(
          1,
          Math.ceil(Math.hypot(b.x - a.x, b.y - a.y) / 0.02),
        )
        for (let k = 0; k <= n; k++) {
          const x = a.x + ((b.x - a.x) * k) / n,
            y = a.y + ((b.y - a.y) * k) / n
          if (!inside(x, y)) continue
          pts[l].push(nodeOf({ x, y }))
          blockRows(l, x, y, 0.23)
        }
      }
    // Supplied copper of a net being routed (its fanout): its length counts toward the net, and the
    // part next to the net's terminal must not block the net itself.
    const routed = new Map<string, any>(
      srj.connections.map((c: any) => [c.name, c]),
    )
    for (const t of preTraces) {
      const c = routed.get(t.connection_name)
      if (!c) continue
      const own: number[][] = perLayer(() => [])
      let len = 0
      for (let i = 0; i + 1 < t.route.length; i++) {
        const a = t.route[i],
          b = t.route[i + 1]
        if (
          a.route_type !== "wire" ||
          b.route_type !== "wire" ||
          a.layer !== b.layer
        )
          continue
        const l = LAYERS.indexOf(a.layer),
          d = Math.hypot(b.x - a.x, b.y - a.y)
        len += d
        if (l < 0) continue
        const n = Math.max(1, Math.ceil(d / 0.02))
        for (let k = 0; k <= n; k++) {
          const x = a.x + ((b.x - a.x) * k) / n,
            y = a.y + ((b.y - a.y) * k) / n
          if (
            inside(x, y) &&
            c.pointsToConnect.some(
              (q: any) =>
                LAYERS[l] === (q.layer ?? "top") &&
                Math.hypot(q.x - x, q.y - y) < cfg.ownCopperRadius,
            )
          )
            own[l].push(nodeOf({ x, y }))
        }
      }
      fixedLen.set(c.name, (fixedLen.get(c.name) ?? 0) + len)
      if (own.every((o) => !o.length)) continue
      const pad = P * 0.71,
        cells = (ids: number[], offs: number[]) =>
          Int32Array.from(collectCells([...new Set(ids)], offs))
      const st: PadStamp = {
        t: own.map((o) => cells(o, disk(0.225 + pad))),
        f: own.map((o) => cells(o, disk(0.225 + H + pad))),
        v: cells(own.flat(), disk(R_TV + pad)),
      }
      ownCopper.set(c.name, [...(ownCopper.get(c.name) ?? []), st])
    }
    // Bus members already routed in an earlier stage (frozen copper of a net not routed here): the
    // window of their bus must still take in their lengths, since the bus's skew is measured against them.
    // Their length is the one this router matches to: each layer at its delay, each via at its barrel.
    for (const t of preTraces) {
      if (routed.has(t.connection_name)) continue
      let len = 0
      for (let i = 0; i < t.route.length; i++) {
        const a = t.route[i],
          b = t.route[i + 1]
        if (a.route_type === "via")
          len += viaEq(LAYERS.indexOf(a.from_layer), LAYERS.indexOf(a.to_layer))
        else if (b?.route_type === "wire" && a.layer === b.layer)
          len +=
            Math.hypot(b.x - a.x, b.y - a.y) *
            (LD[LAYERS.indexOf(a.layer)] ?? 1)
      }
      frozenLen.set(t.connection_name, (frozenLen.get(t.connection_name) ?? 0) + len)
      let phys = 0
      for (let i = 0; i + 1 < t.route.length; i++) {
        const a = t.route[i],
          b = t.route[i + 1]
        if (a.route_type === "wire" && b.route_type === "wire" && a.layer === b.layer)
          phys += Math.hypot(b.x - a.x, b.y - a.y)
      }
      frozenPhys.set(t.connection_name, (frozenPhys.get(t.connection_name) ?? 0) + phys)
    }
    // Keep a short straight corridor ahead of every supplied-copper terminal (a fanout exit) for its
    // own net, as the via site under a ball is kept: otherwise an earlier net's via lands in front of it.
    for (const c of origProblem.connections)
      for (const q of c.pointsToConnect) {
        const l = LOf(q)
        if (padStamps.has(padKey(q))) continue // a ball has its via site instead
        let prev: any = null,
          touching = 0
        for (const t of preTraces) {
          if (t.connection_name !== c.name) continue
          const r = t.route,
            near = (p: any) =>
              p.route_type === "wire" && Math.hypot(p.x - q.x, p.y - q.y) < 2e-3
          if (near(r.at(-1))) {
            prev = r.at(-2)
            touching++
          } else if (near(r[0])) {
            prev = r[1]
            touching++
          }
        }
        if (
          !prev ||
          touching !== 1 ||
          Math.hypot(q.x - prev.x, q.y - prev.y) < 1e-6
        )
          continue // already routed onward: nothing to keep
        const d = Math.hypot(q.x - prev.x, q.y - prev.y),
          ux = (q.x - prev.x) / d,
          uy = (q.y - prev.y) / d,
          ids: number[] = []
        const vids: number[] = [] // vias stay clear a little further out, so a neighbour can still step aside where the corridors end
        for (let sd = 0; sd <= cfg.exitReserve + cfg.exitViaFree; sd += 0.02) {
          const x = q.x + ux * sd,
            y = q.y + uy * sd
          if (!inside(x, y)) continue
          vids.push(nodeOf({ x, y }))
          if (sd <= cfg.exitReserve) ids.push(nodeOf({ x, y }))
        }
        const pad = P * 0.71,
          uniq = [...new Set(ids)],
          e: Int32Array = new Int32Array(0)
        const tC = Int32Array.from(collectCells(uniq, disk(0.225 + pad))),
          fC = Int32Array.from(collectCells(uniq, disk(0.225 + H + pad))),
          vC = Int32Array.from(
            collectCells([...new Set(vids)], disk(R_TV + pad)),
          )
        const st: PadStamp = {
          t: LAYERS.map((_, layer) => (layer === l ? tC : e)),
          f: LAYERS.map((_, layer) => (layer === l ? fC : e)),
          v: vC,
        }
        applyPad(st, +1)
        if (routed.has(c.name))
          ownCopper.set(c.name, [...(ownCopper.get(c.name) ?? []), st])
      }
    const m = new Uint8Array(NN)
    const stampSet = (
      cells: number[],
      offs: number[],
      dst: Uint8Array,
      skip?: (c: number) => boolean,
    ) => {
      m.fill(0)
      for (const c of new Set(cells)) {
        const ci = c % NX,
          cj = (c / NX) | 0
        for (let k = 0; k < offs.length; k += 2) {
          const i = ci + offs[k],
            j = cj + offs[k + 1]
          if (i >= 0 && j >= 0 && i < NX && j < NY) m[j * NX + i] = 1
        }
      }
      for (let c = 0; c < NN; c++) if (m[c] && !skip?.(c)) dst[c]++
    }
    // Frozen copper is stamped from its exact geometry, as pads are: a cell is blocked when a trace
    // (or via) centred on it would come closer than the clearance to the frozen copper. Snapping the
    // copper to cells first and padding for the snap error closed every channel whose clearance is
    // exact on the grid, such as one trace between two 0.65 mm-pitch plane vias.
    const EPS = 0.006
    const raster = (
      shapes: number[][],
      reach: (s: number[]) => number,
      dst: Uint8Array,
      skip?: (c: number) => boolean,
    ) => {
      m.fill(0)
      for (const g of shapes) {
        const seg = g.length === 5,
          [ax, ay] = g,
          bx = seg ? g[2] : ax,
          by = seg ? g[3] : ay,
          r = reach(g)
        const i0 = Math.max(0, Math.floor((Math.min(ax, bx) - r - X0) / P)),
          i1 = Math.min(NX - 1, Math.ceil((Math.max(ax, bx) + r - X0) / P)),
          j0 = Math.max(0, Math.floor((Math.min(ay, by) - r - Y0) / P)),
          j1 = Math.min(NY - 1, Math.ceil((Math.max(ay, by) + r - Y0) / P))
        const dx = bx - ax,
          dy = by - ay,
          L2 = dx * dx + dy * dy
        for (let j = j0; j <= j1; j++)
          for (let i = i0; i <= i1; i++) {
            const x = wx(i),
              y = wy(j)
            const t = L2
              ? Math.max(0, Math.min(1, ((x - ax) * dx + (y - ay) * dy) / L2))
              : 0
            if (Math.hypot(x - ax - t * dx, y - ay - t * dy) < r)
              m[j * NX + i] = 1
          }
      }
      for (let c = 0; c < NN; c++) if (m[c] && !skip?.(c)) dst[c]++
    }
    const trTr = (g: number[]) => g[4] + cfg.w / 2 + GAP + EPS,
      viaTr = (g: number[]) => g[2] + cfg.w / 2 + GAP + EPS,
      trVia = (g: number[]) => g[4] + cfg.viaD / 2 + GAP + EPS,
      viaVia = (g: number[]) =>
        Math.max(
          g[2] + cfg.viaD / 2 + GAP,
          // hole to hole: frozen holes are taken as this router's
          cfg.viaHole + (srj.minViaHoleEdgeToViaHoleEdgeClearance ?? 0.24),
        ) + EPS
    for (let l = 0; l < NL; l++) {
      raster(segs[l], trTr, staticT[l])
      raster(viaGeo, viaTr, staticT[l])
      raster(segs[l], (g) => trTr(g) + H, staticF[l])
      raster(viaGeo, (g) => viaTr(g) + H, staticF[l])
      raster(segs[l], trVia, staticV, (c) => inPadSite[c] === l)
    }
    raster(viaGeo, viaVia, staticV)
    if (preTraces.length) log(`preloaded ${preTraces.length} frozen traces`)
  }

  // ---------- nets ----------
  type Net = {
    id: string
    kind: "single" | "fat" | "stub"
    label: string
    /** its last unbounded search found no path at all (not even one in conflict) */
    noPath?: boolean
    bus?: any
    src: number
    dst: number
    ownPads: PadStamp[]
    ignore: Net[]
    /** a pair member's stub: the partner's stub at the same end, kept only at plain trace clearance */
    siblings?: Net[]
    viaCost: number
    lenWeight: number
    above: number
    below: number
    path?: number[]
    laneAt?: number
    laneLayer?: number
    stamp?: {
      t: Int32Array[]
      f: Int32Array[]
      v: Int32Array
      /** reserved return-path stitching sites: [via cell, encoded site or -1, ...] */
      stitch: number[]
      /** the return-path capacitor serving each layer change that wants one */
      caps: number[]
      lane?: [number, number, number]
      /** the trace copper at plain clearance (equal to t where no spacing class applies) */
      tThin?: Int32Array[]
      viaKeep?: number[]
    }
    base?: number
    /** base at the net's first evaluation (see evaluate) */
    baseFirst?: number
    /** consecutive routes that ran out of search budget (each doubles the next one's) */
    capHits?: number
    /** evaluations this net was over its window, and the shortest length it had then */
    overSeen?: number
    overMin?: number
    target?: number
    top?: number
    lo?: number
    // single: the connection; fat: the pair; stub: member connection and end index
    conn?: any
    pair?: PairInfo
    member?: 0 | 1
    end?: 0 | 1
    exact?: Pt
    fatLayer?: number
    /** centreline corners ("x,y") where a member's outer mitre would cut into another net's clearance */
    bevel?: [Set<string>, Set<string>]
    /** member ends ([member][0 front, 1 back]) whose straight run from the stub's via would cut into
     * another net's clearance: those keep the stub to its end instead (see joinMember) */
    keepStub?: [[boolean, boolean], [boolean, boolean]]
    /** the pressure this net routes under, as a share of the board's (see cfg.overPrivilege) */
    presMul?: number
    active?: boolean
    cong?: number
    exactVias?: number
    stuckRounds?: number
    ideal?: { y: number; layer: number } | null
  }
  type PairInfo = {
    conns: [any, any]
    fat: Net
    stubs: Net[]
    G: [Pt, Pt]
    d: [Pt, Pt]
    M: [[Pt, Pt], [Pt, Pt]]
    leftMember: number
    bus?: any
    twisted: boolean
    termLayer: number
    /** the ways out in order of preference, the one in use, and how to switch to another */
    picks?: { c: [any, any]; score: number }[]
    pickAt?: number
    applyPick?: (k: number) => void
    stubless?: number
  }
  const busOf = (n: string) =>
    (srj.buses ?? []).find((b: any) => b.connectionNames.includes(n))
  const oct = (a: Pt, b: Pt) => {
    const dx = Math.abs(a.x - b.x),
      dy = Math.abs(a.y - b.y)
    return Math.max(dx, dy) + (Math.SQRT2 - 1) * Math.min(dx, dy)
  }
  const sortedPads = (c: any): [Pt, Pt] =>
    [...c.pointsToConnect].sort((a: Pt, b: Pt) => a.x - b.x) as [Pt, Pt] // [far-left chip, right chip]
  const nets: Net[] = [],
    pairs: PairInfo[] = []
  const inPair = new Set<string>(
    (srj.differentialPairs ?? []).flatMap((p: any) => p.connectionNames),
  )
  const viaCostOf = (bus: any) => cfg.viaCostByBus[bus?.busId] ?? cfg.viaCost
  for (const c of srj.connections) {
    if (inPair.has(c.name)) continue
    const pads = sortedPads(c),
      bus = busOf(c.name)
    nets.push({
      id: c.name,
      kind: "single",
      label: label(c.name),
      bus,
      conn: c,
      src: termNode(pads[0]),
      dst: termNode(pads[1]),
      ownPads: [
        ...pads.map((p) => padStamps.get(padKey(p))!).filter(Boolean),
        ...(ownCopper.get(c.name) ?? []),
      ],
      ignore: [],
      viaCost: viaCostOf(bus),
      lenWeight: 1,
      above: 2,
      below: 0,
    })
  }
  const allPads = srj.obstacles.filter((o: any) => o.layers.includes("top"))
  const partnerReservation = (pad: Pt): PadStamp[] => {
    const res = padStamps.get(padKey(pad))?.res
    return res?.some((r) => r.length)
      ? [{ t: res, v: new Int32Array(0) }]
      : []
  }
  // Gather points already given to pairs. Two pairs must not share one: pairs leaving the same ball
  // row through the far layer would otherwise both gather on the same spot past the ball field.
  const claimedG: Pt[] = [],
    gSlot = 2 * H + cfg.w + 3 * cfg.w // one pair width plus 3W to the next pair
  const gClash = (g: Pt) =>
    claimedG.some((q) => Math.hypot(q.x - g.x, q.y - g.y) < gSlot - 1e-9)
  const gOnPad = (g: Pt) =>
    allPads.some(
      (o: any) =>
        Math.hypot(o.center.x - g.x, o.center.y - g.y) <
        o.width / 2 + C_TP + H,
    )
  /** Slide a gather point sideways (across its leaving direction) to the nearest free slot. */
  const freeG = (g: Pt, dir: Pt): Pt => {
    if (!gClash(g)) return g
    const side = { x: -dir.y, y: dir.x }
    for (let k = 1; k <= 12; k++)
      for (const sg of [1, -1]) {
        const q = {
          x: g.x + side.x * sg * k * gSlot,
          y: g.y + side.y * sg * k * gSlot,
        }
        if (!gClash(q) && !gOnPad(q)) return q
      }
    return g
  }
  /** Two balls of a pair that stand one behind the other along the exit direction `dir` (t: direction
   * of travel along the pair): the rear member must pass the front ball on a side with room for a trace.
   * Returns the member that has to be on the left of t, or -1 when either side (or neither) will do. */
  const inlineLeft = (a: Pt, b: Pt, dir: Pt, t: Pt): number => {
    const along = (p: Pt) => p.x * dir.x + p.y * dir.y
    const frontIsA = along(a) > along(b)
    const front = frontIsA ? a : b,
      rearPad = frontIsA ? b : a,
      rear = frontIsA ? 1 : 0
    const left = { x: -t.y, y: t.x }
    const l = LOf(rearPad)
    const own = padStamps.get(padKey(rearPad))
    if (own) applyPad(own, -1)
    // On the routing grid: can a trace leave the rear ball and get beside the front ball on this side
    // without passing the front ball on the other side? (a breadth-first search over the free cells)
    const D8 = [1, 0, 1, 1, 0, 1, -1, 1, -1, 0, -1, -1, 0, -1, 1, -1]
    const passes = (sg: number) => {
      const R = Math.ceil(1.6 / P)
      const fi = gx(front.x),
        fj = gy(front.y)
      const start = nodeOf(rearPad)
      const seen = new Set<number>([start])
      const queue = [start]
      while (queue.length) {
        const c = queue.shift()!
        const ci = c % NX,
          cj = (c / NX) | 0
        const q = { x: wx(c % NX), y: wy((c / NX) | 0) },
          u = { x: q.x - front.x, y: q.y - front.y },
          al = u.x * dir.x + u.y * dir.y,
          sd = (u.x * left.x + u.y * left.y) * sg
        if (al >= 0.05 && sd > 0) return true
        for (let k = 0; k < 16; k += 2) {
          const ni = ci + D8[k],
            nj = cj + D8[k + 1]
          if (ni < 0 || nj < 0 || ni >= NX || nj >= NY) continue
          if (Math.abs(ni - fi) > R || Math.abs(nj - fj) > R) continue
          const n2 = nj * NX + ni
          if (seen.has(n2) || staticT[l][n2]) continue
          const p2 = { x: wx(ni), y: wy(nj) },
            v = { x: p2.x - front.x, y: p2.y - front.y }
          // the other side of the front ball, level with it or beyond: passing there is the wrong side
          if ((v.x * left.x + v.y * left.y) * sg < 0 && v.x * dir.x + v.y * dir.y > -0.05) continue
          seen.add(n2)
          queue.push(n2)
        }
      }
      return false
    }
    const L = passes(1),
      Rt = passes(-1)
    if (own) applyPad(own, +1)
    if (process.env.INLINE_DEBUG) console.log("INLINE", JSON.stringify(front), "rear", rear, "passes L/R", L, Rt)
    return L === Rt ? -1 : L ? rear : 1 - rear
  }
  /** Whether a trace can get from pad `p` to point `g` on the routing grid, round the static copper only
   * (its own pad lifted); a gather point no member can reach is no way out for the pair. */
  const reachesOnGrid = (p: Pt, g: Pt): boolean => {
    const l = LOf(p)
    const own = padStamps.get(padKey(p))
    if (own) applyPad(own, -1)
    const D8 = [1, 0, 1, 1, 0, 1, -1, 1, -1, 0, -1, -1, 0, -1, 1, -1]
    const R = Math.ceil((Math.hypot(g.x - p.x, g.y - p.y) + 1.5) / P)
    const pi = gx(p.x),
      pj = gy(p.y),
      ti = gx(g.x),
      tj = gy(g.y)
    const start = nodeOf(p)
    const seen = new Set<number>([start])
    const queue = [start]
    let ok = false
    while (queue.length && !ok) {
      const c = queue.shift()!
      const ci = c % NX,
        cj = (c / NX) | 0
      if (Math.abs(ci - ti) <= 1 && Math.abs(cj - tj) <= 1) ok = true
      for (let k = 0; k < 16 && !ok; k += 2) {
        const ni = ci + D8[k],
          nj = cj + D8[k + 1]
        if (ni < 0 || nj < 0 || ni >= NX || nj >= NY) continue
        if (Math.abs(ni - pi) > R || Math.abs(nj - pj) > R) continue
        const n2 = nj * NX + ni
        if (seen.has(n2) || staticT[l][n2]) continue
        seen.add(n2)
        queue.push(n2)
      }
    }
    if (own) applyPad(own, +1)
    return ok
  }
  /** Which member is on the left of t when leaving this way: by the balls' sideways offset, unless they
   * stand (nearly) one behind the other, when the room beside the front ball decides (inlineLeft). */
  const INLINE_TOL = 0.12
  const sideOf = (a: Pt, b: Pt, dir: Pt, t: Pt, cr: number): number => {
    if (Math.abs(cr) < INLINE_TOL) {
      const il = inlineLeft(a, b, dir, t)
      if (il >= 0) return il
    }
    return cr > 1e-9 ? 0 : cr < -1e-9 ? 1 : -1
  }
  for (const pr of srj.differentialPairs ?? []) {
    const conns = pr.connectionNames.map((n: string) =>
      srj.connections.find((c: any) => c.name === n),
    ) as [any, any]
    const pads = conns.map(sortedPads) as [[Pt, Pt], [Pt, Pt]]
    const G: Pt[] = [],
      d: Pt[] = [],
      M: [Pt, Pt][] = [],
      cands: { d: Pt; g: Pt; score: number; left: number }[][] = [[], []],
      interior: { d: Pt; g: Pt; score: number; left: number }[][] = [[], []]
    for (const e of [0, 1]) {
      const a = pads[0][e],
        b = pads[1][e],
        mid = { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 },
        other = {
          x: (pads[0][1 - e].x + pads[1][1 - e].x) / 2,
          y: (pads[0][1 - e].y + pads[1][1 - e].y) / 2,
        }
      // leave the pads in the free direction that heads most toward the other chip
      for (const dir of [
        { x: 1, y: 0 },
        { x: -1, y: 0 },
        { x: 0, y: 1 },
        { x: 0, y: -1 },
      ]) {
        const reach =
          Math.max(
            (a.x - mid.x) * dir.x + (a.y - mid.y) * dir.y,
            (b.x - mid.x) * dir.x + (b.y - mid.y) * dir.y,
          ) +
          0.7 +
          (padStamps.has(padKey(a)) ? 0 : cfg.exitReserve + cfg.exitPairGather)
        const g = { x: mid.x + dir.x * reach, y: mid.y + dir.y * reach }
        let blocked = false
        for (const o of allPads) {
          if (padKey(o.center) === padKey(a) || padKey(o.center) === padKey(b))
            continue
          for (let s = 0.2; s <= reach + 0.9 && !blocked; s += 0.1) {
            const q = { x: mid.x + dir.x * s, y: mid.y + dir.y * s }
            if (
              Math.hypot(q.x - o.center.x, q.y - o.center.y) <
              o.width / 2 + C_TP + H
            )
              blocked = true
          }
        }
        let score = (other.x - mid.x) * dir.x + (other.y - mid.y) * dir.y
        if (blocked) {
          // An interior ball pair has no free way out as a pair on the pad layer. Its members leave
          // one by one (on the pad layer between balls, or down a via in or beside their pads), so
          // gather the pair just outside the ball field in this direction; used only when no
          // direction is free (below).
          const near = allPads.filter(
            (o: any) =>
              padKey(o.center) !== padKey(a) &&
              padKey(o.center) !== padKey(b) &&
              Math.abs(
                (o.center.x - mid.x) * -dir.y + (o.center.y - mid.y) * dir.x,
              ) <
                o.width / 2 + C_TP + H,
          )
          let last = 0
          for (const o of near) {
            const along =
              (o.center.x - mid.x) * dir.x + (o.center.y - mid.y) * dir.y
            if (along > 0) last = Math.max(last, along + o.width / 2 + C_TP + H)
          }
          const out = last + 0.7
          const gOut = { x: mid.x + dir.x * out, y: mid.y + dir.y * out }
          const t = e === 0 ? dir : { x: -dir.x, y: -dir.y },
            cr = t.x * (a.y - mid.y) - t.y * (a.x - mid.x)
          interior[e].push({
            d: dir,
            g: gOut,
            score: score - out,
            left: sideOf(a, b, dir, t, cr),
          })
          continue
        }
        // which member is on the left of the direction of travel (end 0 -> end 1) when leaving this way; -1: either
        const t = e === 0 ? dir : { x: -dir.x, y: -dir.y },
          cr = t.x * (a.y - mid.y) - t.y * (a.x - mid.x)
        cands[e].push({
          d: dir,
          g,
          score,
          left: sideOf(a, b, dir, t, cr),
        })
      }
      // a way out whose gather point either member cannot reach on the grid is no way out
      for (const list of [cands[e], interior[e]]) {
        const ok = list.filter((c) => reachesOnGrid(a, c.g) && reachesOnGrid(b, c.g))
        if (ok.length) list.splice(0, list.length, ...ok)
      }
      if (!cands[e].length) cands[e] = interior[e]
      if (!cands[e].length)
        throw Error(
          `pair ${label(conns[0].name)}: no free direction to leave its pads at end ${e}`,
        )
    }
    // Leaving a ball pair the other way round swaps which member is on the left, so pick the two
    // directions that agree: a pair whose ends disagree needs one member to cross the other on a via.
    let pick: { c: [any, any]; score: number } | null = null
    const picks: { c: [any, any]; score: number }[] = []
    for (const c0 of cands[0])
      for (const c1 of cands[1]) {
        const twisted = c0.left >= 0 && c1.left >= 0 && c0.left !== c1.left
        const clashes = (gClash(c0.g) ? 1 : 0) + (gClash(c1.g) ? 1 : 0)
        const score =
          c0.score +
          c1.score -
          (twisted ? cfg.pairTwistCost : 0) -
          clashes * cfg.pairTwistCost
        picks.push({ c: [c0, c1], score })
        if (!pick || score > pick.score) pick = { c: [c0, c1], score }
      }
    picks.sort((x, y) => y.score - x.score)
    if (process.env.PICK_DEBUG && label(conns[0].name).includes(process.env.PICK_DEBUG))
      console.log("PICK", label(conns[0].name), JSON.stringify(cands.map((cs) => cs.map((c) => ({ d: c.d, score: +c.score.toFixed(2), left: c.left, clash: gClash(c.g) })))), "chosen", JSON.stringify(pick!.c.map((c) => c.d)))
    for (const c of pick!.c) {
      const g = freeG(c.g, c.d)
      claimedG.push(g)
      G.push({ x: wx(gx(g.x)), y: wy(gy(g.y)) })
      d.push(c.d)
    }
    // An unavoidable twist is undone at a ball end (it has via sites), never in front of fanout exits,
    // where the crossing via would wall in the neighbouring exits.
    const exitEnd = [0, 1].map((e) => !padStamps.has(padKey(pads[0][e])))
    const lead = exitEnd[1] && !exitEnd[0] ? 1 : 0
    const leftMember =
      pick!.c[lead].left >= 0
        ? pick!.c[lead].left
        : pick!.c[1 - lead].left >= 0
          ? pick!.c[1 - lead].left
          : 0
    for (const e of [0, 1]) {
      const t = e === 0 ? d[0] : { x: -d[1].x, y: -d[1].y },
        left = { x: -t.y, y: t.x }
      const ml = { x: G[e].x + left.x * H, y: G[e].y + left.y * H },
        mr = { x: G[e].x - left.x * H, y: G[e].y - left.y * H }
      M.push(leftMember === 0 ? [ml, mr] : [mr, ml])
    }
    const bus = busOf(conns[0].name)
    const inner = (e: number) =>
      nodeOf({
        x: G[e].x + d[e].x * cfg.pairLead,
        y: G[e].y + d[e].y * cfg.pairLead,
      })
    const fat: Net = {
      id: `pair:${conns[0].name}`,
      kind: "fat",
      label: `${label(conns[0].name)}+${label(conns[1].name)}`,
      bus,
      src: inner(0),
      dst: inner(1),
      ownPads: conns.flatMap((c: any) => ownCopper.get(c.name) ?? []),
      ignore: [],
      viaCost: Infinity,
      lenWeight: 1,
      above: 12,
      below: 12,
    }
    const info: PairInfo = {
      twisted:
        pick!.c[0].left >= 0 &&
        pick!.c[1].left >= 0 &&
        pick!.c[0].left !== pick!.c[1].left,
      termLayer: LOf(pads[0][0]),
      conns,
      fat,
      stubs: [],
      G: G as [Pt, Pt],
      d: d as [Pt, Pt],
      M: M as any,
      leftMember,
      bus,
    }
    fat.pair = info
    for (const m of [0, 1] as const)
      for (const e of [0, 1] as const) {
        const pad = pads[m][e]
        const st: Net = {
          id: `stub:${conns[m].name}:${e}`,
          kind: "stub",
          label: `${label(conns[m].name)}.${e ? "cpu" : "ram"}`,
          bus,
          src: termNode(pad),
          dst: nodeOf(M[e][m]),
          exact: M[e][m],
          ownPads: [
            ...[padStamps.get(padKey(pad))!].filter(Boolean),
            ...(ownCopper.get(conns[m].name) ?? []),
            // The partner's far-layer via-site reservation guards that ball against other nets.
            // A pair shares one via budget, so a member may pass under its partner's ball: where
            // the two balls stand one behind the other this is the rear member's only straight way out.
            ...partnerReservation(pads[1 - m][e]),
          ],
          ignore: [fat],
          viaCost: cfg.stubViaCost,
          lenWeight: 3,
          above: 0,
          below: 0,
          pair: info,
          member: m,
          end: e,
          conn: conns[m],
        }
        info.stubs.push(st)
        fat.ignore.push(st)
      }
    // The two members' stubs at one end run side by side at the pair's gap into the centreline: the
    // spacing other copper keeps from a pair does not hold between its own members (their clearance from
    // each other is judged on the drawn members, see membersClear).
    for (const st of info.stubs)
      for (const o of info.stubs)
        if (o !== st && o.end === st.end) (st.siblings ??= []).push(o)
    info.picks = picks
    info.pickAt = 0
    const asked = cfg.pickByPair[conns[0].name]
    info.applyPick = (k: number) => {
      const p = picks[k]
      const G2: Pt[] = [],
        d2: Pt[] = []
      for (const c of p.c) {
        const g = freeG(c.g, c.d)
        G2.push({ x: wx(gx(g.x)), y: wy(gy(g.y)) })
        d2.push(c.d)
      }
      const lm =
        p.c[lead].left >= 0 ? p.c[lead].left : p.c[1 - lead].left >= 0 ? p.c[1 - lead].left : 0
      const M2: [Pt, Pt][] = []
      for (const e of [0, 1]) {
        const t = e === 0 ? d2[0] : { x: -d2[1].x, y: -d2[1].y },
          left = { x: -t.y, y: t.x }
        const ml = { x: G2[e].x + left.x * H, y: G2[e].y + left.y * H },
          mr = { x: G2[e].x - left.x * H, y: G2[e].y - left.y * H }
        M2.push(lm === 0 ? [ml, mr] : [mr, ml])
      }
      info.G = G2 as [Pt, Pt]
      info.d = d2 as [Pt, Pt]
      info.M = M2 as any
      info.leftMember = lm
      info.twisted = p.c[0].left >= 0 && p.c[1].left >= 0 && p.c[0].left !== p.c[1].left
      info.pickAt = k
      const L = fat.fatLayer ?? 0
      const inner2 = (e: number) =>
        nodeOf({ x: G2[e].x + d2[e].x * cfg.pairLead, y: G2[e].y + d2[e].y * cfg.pairLead })
      fat.src = inner2(0) + L * NN
      fat.dst = inner2(1) + L * NN
      fat.exactVias = undefined
      for (const st of info.stubs) {
        st.dst = nodeOf(M2[st.end!][st.member!])
        st.exact = M2[st.end!][st.member!]
      }
    }
    if (asked && asked < picks.length) info.applyPick(asked)
    pairs.push(info)
    nets.push(fat, ...info.stubs)
  }
  // length priority from slack: nets close to their maximum get the direct lanes
  // Criticality: a timing-tight class feels congestion less, so it keeps its direct routes and the
  // classes with slack are the ones that move out of a contested area.
  for (const n of nets) {
    n.cong = cfg.congestionByBus[n.bus?.busId] ?? 1
    n.exactVias = cfg.exactViasByBus[n.bus?.busId]
  }
  for (const n of nets) {
    if (n.kind === "stub") continue
    const ends: [Pt, Pt] =
      n.kind === "single" ? sortedPads(n.conn) : [n.pair!.G[0], n.pair!.G[1]]
    const fixed =
      n.kind === "single"
        ? fixedOf(n.conn.name)
        : Math.max(...n.pair!.conns.map((c: any) => fixedOf(c.name)))
    const slack =
      (cfg.busWindow?.[n.bus?.busId]?.[1] ?? n.bus?.maxLength ?? 1e9) -
      oct(ends[0], ends[1]) -
      fixed
    n.lenWeight = Math.max(
      cfg.minWeight,
      Math.min(cfg.weightMax, cfg.slackK / Math.max(slack, 0.1)),
    )
    if (n.kind === "fat") n.lenWeight = Math.max(n.lenWeight, cfg.pairWeight)
  } // pairs are the most timing-critical: they get the direct route

  // ---------- dynamic occupancy ----------
  const occT = LAYERS.map(() => new Uint8Array(NN)),
    occF = LAYERS.map(() => new Uint8Array(NN)),
    occV = new Uint8Array(NN)
  const histT = LAYERS.map(() => new Float32Array(NN)),
    histV = new Float32Array(NN)
  /** price of priced copper (cfg.avoidTraces) per cell, per layer and for vias; every net pays it */
  const avoidT = LAYERS.map(() => new Float32Array(NN)),
    avoidV = new Float32Array(NN)
  /** during an endgame try: per mm, the price of the routes the nets still to be placed would take
   * alone (see finishInner), so a net placed before them leaves them their way where it can */
  let lookT: Float32Array[] | null = null
  // Ball fields: the pads' extent of every package that carries a matched signal, on its ball layers
  const fieldT: Float32Array[] | null = cfg.fieldCost > 0 ? LAYERS.map(() => new Float32Array(NN)) : null
  if (fieldT) {
    const matchedIds = new Set<string>(
      origProblem.connections
        .filter((c: any) => pairedNames.has(c.name) || busNames.has(c.name))
        .flatMap((c: any) => [c.name, ...(c.pointsToConnect ?? []).flatMap((p: any) => [p.pointId, p.pcb_port_id])])
        .filter(Boolean),
    )
    const byComponent = new Map<string, any[]>()
    for (const o of srj.obstacles ?? [])
      if (o.componentId) byComponent.set(o.componentId, [...(byComponent.get(o.componentId) ?? []), o])
    for (const pads of byComponent.values()) {
      if (pads.length < 16 || !pads.some((o: any) => (o.connectedTo ?? []).some((id: string) => matchedIds.has(id)))) continue
      const x0 = Math.min(...pads.map((o: any) => o.center.x)),
        x1 = Math.max(...pads.map((o: any) => o.center.x)),
        y0 = Math.min(...pads.map((o: any) => o.center.y)),
        y1 = Math.max(...pads.map((o: any) => o.center.y))
      // on every layer: the vias are through vias, so copper under the field on any layer takes the
      // dogbone sites of the balls it passes
      for (let c = 0; c < NN; c++) {
        const x = wx(c % NX), y = wy((c / NX) | 0)
        if (x > x0 && x < x1 && y > y0 && y < y1) for (let l = 0; l < NL; l++) fieldT[l][c] = cfg.fieldCost
      }
    }
  }
  // the price of each cell for each territory group's nets (see cfg.territories)
  const terrT: Float32Array[][] = []
  const groupOfName = new Map<string, number>()
  if (cfg.territories.length > 1 && cfg.territoryCost > 0 && cfg.territories.every((t) => t.routes?.length)) {
    // Each layer is divided between the groups where they would route alone: a cell belongs to the
    // group whose lone copper on that layer is nearest (a multi-source search over the grid), and a net
    // pays territoryCost per mm in another group's part. Two groups whose balls interleave at a package
    // edge leave it each on its own side of the line half way between their lone routes.
    const reach = Math.max(1, Math.round(cfg.territoryReachMm / P))
    const G = cfg.territories.length
    const owner = LAYERS.map(() => new Int8Array(NN).fill(-1)),
      dist = LAYERS.map(() => new Int32Array(NN).fill(-1))
    const used = LAYERS.map(() => new Set<number>())
    const queues = LAYERS.map(() => [] as number[])
    const seed = (l: number, c: number, g: number) => {
      if (dist[l][c] === 0) { if (owner[l][c] !== g) owner[l][c] = -2; return } // shared lone copper: nobody's
      dist[l][c] = 0
      owner[l][c] = g
      queues[l].push(c)
    }
    cfg.territories.forEach((t, g) => {
      for (const n of t.nets) groupOfName.set(n, g)
      for (const tr of t.routes ?? []) {
        const r = tr.route ?? []
        for (let k = 0; k + 1 < r.length; k++) {
          const a = r[k], b = r[k + 1]
          if (a.route_type !== "wire" || b.route_type !== "wire" || a.layer !== b.layer) continue
          const l = LAYERS.indexOf(a.layer)
          if (l < 0) continue
          used[l].add(g)
          const d = Math.hypot(b.x - a.x, b.y - a.y), steps = Math.max(1, Math.ceil(d / (P / 2)))
          for (let s = 0; s <= steps; s++) {
            const x = a.x + ((b.x - a.x) * s) / steps, y = a.y + ((b.y - a.y) * s) / steps
            if (x < X0 || y < Y0 || x > wx(NX - 1) || y > wy(NY - 1)) continue
            seed(l, nodeOf({ x, y }), g)
          }
        }
      }
    })
    for (let l = 0; l < NL; l++) {
      const q = queues[l], D = dist[l], O = owner[l]
      for (let h = 0; h < q.length; h++) {
        const c = q[h], i = c % NX, j = (c / NX) | 0
        if (D[c] >= reach) continue
        for (const [di, dj] of [[1, 0], [-1, 0], [0, 1], [0, -1]]) {
          const ni = i + di, nj = j + dj
          if (ni < 0 || nj < 0 || ni >= NX || nj >= NY) continue
          const n2 = nj * NX + ni
          if (D[n2] >= 0) continue
          D[n2] = D[c] + 1
          O[n2] = O[c]
          q.push(n2)
        }
      }
    }
    for (let g = 0; g < G; g++)
      terrT.push(
        LAYERS.map((_, l) => {
          const a = new Float32Array(NN)
          if (used[l].size < 2 || !used[l].has(g)) return a
          for (let c = 0; c < NN; c++) if (owner[l][c] >= 0 && owner[l][c] !== g) a[c] = cfg.territoryCost
          return a
        }),
      )
  } else if (cfg.territories.length > 1 && cfg.territoryCost > 0) {
    const inside = (h: { x: number; y: number }[], x: number, y: number) => {
      let sgn = 0
      for (let k = 0; k < h.length; k++) {
        const a = h[k],
          b = h[(k + 1) % h.length]
        const c = (b.x - a.x) * (y - a.y) - (b.y - a.y) * (x - a.x)
        if (Math.abs(c) < 1e-12) continue
        const sg = c > 0 ? 1 : -1
        if (sgn && sg !== sgn) return false
        sgn = sg
      }
      return true
    }
    const inHull = cfg.territories.map(() => new Uint8Array(NN))
    for (let c = 0; c < NN; c++) {
      const x = wx(c % NX),
        y = wy((c / NX) | 0)
      cfg.territories.forEach((t, g) => {
        if (t.hull.length >= 3 && inside(t.hull, x, y)) inHull[g][c] = 1
      })
    }
    cfg.territories.forEach((t, g) => {
      for (const n of t.nets) groupOfName.set(n, g)
      const a = new Float32Array(NN)
      for (let c = 0; c < NN; c++) {
        if (inHull[g][c]) continue
        for (let h = 0; h < inHull.length; h++)
          if (h !== g && inHull[h][c]) {
            a[c] = cfg.territoryCost
            break
          }
      }
      terrT.push(LAYERS.map(() => a))
    })
  }
  const mark = new Uint32Array(NN)
  let markGen = 0
  function collect(cells: number[], offs: number[]): number[] {
    markGen++
    const out: number[] = []
    for (const c of cells) {
      const ci = c % NX,
        cj = (c / NX) | 0
      for (let k = 0; k < offs.length; k += 2) {
        const i = ci + offs[k],
          j = cj + offs[k + 1]
        if (i < 0 || j < 0 || i >= NX || j >= NY) continue
        const q = j * NX + i
        if (mark[q] !== markGen) {
          mark[q] = markGen
          out.push(q)
        }
      }
    }
    return out
  }
  const union = (...lists: number[][]) => Int32Array.from(new Set(lists.flat()))
  /** reserved stitching sites (encoded, see stitchSites) and how many routed nets hold each */
  const stitchHeld = new Map<number, number>()
  // priced copper: per mm crossed it costs avoidCost more, like the history of a congested cell
  if (cfg.avoidTraces?.length) {
    const price = cfg.avoidCost / P
    const mark = (x: number, y: number, l: number) => {
      if (x < X0 || y < Y0 || x > wx(NX - 1) || y > wy(NY - 1)) return
      const c = nodeOf({ x, y })
      for (const q of collect([c], D.thinT)) avoidT[l][q] = price
      for (const q of collect([c], D.viaT)) avoidV[q] = price
    }
    for (const t of cfg.avoidTraces) {
      const r = t.route ?? []
      for (let k = 0; k < r.length; k++) {
        const a = r[k]
        if (a.route_type === "via") { for (let l = 0; l < NL; l++) mark(a.x, a.y, l); continue }
        const b = r[k + 1]
        if (!b || b.route_type !== "wire" || b.layer !== a.layer) continue
        const l = LAYERS.indexOf(a.layer)
        if (l < 0) continue
        const d = Math.hypot(b.x - a.x, b.y - a.y), steps = Math.max(1, Math.ceil(d / (P / 2)))
        for (let s = 0; s <= steps; s++) {
          const x = a.x + ((b.x - a.x) * s) / steps, y = a.y + ((b.y - a.y) * s) / steps
          mark(x, y, l)
          if (cfg.avoidCrossLayers > 0 && !(x < X0 || y < Y0 || x > wx(NX - 1) || y > wy(NY - 1))) {
            const c = nodeOf({ x, y }), cross = price * cfg.avoidCrossLayers
            for (let l2 = 0; l2 < NL; l2++)
              if (l2 !== l) for (const q of collect([c], D.thinT)) if (avoidT[l2][q] < cross) avoidT[l2][q] = cross
          }
        }
      }
    }
  }
  function stampNet(n: Net, s: number) {
    if (!n.stamp) return
    for (let l = 0; l < NL; l++) {
      for (const c of n.stamp.t[l]) occT[l][c] += s
      for (const c of n.stamp.f[l]) occF[l][c] += s
    }
    for (const c of n.stamp.v) occV[c] += s
    for (const k of n.stamp.caps) capLoad[k] += s
    // A stitching site is held by every net that reserved it, and stamped once, as a via: one via of
    // the reference net serves all the layer changes within its reach.
    for (const site of new Set(
      n.stamp.stitch.filter((coded, k) => k % 2 && coded >= 0),
    )) {
      const held = (stitchHeld.get(site) ?? 0) + s
      if (held) stitchHeld.set(site, held)
      else stitchHeld.delete(site)
      if (held !== (s > 0 ? 1 : 0)) continue
      const at = [site % NN]
      for (let l = 0; l < NL; l++) {
        for (const c of collect(at, D.viaT)) occT[l][c] += s
        for (const c of collect(at, D.viaF)) occF[l][c] += s
      }
      for (const c of collect(at, D.viaV)) occV[c] += s
    }
    if (n.stamp.lane) {
      const [l, a, b] = n.stamp.lane
      for (let j = Math.max(0, a); j <= Math.min(NY - 1, b); j++)
        occLane[l][j] += s
    }
  }
  // Breakout regions (each package carrying a routed signal, grown by its ball pitch, and every
  // supplied fanout of one): there escapes run between balls at the copper clearance; outside them a
  // DDR signal keeps its spacing class from the others.
  let breakoutMask: Uint8Array | null = null
  const breakouts = () => {
    if (breakoutMask) return breakoutMask
    const inBreakout = (breakoutMask = new Uint8Array(NN))
    // the ball fields of every matched signal, as the spacing check draws them
    const names = new Set<string>(
      origProblem.connections
        .filter((c: any) => pairedNames.has(c.name) || busNames.has(c.name))
        .flatMap((c: any) => [
          c.name,
          c.source_trace_id,
          ...(c.pointsToConnect ?? []).flatMap((p: any) => [p.pointId, p.pcb_port_id]),
        ])
        .filter(Boolean),
    )
    const boxes: { x0: number; x1: number; y0: number; y1: number }[] = []
    const byComponent = new Map<string, any[]>()
    for (const o of srj.obstacles ?? [])
      if (o.componentId)
        byComponent.set(o.componentId, [...(byComponent.get(o.componentId) ?? []), o])
    for (const pads of byComponent.values()) {
      if (!pads.some((o: any) => (o.connectedTo ?? []).some((id: string) => names.has(id)))) continue
      let pitch = Infinity
      for (const a of pads)
        for (const b of pads) {
          const d = Math.hypot(a.center.x - b.center.x, a.center.y - b.center.y)
          if (d > 1e-6) pitch = Math.min(pitch, d)
        }
      const grow =
        cfg.ddrSpacing!.breakoutMarginMm ?? (Number.isFinite(pitch) ? pitch : 0)
      boxes.push({
        x0: Math.min(...pads.map((o: any) => o.center.x - o.width / 2)) - grow,
        x1: Math.max(...pads.map((o: any) => o.center.x + o.width / 2)) + grow,
        y0: Math.min(...pads.map((o: any) => o.center.y - o.height / 2)) - grow,
        y1: Math.max(...pads.map((o: any) => o.center.y + o.height / 2)) + grow,
      })
    }
    // the escapes supplied with the board, not copper an earlier stage routed (that keeps its class)
    for (const t of srj.traces ?? []) {
      if (![t.connection_name, t.source_trace_id].some((id: string) => names.has(id))) continue
      const grow = cfg.w + GAP
      boxes.push({
        x0: Math.min(...t.route.map((p: any) => p.x)) - grow,
        x1: Math.max(...t.route.map((p: any) => p.x)) + grow,
        y0: Math.min(...t.route.map((p: any) => p.y)) - grow,
        y1: Math.max(...t.route.map((p: any) => p.y)) + grow,
      })
    }
    for (let c = 0; c < NN; c++) {
      const q = { x: wx(c % NX), y: wy((c / NX) | 0) }
      if (boxes.some((b) => q.x >= b.x0 && q.x <= b.x1 && q.y >= b.y0 && q.y <= b.y1))
        inBreakout[c] = 1
    }
    return inBreakout
  }
  // Matched signals an earlier stage routed are frozen copper: outside the breakouts the signals
  // routed here keep their spacing class from them, centre to centre, as they do from each other.
  // (only for a stage that routes matched signals: the spacing classes are theirs)
  if (
    cfg.ddrSpacing &&
    frozenClassSegs.some((segs) => segs.length) &&
    srj.connections.some((c: any) => pairedNames.has(c.name) || busNames.has(c.name))
  ) {
    const inBreakout = breakouts()
    const hit = new Uint8Array(NN)
    const keepClear = (
      segs: number[][],
      reach: (spacing: number) => number,
      dst: Uint8Array,
      lanes?: Uint8Array,
    ) => {
      hit.fill(0)
      // cut into short pieces: a piece is judged inside or outside the breakouts by its own nearest point
      const pieces: number[][] = []
      for (const [ax, ay, bx, by, spacing] of segs) {
        const k = Math.max(1, Math.ceil(Math.hypot(bx - ax, by - ay) / P))
        for (let q = 0; q < k; q++)
          pieces.push([ax + ((bx - ax) * q) / k, ay + ((by - ay) * q) / k, ax + ((bx - ax) * (q + 1)) / k, ay + ((by - ay) * (q + 1)) / k, spacing])
      }
      for (const [ax, ay, bx, by, spacing] of pieces) {
        // a straight step between two clear nodes (up to a diagonal) cuts into the disk by its sagitta
        const r0 = reach(spacing),
          half = (P * Math.SQRT2) / 2,
          r = r0 + r0 - Math.sqrt(Math.max(0, r0 * r0 - half * half)),
          dx = bx - ax,
          dy = by - ay,
          L2 = dx * dx + dy * dy
        const i0 = Math.max(0, Math.floor((Math.min(ax, bx) - r - X0) / P)),
          i1 = Math.min(NX - 1, Math.ceil((Math.max(ax, bx) + r - X0) / P)),
          j0 = Math.max(0, Math.floor((Math.min(ay, by) - r - Y0) / P)),
          j1 = Math.min(NY - 1, Math.ceil((Math.max(ay, by) + r - Y0) / P))
        for (let j = j0; j <= j1; j++)
          for (let i = i0; i <= i1; i++) {
            const x = wx(i),
              y = wy(j)
            const t = L2
              ? Math.max(0, Math.min(1, ((x - ax) * dx + (y - ay) * dy) / L2))
              : 0
            if (Math.hypot(x - ax - t * dx, y - ay - t * dy) < r) {
              // copper that has left the breakouts keeps its class from every node, also from one
              // still inside a breakout: the spacing is the frozen signal's as much as the other's
              const fx = (ax + t * dx - X0) / P,
                fy = (ay + t * dy - Y0) / P
              const cl = (v: number, n: number) => Math.max(0, Math.min(n - 1, v))
              // outside as soon as any node around the point is (the box edge falls between nodes)
              const out =
                !inBreakout[cl(Math.floor(fy), NY) * NX + cl(Math.floor(fx), NX)] ||
                !inBreakout[cl(Math.floor(fy), NY) * NX + cl(Math.ceil(fx), NX)] ||
                !inBreakout[cl(Math.ceil(fy), NY) * NX + cl(Math.floor(fx), NX)] ||
                !inBreakout[cl(Math.ceil(fy), NY) * NX + cl(Math.ceil(fx), NX)]
              if (out) hit[j * NX + i] = 2
              else if (!hit[j * NX + i]) hit[j * NX + i] = 1
            }
          }
      }
      for (let c = 0; c < NN; c++)
        if (hit[c] === 2 || (hit[c] && !inBreakout[c])) {
          dst[c]++
          // a tuning lane runs a row straight across the zone, past the search: the row is closed
          const i = c % NX
          if (lanes && !inBreakout[c] && i >= zXL && i <= zXR) lanes[(c / NX) | 0] = 1
        }
    }
    for (let l = 0; l < NL; l++) {
      keepClear(
        frozenClassSegs[l],
        (spacing) => spacing * cfg.w,
        staticT[l],
        laneBlocked[l],
      )
      keepClear(
        frozenClassSegs[l],
        () => cfg.ddrSpacing!.pairToOthers * cfg.w + H,
        staticF[l],
      )
    }
  }
  // stamps of a signal outside the breakouts at its spacing class, centre to centre
  const classStamp = (n: Net) => {
    if (!cfg.ddrSpacing) return null
    const factor =
      n.kind === "single" ? cfg.ddrSpacing.withinBus : cfg.ddrSpacing.pairToOthers
    const r = factor * cfg.w
    if (r <= cfg.w + GAP + 1e-9) return null
    return n.kind === "fat" ? disk(r + H + 1e-4) : disk(r + 1e-4)
  }
  // Rows a net keeps free on each side of its tuning lane. Two lanes whose reservations do not overlap
  // are 2 * margin + 1 rows apart: one copper pitch by default, the net's spacing class when the board
  // gives one (the zone between the packages lies outside every breakout).
  const laneMargin = (n: Net): number => {
    if (!cfg.ddrSpacing) return 2
    const spacing =
      (n.kind === "single"
        ? cfg.ddrSpacing.withinBus
        : cfg.ddrSpacing.pairToOthers) * cfg.w
    return Math.max(2, Math.ceil((spacing / P - 1) / 2))
  }
  function buildStamp(n: Net) {
    const tr: number[][] = perLayer(() => []),
      vias: number[] = [],
      path = n.path!
    for (let k = 0; k < path.length; k++) {
      const id = path[k],
        l = layerOf(id),
        c = id - l * NN
      tr[l].push(c)
      if (k && layerOf(path[k - 1]) !== l) vias.push(c)
    }
    // Each layer change reserves its stitching sites: one another net already holds, or else the
    // nearest clear of the other nets, and clear of the net's own copper either way.
    // stitch: [via cell, site or -1, ...].
    const stitch: number[] = []
    if (stitching && reservesStitching(n)) {
      const own = copperOf([n])
      const sites = stitchingOf(n)
      for (let k = 1; k < path.length; k++) {
        const a = layerOf(path[k - 1]),
          b = layerOf(path[k])
        if (a === b) continue
        const c = path[k] - b * NN
        const chosen = sites.choose(
          a,
          b,
          c,
          (site) => !stitchTouches(site, own.thin, own.wide),
          stitch.filter((coded, k) => k % 2 && coded >= 0),
        )
        if (!chosen) stitch.push(c, -1)
        else for (const coded of chosen) stitch.push(c, coded)
      }
    }
    const caps: number[] = []
    {
      const extra = new Map<number, number>()
      for (let k = 1; k < path.length; k++) {
        const a = layerOf(path[k - 1]),
          b = layerOf(path[k])
        if (a === b || !capDemand[a][b] || (n.kind === "single" && !n.bus)) continue
        const c = path[k] - b * NN
        for (const set of capDemand[a][b]!) {
          if (set[c] < 0) continue
          const { best } = leastLoaded(capSets[set[c]], extra)
          caps.push(best)
          extra.set(best, (extra.get(best) ?? 0) + 1)
        }
      }
    }
    const fat = n.kind === "fat"
    const spaced = classStamp(n)
    const inBreakout = spaced ? breakouts() : null
    const t = perLayer((l) =>
      spaced
        ? union(
            collect(tr[l].filter((c) => inBreakout![c]), fat ? D.fatT : D.thinT),
            collect(tr[l].filter((c) => !inBreakout![c]), spaced),
            collect(vias, D.viaT),
          )
        : union(collect(tr[l], fat ? D.fatT : D.thinT), collect(vias, D.viaT)),
    )
    const f = perLayer((l) =>
      union(collect(tr[l], fat ? D.fatF : D.thinF), collect(vias, D.viaF)),
    )
    const v = union(
      ...perLayer((l) =>
        collect(tr[l], fat ? D.fatV : D.trV).filter(
          (c) => inPadSite[c] !== l,
        ),
      ),
      collect(vias, D.viaV),
    )
    // the plain-clearance copper, for a pair's own other member (see siblings)
    const tThin = spaced
      ? perLayer((l) => union(collect(tr[l], fat ? D.fatT : D.thinT), collect(vias, D.viaT)))
      : t
    // the cells a trace may not enter beside this net's vias (kept against a pair partner everywhere)
    const viaKeep = collect(vias, D.viaT)
    n.stamp = { t, f, v, stitch, caps, tThin, viaKeep }
    if (n.laneAt !== undefined) {
      const row = ((path[n.laneAt] % NN) / NX) | 0
      const margin = laneMargin(n)
      n.stamp.lane = [
        n.laneLayer!,
        row - n.below - margin,
        row + n.above + margin,
      ]
    }
  }

  // ---------- return-path stitching sites ----------
  // keptRefs[a][b]: the reference nets a layer change between signal layers a and b keeps
  const keptRefs: string[][][] = LAYERS.map((a) =>
    LAYERS.map((b) => {
      const r = cfg.returnPath?.references
      return r ? (r[a] ?? []).filter((net) => (r[b] ?? []).includes(net)) : []
    }),
  )
  const stitchNets = [...new Set(keptRefs.flat(2))]
  /** Stitching sites of layer changes: for a via at cell c between layers a and b, a free via site
   * within reach for every kept reference net that has no via of its own there. Sites are judged
   * against the static copper (pads, frozen traces and vias); among those, a net takes the nearest
   * one clear of the other nets and of its own copper, and the negotiation keeps it clear afterwards,
   * as it does the signal's own via. A site is encoded as cell + NN * (index into stitchNets).
   */
  // A shared stitching site that other nets keep running into: its trace cells carry negotiation history.
  // Sharing it is then no longer free, so its holders can move to a clear site instead of the one net
  // that needs the channel having to move all of them at once.
  const stitchContest = (q: number) => {
    let h = 0
    for (let l = 0; l < NL; l++) h = Math.max(h, histT[l][q])
    return h
  }
  const contested = (q: number) => stitchContest(q) > 3 * cfg.histInc
  const stitchSites = (reachMm: number) => {
    // a signal via may be emitted at its pad's centre, up to a cell from its node
    const reach = reachMm - P
    // far enough for two vias, pad to pad and hole to hole
    const apart = R_VV + P
    const free = new Uint8Array(NN)
    for (let c = 0; c < NN; c++)
      free[c] =
        !staticV[c] && !inZone(c % NX) && staticT.every((t) => !t[c]) ? 1 : 0
    const served = stitchNets.map((net) => {
      const m = new Uint8Array(NN)
      const vias = preTraces
        .filter((t) => t.connection_name === net)
        .flatMap((t) => t.route.filter((a: any) => a.route_type === "via"))
      for (const a of vias) {
        const i0 = Math.max(0, Math.ceil((a.x - reach - X0) / P)),
          i1 = Math.min(NX - 1, Math.floor((a.x + reach - X0) / P)),
          j0 = Math.max(0, Math.ceil((a.y - reach - Y0) / P)),
          j1 = Math.min(NY - 1, Math.floor((a.y + reach - Y0) / P))
        for (let j = j0; j <= j1; j++)
          for (let i = i0; i <= i1; i++)
            if (Math.hypot(wx(i) - a.x, wy(j) - a.y) <= reach) m[j * NX + i] = 1
      }
      return m
    })
    const offs = disk(reach)
    const ring: number[][] = []
    for (let k = 0; k < offs.length; k += 2)
      if (Math.hypot(offs[k], offs[k + 1]) * P >= apart)
        ring.push([offs[k], offs[k + 1]])
    ring.sort((a, b) => Math.hypot(a[0], a[1]) - Math.hypot(b[0], b[1]))
    const NONE: number[] = []
    /** The sites of a via at c, or null when a reference has none. Without `own`, the nearest sites
     * the static copper leaves. With it (whether a site clears the net's own copper), a site within
     * reach that the net (`taken`) or another net already holds is shared; failing that the nearest
     * one clear of every net is taken, and failing that the nearest, left in conflict. */
    const choose = (
      a: number,
      b: number,
      c: number,
      own?: (site: number) => boolean,
      taken: number[] = [],
    ): number[] | null => {
      const nets = keptRefs[a][b]
      if (!nets.length) return NONE
      const ci = c % NX,
        cj = (c / NX) | 0,
        out: number[] = []
      for (const net of nets) {
        const index = stitchNets.indexOf(net)
        if (served[index][c]) continue
        const gap = (o: number, i: number, j: number) =>
          Math.hypot((o % NX) - i, (((o % NN) / NX) | 0) - j) * P
        const shared = taken.find(
          (o) => ((o / NN) | 0) === index && gap(o, ci, cj) <= reach,
        )
        if (shared !== undefined) {
          out.push(shared)
          continue
        }
        let first = -1,
          site = -1
        for (const [di, dj] of ring) {
          const i = ci + di,
            j = cj + dj
          if (i < 0 || j < 0 || i >= NX || j >= NY || !free[j * NX + i]) continue
          const q = j * NX + i
          if (own && stitchHeld.has(q + NN * index) && own(q) && !contested(q)) {
            site = q
            break
          }
          if ([...out, ...taken].some((o) => gap(o, i, j) < apart)) continue
          if (first < 0) first = q
          if (!own) break
          if (site < 0 && !occV[q] && own(q)) site = q
        }
        if (first < 0) return null
        out.push((site < 0 ? first : site) + NN * index)
      }
      return out
    }
    const memo = LAYERS.map(() => LAYERS.map(() => new Map<number, number[] | null>()))
    /** the nearest sites, whatever else is routed there: what the search prices a via by */
    const nearest = (a: number, b: number, c: number): number[] | null => {
      let known = memo[a][b].get(c)
      if (known === undefined) memo[a][b].set(c, (known = choose(a, b, c)))
      return known
    }
    /** What the search adds to a via at c for its stitching: for every reference that needs a site,
     * the congestion of the least congested one; Infinity when a reference has none. */
    const price = (a: number, b: number, c: number, pres: number): number => {
      if (!nearest(a, b, c)) return Infinity
      const ci = c % NX,
        cj = (c / NX) | 0
      let total = 0
      for (const net of keptRefs[a][b]) {
        const index = stitchNets.indexOf(net)
        if (served[index][c]) continue
        let best = Infinity
        for (const [di, dj] of ring) {
          const i = ci + di,
            j = cj + dj
          if (i < 0 || j < 0 || i >= NX || j >= NY) continue
          const q = j * NX + i
          if (!free[q]) continue
          // a site another net holds is shared at no cost, unless other copper keeps running into it
          const cost =
            stitchHeld.has(q + NN * index) && !contested(q)
              ? 0
              : histV[q] + pres * occV[q] + (contested(q) ? stitchContest(q) : 0)
          if (cost < best) best = cost
          if (!best) break
        }
        total += best
      }
      return total
    }
    return { choose, nearest, price }
  }
  // Signals reserve their sites while they negotiate. A pair's layer changes sit side by side at its
  // balls, where its members and its centreline leave no room to negotiate one: the pairs are routed
  // first, on a board still open, and are stitched from their finished copper (stitchReturnPaths).
  // a vendor that sets no stitching-via distance (TI) asks for none
  const stitching =
    cfg.returnPath?.stitchingViaMm && stitchNets.length
      ? stitchSites(cfg.returnPath.stitchingViaMm)
      : null
  // a net with its own reach (`stitchingViaMmByNet`) is priced and stitched by that reach
  const stitchingByReach = new Map<number, NonNullable<typeof stitching>>()
  const stitchingOf = (n: Net): NonNullable<typeof stitching> => {
    const reach = cfg.returnPath?.stitchingViaMmByNet?.[n.conn?.name]
    if (reach === undefined) return stitching!
    let sites = stitchingByReach.get(reach)
    if (!sites) stitchingByReach.set(reach, (sites = stitchSites(reach)))
    return sites
  }
  // ---------- return-path capacitors ----------
  // A layer change whose reference changes net wants, for every such reference, a capacitor from that plane
  // to one on the other side within reach; a capacitor serves signalViasPerCap layer changes. capDemand[a][b]
  // holds, per such reference, the set of capacitors within reach of each cell (-1: none), as an index into
  // capSets; capLoad counts the layer changes each capacitor serves now.
  const capDemand: (Int32Array[] | null)[][] = LAYERS.map(() => LAYERS.map(() => null))
  const capSets: number[][] = []
  let capLoad = new Int32Array(0)
  const capCapacity = cfg.returnPath?.signalViasPerCap ?? Infinity
  if (cfg.returnPath?.capReachMm) {
    const refs = cfg.returnPath.references
    const byComponent = new Map<string, any[]>()
    for (const o of srj.obstacles ?? [])
      if (o.componentId)
        byComponent.set(o.componentId, [...(byComponent.get(o.componentId) ?? []), o])
    const caps: { x: number; y: number; keys: Set<string> }[] = []
    for (const group of byComponent.values()) {
      const sites = [
        ...new Map(group.map((o: any) => [`${o.center.x},${o.center.y}`, o])).values(),
      ] as any[]
      if (sites.length !== 2) continue
      const keys = new Set<string>()
      for (const a of sites[0].connectedTo)
        for (const b of sites[1].connectedTo) if (a !== b) keys.add([a, b].sort().join("|"))
      if (keys.size)
        caps.push({
          x: (sites[0].center.x + sites[1].center.x) / 2,
          y: (sites[0].center.y + sites[1].center.y) / 2,
          keys,
        })
    }
    capLoad = new Int32Array(caps.length)
    const reach = cfg.returnPath.capReachMm
    const interned = new Map<string, number>()
    const demandOf = (keys: string[]) => {
      const lists = new Map<number, number[]>()
      caps.forEach((cap, k) => {
        if (!keys.some((key) => cap.keys.has(key))) return
        for (let j = Math.max(0, gy(cap.y - reach)); j <= Math.min(NY - 1, gy(cap.y + reach)); j++)
          for (let i = Math.max(0, gx(cap.x - reach)); i <= Math.min(NX - 1, gx(cap.x + reach)); i++)
            if (Math.hypot(wx(i) - cap.x, wy(j) - cap.y) <= reach) {
              const c = j * NX + i
              const list = lists.get(c)
              if (list) list.push(k)
              else lists.set(c, [k])
            }
      })
      const set = new Int32Array(NN).fill(-1)
      for (const [c, list] of lists) {
        const key = list.join(",")
        let index = interned.get(key)
        if (index === undefined) {
          index = capSets.length
          capSets.push(list)
          interned.set(key, index)
        }
        set[c] = index
      }
      return set
    }
    const byKeys = new Map<string, Int32Array>()
    for (let a = 0; a < NL; a++)
      for (let b = 0; b < NL; b++) {
        if (a === b) continue
        const from = refs[LAYERS[a]] ?? [],
          to = refs[LAYERS[b]] ?? []
        const demands: Int32Array[] = []
        for (const [side, other] of [
          [from, to],
          [to, from],
        ])
          for (const net0 of side)
            if (!other.includes(net0)) {
              const keys = other.map((n) => [net0, n].sort().join("|"))
              const id = keys.join("/")
              if (!byKeys.has(id)) byKeys.set(id, demandOf(keys))
              demands.push(byKeys.get(id)!)
            }
        if (demands.length) capDemand[a][b] = demands
      }
  }
  /** the least loaded capacitor of a set, counting the extra load `extra` (cap index -> count) */
  const leastLoaded = (set: number[], extra?: Map<number, number>) => {
    let best = set[0],
      load = Infinity
    for (const k of set) {
      const l = capLoad[k] + (extra?.get(k) ?? 0)
      if (l < load) (load = l), (best = k)
    }
    return { best, load }
  }
  /** price of a layer change at c between a and b for its return-path capacitors */
  const capPrice = (a: number, b: number, c: number) => {
    const demands = capDemand[a][b]
    if (!demands) return 0
    let cost = 0
    for (const set of demands) {
      const s = set[c]
      if (s < 0) cost += cfg.uncappedViaCost
      else {
        const { load } = leastLoaded(capSets[s])
        // a full capacitor is as good as none once the negotiation presses
        if (load >= capCapacity)
          cost += process.env.CAP_FIXED
            ? cfg.uncappedViaCost
            : Math.min(cfg.uncappedViaCost, presFac * (load - capCapacity + 1))
      }
    }
    return cost
  }
  const reservesStitching = (n: Net) => !!stitching && n.kind === "single"
  /** whether a via at `site` would touch the copper of `own`: path nodes of single traces and of pair centrelines */
  const stitchTouches = (site: number, thin: Set<number>, wide: Set<number>) =>
    (thin.size > 0 &&
      collect([site], D.viaT).some((q) =>
        LAYERS.some((_, l) => thin.has(q + l * NN)),
      )) ||
    (wide.size > 0 &&
      collect([site], D.viaF).some((q) =>
        LAYERS.some((_, l) => wide.has(q + l * NN)),
      ))
  const copperOf = (members: Net[]) => {
    const thin = new Set<number>(),
      wide = new Set<number>()
    for (const o of members)
      for (const id of o.path ?? []) (o.kind === "fat" ? wide : thin).add(id)
    return { thin, wide }
  }

  // ---------- A* ----------
  // search states: a grid copy per layer and per number of vias taken so far
  const VIA_STATES = cfg.maxViasPerSignal + 1
  const LEN = new Float32Array(NL * VIA_STATES * NN),
    Gs = new Float32Array(NL * VIA_STATES * NN),
    PAR = new Int32Array(NL * VIA_STATES * NN),
    SEEN = new Uint32Array(NL * VIA_STATES * NN),
    DONE = new Uint32Array(NL * VIA_STATES * NN),
    LANE = new Uint8Array(NL * VIA_STATES * NN)
  let gen = 0
  // A binary heap on typed arrays that grow by doubling: the search spends a third of its time here.
  class Heap {
    k = new Float64Array(1024)
    v = new Int32Array(1024)
    n = 0
    push(key: number, val: number) {
      if (this.n === this.k.length) {
        const k = new Float64Array(this.n * 2),
          v = new Int32Array(this.n * 2)
        k.set(this.k)
        v.set(this.v)
        this.k = k
        this.v = v
      }
      const k = this.k,
        v = this.v
      let i = this.n++
      while (i > 0) {
        const p = (i - 1) >> 1
        if (k[p] <= key) break
        k[i] = k[p]
        v[i] = v[p]
        i = p
      }
      k[i] = key
      v[i] = val
    }
    pop(): number {
      const k = this.k,
        v = this.v
      const top = v[0]
      const n = --this.n
      const key = k[n],
        val = v[n]
      if (n) {
        let i = 0
        for (;;) {
          let c = 2 * i + 1
          if (c >= n) break
          if (c + 1 < n && k[c + 1] < k[c]) c++
          if (k[c] >= key) break
          k[i] = k[c]
          v[i] = v[c]
          i = c
        }
        k[i] = key
        v[i] = val
      }
      return top
    }
    get size() {
      return this.n
    }
    clear() {
      this.n = 0
    }
  }
  const DIRS = [1, 0, 1, 1, 0, 1, -1, 1, -1, 0, -1, -1, 0, -1, 1, -1]
  let presFac = 0.5
  function laneCost(n: Net, l: number, row: number): number {
    const a = row - n.below,
      b = row + n.above
    if (a < 0 || b >= NY) return Infinity
    for (let j = a; j <= b; j++) if (laneBlocked[l][j]) return Infinity
    let occ = 0,
      h = 0
    const margin = laneMargin(n)
    for (
      let j = Math.max(0, a - margin);
      j <= Math.min(NY - 1, b + margin);
      j++
    ) {
      if (occLane[l][j] > occ) occ = occLane[l][j]
      h += histLane[l][j]
    }
    // an occupied lane is priced like a local crossing, not by its whole length: otherwise the lane
    // order freezes early and two nets that cross near a package can never swap lanes to undo it
    if (cfg.laneConflictLen === null)
      return (
        ((n.cong ?? 1) === 1
          ? laneLen * (1 + (n.lenWeight - 1) * LD[l] + h / (b - a + 5) + presFac * occ)
          : laneLen *
            (1 + (n.lenWeight - 1) * LD[l] + n.cong! * (h / (b - a + 5) + presFac * occ))) +
        laneOrderCost(n, l, row)
      )
    return (
      laneLen * (1 + (n.lenWeight - 1) * LD[l] + h / (b - a + 5)) +
      cfg.laneConflictLen * presFac * occ +
      laneOrderCost(n, l, row)
    )
  }
  // Fanout exits are a fixed, dense column in a fixed order. A net prefers the lane that lines up with
  // its own exit (spread out by `laneSpread`) on the exit's layer, so the nets leave the zone already
  // in exit order and the reordering happens on the open side, where vias are free.
  const exitTerms = origProblem.connections.flatMap((c: any) =>
    c.pointsToConnect.filter(
      (q: any) => !padStamps.has(padKey(q)) && q.x > wx(zXR),
    ),
  )
  const exitMidY = exitTerms.length
    ? (Math.min(...exitTerms.map((q: any) => q.y)) +
        Math.max(...exitTerms.map((q: any) => q.y))) /
      2
    : 0
  function laneOrderCost(n: Net, l: number, row: number): number {
    if (n.ideal === undefined) {
      const ts = (n.kind === "single" ? [n.conn] : n.pair!.conns).flatMap(
        (c: any) => c.pointsToConnect.filter((q: any) => exitTerms.includes(q)),
      )
      n.ideal = ts.length
        ? {
            y:
              exitMidY +
              (ts.reduce((s2: number, q: any) => s2 + q.y, 0) / ts.length -
                exitMidY) *
                cfg.laneSpread,
            layer: n.kind === "single" ? LOf(ts[0]) : -1,
          }
        : null
    }
    const planned = cfg.planLayerByNet[(n.kind === "single" ? n.conn : n.pair!.conns[0]).name]
    const offPlan = planned !== undefined && planned !== LAYERS[l] ? cfg.planLayerCost : 0
    if (!n.ideal) return offPlan
    return (
      offPlan +
      cfg.laneOrderCost * Math.abs(wy(row) - n.ideal.y) +
      (n.ideal.layer >= 0 && n.ideal.layer !== l ? cfg.laneLayerCost : 0)
    )
  }
  /** A pair lives on one layer end to end; try both and keep the cheaper (the far layer costs its members a via each end). */
  /** Longest path the search may return for a net: the top of its bus window (members of a pair also carry their stubs). */
  function capOf(n: Net): number {
    if (!cfg.lengthCap || n.kind === "stub") return Infinity
    const bus = n.bus,
      w = cfg.busWindow?.[bus?.busId]
    // with a delay model maxLength is physical: as a bound on delay it is only known loosely (the slowest
    // layer throughout, a barrel per via); the exact physical bound is judged in evaluate()
    const loose = (v: number) =>
      delayMode && !w
        ? v * Math.max(...LD) + cfg.maxViasPerSignal * viaEq(0, NL - 1)
        : v
    const top = w
      ? w[1]
      : bus?.minLength !== undefined
        ? loose(bus.maxLength - 0.05)
        : bus?.maxLength !== undefined
          ? loose(bus.maxLength - 0.02)
          : Infinity
    // A bus that states only a skew has no length bound of its own, but once its window is known that
    // window is one: a member far past it would only be sent back. Without a cap the search settles
    // congestion by detours of any length instead of having the neighbours yield.
    // (with a delay model a stated maxLength is only a loose bound on delay, so the window caps there too)
    if (bus && cfg.windowCap && n.top !== undefined && Number.isFinite(n.top) && n.kind === "single")
      return Math.min(top - 0.1, n.top + cfg.windowCapMargin) - fixedOf(n.conn.name)
    if (n.kind === "single") return top - 0.1 - fixedOf(n.conn.name)
    const pr = n.pair!,
      stubs = Math.max(
        ...[0, 1].map((m) =>
          pr.stubs[m * 2].path && pr.stubs[m * 2 + 1].path
            ? stubLen(pr.stubs[m * 2]) + stubLen(pr.stubs[m * 2 + 1])
            : 2.4,
        ),
      )
    return (
      top - stubs - 0.4 - Math.max(...pr.conns.map((c: any) => fixedOf(c.name)))
    )
  }
  const routeCapped = (n: Net) => {
    const cap = capOf(n)
    // in the endgame the window is a hard cap: a net that cannot keep it has no route there
    return (cap < Infinity && routeCore(n, cap)) || (!(cfg.windowCap && cap < Infinity) && routeCore(n, Infinity))
  }
  function route(n: Net): boolean {
    if (n.kind === "stub") {
      const L = n.pair!.fat.fatLayer ?? 0
      n.dst = (n.dst % NN) + L * NN
      // Off its balls' layer a pair's stubs each take exactly one via, so both members carry two. On
      // the balls' layer a stub may dip under a neighbouring ball within the signal's budget; a pair
      // left with unequal or over-budget members is moved off that layer (see pairViaBalance).
      n.exactVias = ((n.src / NN) | 0) === L ? undefined : 1
      return routeCore(n, Infinity)
    }
    if (n.kind !== "fat") return routeCapped(n)
    let best: {
      cost: number
      path: number[]
      laneAt?: number
      layer: number
    } | null = null
    // a twisted pair runs on the layer its terminals are NOT on: then each member changes layer once at
    // each end (equal via count) and the two members swap sides for free while one is above the other
    const term = n.pair!.termLayer
    const before = { fatLayer: n.fatLayer, src: n.src, dst: n.dst }
    for (const L of (n.pair!.twisted || n.exactVias === 2
      ? perLayer((l) => l).filter((l) => l !== term)
      : perLayer((l) => l)
    ).filter((l) => layerAllowed(n, l))) {
      n.fatLayer = L
      n.src = (n.src % NN) + L * NN
      n.dst = (n.dst % NN) + L * NN
      if (!routeCapped(n)) continue
      const cost =
        Gs[n.dst] + (L !== 0 ? cfg.pairFarLayerCost * n.lenWeight : 0)
      if (!best || cost < best.cost)
        best = { cost, path: n.path!, laneAt: n.laneAt, layer: L }
    }
    // no layer has a route: the pair keeps the layer its (stale) path is on, not the last one tried
    if (!best) {
      Object.assign(n, before)
      return false
    }
    n.fatLayer = best.layer
    n.path = best.path
    if (process.env.FAT_CHECK && layerOf(best.path[0]) !== best.layer) console.log("FATCHECK route", n.label, "layer", best.layer, "path layer", layerOf(best.path[0]), "ids", best.path.slice(0, 3))
    n.laneAt = best.laneAt
    n.laneLayer = best.layer
    n.src = (n.src % NN) + best.layer * NN
    n.dst = (n.dst % NN) + best.layer * NN
    return true
  }
  const heap = new Heap()
  /** Search nodes expanded so far: the router's measure of work done. */
  let expansions = 0
  let endgameWork = 0 // search work spent by the endgames (finish, reshortAlone), kept out of their budgets
  let statRoutes = 0, statExp = 0, statT = performance.now()
  // ---------- reachability ----------
  // Whether a single net's target can be reached at all: the moves of the search below with every
  // price left out, so only what no price can buy is tested (fixed copper, the via budget, stitching
  // sites that are all taken, blocked lanes). A plain breadth-first flood on a flat queue: a net with
  // no path is found out at a fraction of what the priced search spends proving the same. It allows
  // every move the search allows (the length cap is not applied), so "unreachable" is exact.
  const REACHED = new Uint32Array(NL * VIA_STATES * NN)
  let reachQueue = new Int32Array(1 << 16),
    reachGen = 0
  function reachable(n: Net, withStitching = true): boolean {
    reachGen++
    const maxV = Math.min(
      n.exactVias ?? cfg.maxViasPerSignal,
      cfg.maxViasPerSignal,
    )
    // a pair's centreline takes no via: its exactVias only chooses its layer (the stubs carry the vias)
    const exactV = n.exactVias !== undefined && n.kind !== "fat" ? maxV : -1
    const dstCell = n.dst % NN,
      stitched = withStitching && !!stitching && reservesStitching(n)
    let head = 0,
      tail = 0
    const visit = (id: number) => {
      if (REACHED[id] === reachGen) return
      REACHED[id] = reachGen
      if (tail === reachQueue.length) {
        const grown = new Int32Array(tail * 2)
        grown.set(reachQueue)
        reachQueue = grown
      }
      reachQueue[tail++] = id
    }
    visit(n.src)
    while (head < tail) {
      const id = reachQueue[head++]
      const st = (id / NN) | 0,
        l = st % NL,
        v = (st / NL) | 0,
        c = id - st * NN,
        i = c % NX,
        j = (c / NX) | 0
      if (id % (NN * NL) === n.dst && (exactV < 0 || v === exactV)) return true
      const sT = staticT[l]
      for (let d = 0; d < 16; d += 2) {
        const ni = i + DIRS[d],
          nj = j + DIRS[d + 1]
        if (ni < 0 || nj < 0 || ni >= NX || nj >= NY || inZone(ni)) continue
        const q = nj * NX + ni
        if (sT[q] && q !== dstCell) continue
        visit(q + st * NN)
      }
      if (
        n.viaCost < Infinity &&
        (!staticV[c] || (crowdOpen[c] && staticV[c] === padV[c])) &&
        !inZone(i) &&
        i !== zXL &&
        i !== zXR &&
        v < maxV
      )
        for (let l2 = 0; l2 < NL; l2++) {
          if (l2 === l || staticT[l2][c] || !layerAllowed(n, l2)) continue
          if (stitched && stitchingOf(n).price(l, l2, c, presFac) === Infinity)
            continue
          visit(c + (l2 + NL * (v + 1)) * NN)
        }
      if (i === zXL && !laneBlocked[l][j]) {
        const end = j * NX + zXR
        if (!staticT[l][end] && laneCost(n, l, j) < Infinity)
          visit(end + st * NN)
      }
    }
    return false
  }
  let bI0 = 0,
    bI1 = 0,
    bJ0 = 0,
    bJ1 = 0
  // the expansions a route started at (boxed and open search share one budget), and whether its last
  // search stopped for that budget rather than for want of a path
  let terrOf: Float32Array[] | null = null
  let routeExp0 = 0
  let capHit = false
  function routeCore(n: Net, cap: number): boolean {
    routeExp0 = expansions
    capHit = false
    // a net that ran out of budget last time searches with twice the budget, until it finds its way
    const base = routeStepCap
    if (base === cfg.negRouteSteps && n.capHits) routeStepCap = base * 2 ** Math.min(n.capHits, 6)
    try {
      return routeCoreBoth(n, cap)
    } finally {
      routeStepCap = base
      if (base === cfg.negRouteSteps) n.capHits = capHit ? (n.capHits ?? 0) + 1 : 0
    }
  }
  function routeCoreBoth(n: Net, cap: number): boolean {
    if (!(cfg.searchMargin > 0)) return routeCoreIn(n, cap, false)
    return routeCoreIn(n, cap, true) || (!capHit && routeCoreIn(n, cap, false))
  }
  function routeCoreIn(n: Net, cap: number, boxed: boolean): boolean {
    {
      const g = terrT.length
        ? groupOfName.get(n.pair ? n.pair.conns[0].name : n.conn.name)
        : undefined
      terrOf = g === undefined ? null : terrT[g]
    }
    // a net that had no path is asked the cheap question first
    if (n.kind === "single" && n.noPath && !reachable(n)) return false
    if (boxed) {
      const a = n.src % NN,
        b = n.dst % NN,
        ai = a % NX,
        aj = (a / NX) | 0,
        bi = b % NX,
        bj = (b / NX) | 0
      const m = Math.ceil(Math.max(cfg.searchMargin, Math.hypot(ai - bi, aj - bj) * P / 3) / P)
      bI0 = Math.min(ai, bi) - m
      bI1 = Math.max(ai, bi) + m
      bJ0 = Math.min(aj, bj) - m
      bJ1 = Math.max(aj, bj) + m
      // the box spans the lane band when the ends are on its two sides
      if (bI0 <= zXL && bI1 >= zXR) {
        bI0 = Math.min(bI0, zXL)
        bI1 = Math.max(bI1, zXR)
      }
    } else {
      bI0 = bJ0 = -1
      bI1 = bJ1 = 1 << 30
    }
    gen++
    statRoutes++
    const exp0 = expansions
    heap.clear()
    const fat = n.kind === "fat",
      stub = n.kind === "stub",
      cong = n.cong ?? 1,
      priced = cfg.avoidTraces.length > 0
    const sStat = fat ? staticF : staticT,
      sOcc = fat ? occF : occT
    // The search runs on a copy of the grid per layer and per via taken, so a signal never takes more
    // than its budget. A net with exactVias (a matched class carrying the same via barrels, or a
    // pair stub matching its partner) must arrive having taken exactly that many.
    const maxV = Math.min(
      n.exactVias ?? cfg.maxViasPerSignal,
      cfg.maxViasPerSignal,
    )
    // a pair's centreline takes no via: its exactVias only chooses its layer (the stubs carry the vias)
    const exactV = n.exactVias !== undefined && n.kind !== "fat" ? maxV : -1
    const flat = (id: number) => id % (NN * NL)
    const arrived = (id: number) =>
      flat(id) === n.dst &&
      (exactV < 0 || ((id / (NN * NL)) | 0) === exactV)
    const ti = (n.dst % NN) % NX,
      tj = ((n.dst % NN) / NX) | 0
    // lengths in the search are delays (mm of top-layer trace), as pathLen and the caps measure them: each
    // step weighted by its layer's delay, a via by its barrel; the estimate uses the fastest layer
    const oct2 = (id: number) => {
      const c = id % NN
      const dx = Math.abs((c % NX) - ti),
        dy = Math.abs(((c / NX) | 0) - tj)
      return (Math.max(dx, dy) + 0.4142 * Math.min(dx, dy)) * P * LDmin // in delay: physical * LDmin
    }
    // Congestion and the plain length are priced in mm of copper, as for any net; only the weight a net
    // carries above 1 (it ran over its length window) is priced in delay, so a net that must come back
    // within its window takes the faster layers and fewer barrels, and no other net is steered by delay.
    const extraW = n.lenWeight - 1
    const hPer = Math.max(1 / LDmin + extraW, cfg.hFloor / LDmin)
    const hfun = (id: number) => oct2(id) * hPer
    // equal-cost candidates: the one nearer the target first, so a plateau of ties is crossed, not flooded
    const TIE = cfg.astarFac
    Gs[n.src] = 0
    LEN[n.src] = 0
    SEEN[n.src] = gen
    PAR[n.src] = -1
    LANE[n.src] = 0
    heap.push(hfun(n.src), n.src)
    // a path that could no longer finish inside the net's length window is not expanded, so over-length
    // detours never appear: the net stays in conflict on its short route and the others have to yield
    const relax = (
      to: number,
      g: number,
      from: number,
      lane: number,
      len: number,
    ) => {
      const L = LEN[from] + len
      if (L + oct2(to) > cap) return
      {
        const cc = to % NN,
          ii = cc % NX,
          jj = (cc / NX) | 0
        if (ii < bI0 || ii > bI1 || jj < bJ0 || jj > bJ1) return
      }
      if (SEEN[to] !== gen || g < Gs[to] - 1e-9) {
        SEEN[to] = gen
        Gs[to] = g
        LEN[to] = L
        PAR[to] = from
        LANE[to] = lane
        heap.push(g + hfun(to) * TIE, to)
      }
    }
    let found = false,
      dstFound = -1
    while (heap.size) {
      if (expansions - routeExp0 > routeStepCap) {
        capHit = true
        break
      }
      const id = heap.pop()
      if (DONE[id] === gen) continue
      DONE[id] = gen
      expansions++
      if (arrived(id)) {
        found = true
        dstFound = id
        break
      }
      const st = (id / NN) | 0,
        l = st % NL,
        v = (st / NL) | 0,
        c = id - st * NN,
        i = c % NX,
        j = (c / NX) | 0,
        g = Gs[id]
      const sT = sStat[l],
        oT = sOcc[l],
        hT = histT[l],
        aT = priced ? avoidT[l] : null,
        lT = lookT ? lookT[l] : null,
        fT = fieldT ? fieldT[l] : null,
        tT = terrOf ? terrOf[l] : null
      for (let d = 0; d < 16; d += 2) {
        const ni = i + DIRS[d],
          nj = j + DIRS[d + 1]
        if (ni < 0 || nj < 0 || ni >= NX || nj >= NY || inZone(ni)) continue
        const q = nj * NX + ni
        if (sT[q] && q !== n.dst % NN) continue
        // a pair centreline never doubles back where it leaves or joins its terminals: the offset
        // members of a turn sharper than a right angle would fold into each other
        // (a straight reversal has no offset at all and is never allowed; `pairNoFold` also bans the 135 degree turn)
        if (fat && id === n.src) {
          const dd = DIRS[d] * n.pair!.d[0].x + DIRS[d + 1] * n.pair!.d[0].y
          if (
            cfg.pairNoFold
              ? dd < 0
              : dd < 0 &&
                DIRS[d] * n.pair!.d[0].y - DIRS[d + 1] * n.pair!.d[0].x === 0
          )
            continue
        }
        if (fat && q + l * NN === n.dst) {
          const dd = DIRS[d] * n.pair!.d[1].x + DIRS[d + 1] * n.pair!.d[1].y
          if (
            cfg.pairNoFold
              ? dd > 0
              : dd > 0 &&
                DIRS[d] * n.pair!.d[1].y - DIRS[d + 1] * n.pair!.d[1].x === 0
          )
            continue
        }
        const plen = DIRS[d] && DIRS[d + 1] ? P * Math.SQRT2 : P,
          len = plen * LD[l]
        relax(
          q + st * NN,
          g +
            len * extraW +
            (cong === 1
              ? plen * (1 + hT[q] + presFac * oT[q])
              : plen * (1 + cong * (hT[q] + presFac * oT[q]))) +
            (aT ? plen * aT[q] : 0) +
            (lT ? plen * lT[q] : 0) +
            (fT ? plen * fT[q] : 0) +
            (tT ? plen * tT[q] : 0),
          id,
          0,
          len,
        )
      }
      if (
        n.viaCost < Infinity &&
        (!staticV[c] || (crowdOpen[c] && staticV[c] === padV[c])) &&
        !inZone(i) &&
        i !== zXL &&
        i !== zXR &&
        v < maxV
      ) {
        const vc =
          g +
          n.viaCost +
          (crowdedV[c] ? cfg.crowdedViaInPadCost : 0) +
          0.5 * cong * (histV[c] + presFac * occV[c]) +
          (priced ? P * avoidV[c] : 0)
        for (let l2 = 0; l2 < NL; l2++) {
          if (l2 === l || staticT[l2][c] || !layerAllowed(n, l2)) continue
          // the return-path capacitors are for the matched signals (buses and pairs)
          const capCost = n.kind !== "single" || n.bus ? capPrice(l, l2, c) : 0
          // the layer change keeps its return path: its stitching sites are priced as its own via is
          let stitches = 0
          if (stitching && reservesStitching(n)) {
            stitches = 0.5 * cong * stitchingOf(n).price(l, l2, c, presFac)
            if (stitches === Infinity) continue
          }
          const barrel = viaEq(l, l2)
          relax(c + (l2 + NL * (v + 1)) * NN, vc + stitches + capCost + barrel * extraW, id, 0, barrel)
        }
      }
      if (!stub && i === zXL && !laneBlocked[l][j]) {
        const end = j * NX + zXR
        if (!sStat[l][end]) {
          const cst = laneCost(n, l, j)
          if (cst < Infinity) relax(end + st * NN, g + cst, id, 1, laneLen * LD[l])
        }
      }
    }
    if (process.env.LANE_STATS2 && expansions - exp0 > 100000) console.log(`ROUTE ${n.label} kind ${n.kind} found ${found} exp ${expansions - exp0} cap ${cap.toFixed(2)} direct ${oct2(n.src).toFixed(2)} lenW ${n.lenWeight} exactV ${n.exactVias} maxV ${maxV} len ${found ? LEN[dstFound].toFixed(2) : '-'} pres ${presFac.toFixed(1)}`)
    if (n.kind === "single" && cap === Infinity) n.noPath = !found
    if (!found) return false
    const path: number[] = []
    let laneTo = -1
    for (let id = dstFound; id !== -1; id = PAR[id]) {
      path.push(flat(id))
      if (LANE[id] && laneTo < 0) laneTo = flat(id)
    }
    path.reverse()
    // A path that comes back to within less than one clearance of itself (the search exempts a net from
    // its own copper) leaves a same-net sliver. The loop in between is pointless: join the two points
    // directly; the tuning lane gives the length back.
    if (!fat && cfg.unloop) {
      const thin = cfg.w + GAP + 0.02,
        nearVia = cfg.viaD / 2 + cfg.w / 2 + 0.11,
        nearPad = 0.2 + cfg.w / 2 + 0.11
      const Rmax = Math.ceil(Math.max(thin, nearVia, nearPad) / P)
      for (let guard = 0; guard < 60; guard++) {
        const at = new Map<number, number>()
        let cut: [number, number, number[]] | null = null
        const cum: number[] = [0],
          isVia: boolean[] = []
        for (let k = 0; k < path.length; k++) {
          at.set(path[k], k)
          if (k) {
            const u = xy(path[k - 1]),
              v2 = xy(path[k])
            cum.push(cum[k - 1] + Math.hypot(u.x - v2.x, u.y - v2.y))
          }
          isVia.push(
            (k > 0 && path[k - 1] >= NN !== path[k] >= NN) ||
              (k + 1 < path.length && path[k + 1] >= NN !== path[k] >= NN),
          )
        }
        const lane = laneTo >= 0 ? path.indexOf(laneTo) - 1 : -1,
          last = path.length - 1
        outer: for (let a = 0; a < path.length; a++) {
          const ida = path[a],
            la = layerOf(ida),
            ca = ida - la * NN,
            ai = ca % NX,
            aj = (ca / NX) | 0
          for (let dj = -Rmax; dj <= Rmax; dj++)
            for (let di = -Rmax; di <= Rmax; di++) {
              const bi = ai + di,
                bj = aj + dj
              if (bi < 0 || bj < 0 || bi >= NX || bj >= NY) continue
              const b = at.get(bj * NX + bi + la * NN)
              if (b === undefined || b - a < 2) continue
              const chord = Math.hypot(di, dj) * P,
                thr =
                  isVia[a] || isVia[b]
                    ? nearVia
                    : (a === 0 || b === last) && padStamps.size
                      ? nearPad
                      : thin
              if (chord >= thr || cum[b] - cum[a] < 1.2 * chord + 0.015)
                continue // only a real detour between two close points
              if (lane >= a && lane < b) continue
              const link: number[] = []
              let i = ai,
                j = aj,
                ok = true
              while (i !== bi || j !== bj) {
                i += Math.sign(bi - i)
                j += Math.sign(bj - j)
                if (i === bi && j === bj) break
                const q = j * NX + i
                if (
                  sStat[la][q] ||
                  inZone(i) ||
                  (!cfg.linkOnZoneEdge && (i === zXL || i === zXR))
                ) {
                  ok = false
                  break
                }
                link.push(q + la * NN)
              }
              if (!ok) continue
              cut = [a, b, link]
              break outer
            }
        }
        if (!cut) break
        path.splice(cut[0] + 1, cut[1] - cut[0] - 1, ...cut[2])
      }
    }
    // A trace leaves (and reaches) its own via or ball straight out: no curl inside the pad's clearance ring.
    if (!fat && cfg.unloop) {
      const ring = (pad: number) => pad + cfg.w / 2 + 0.1
      const straight = (a: number, b: number): number[] | null => {
        const la = layerOf(path[a]),
          ca = path[a] - la * NN,
          cb = path[b] - la * NN
        let i = ca % NX,
          j = (ca / NX) | 0
        const bi = cb % NX,
          bj = (cb / NX) | 0,
          link: number[] = []
        while (i !== bi || j !== bj) {
          i += Math.sign(bi - i)
          j += Math.sign(bj - j)
          if (i === bi && j === bj) break
          const q = j * NX + i
          if (
            sStat[la][q] ||
            inZone(i) ||
            (!cfg.linkOnZoneEdge && (i === zXL || i === zXR))
          )
            return null
          link.push(q + la * NN)
        }
        return link
      }
      for (let pass = 0; pass < 2; pass++) {
        // forward: leaving; second pass on the reversed path: arriving
        for (let a = 0; a < path.length - 2; a++) {
          const la = layerOf(path[a])
          const isTerm = a === 0,
            afterVia = a > 0 && layerOf(path[a - 1]) !== la
          if (!isTerm && !afterVia) continue
          const r = ring(isTerm ? 0.2 : cfg.viaD / 2),
            pa = xy(path[a])
          let b = a
          for (let k = a + 1; k < Math.min(path.length, a + 16); k++) {
            if (layerOf(path[k]) !== la) break
            const q = xy(path[k])
            if (Math.hypot(q.x - pa.x, q.y - pa.y) <= r + 1e-9) b = k
          }
          if (b - a < 2) continue
          const lane = laneTo >= 0 ? path.indexOf(laneTo) - 1 : -1
          if (lane >= a && lane < b) continue
          const link = straight(a, b)
          if (!link || link.length >= b - a - 1) continue
          path.splice(a + 1, b - a - 1, ...link)
        }
        path.reverse()
      }
    }
    n.path = path
    if (laneTo >= 0) {
      n.laneAt = path.indexOf(laneTo) - 1
      n.laneLayer = layerOf(laneTo)
    } else {
      n.laneAt = undefined
      n.laneLayer = undefined
    }
    return true
  }
  /** a sibling stub's spaced copper swapped for its plain-clearance copper (s = +1), or back (s = -1) */
  // Where the two stubs reach the pair's centreline they stand one pair pitch apart by construction,
  // closer than the grid's clearance disc allows: there the partner's copper is not held against the stub
  // (the members' clearance is judged on the drawn copper, see membersClear).
  const GATHER_FREE = 0.4
  function thinSiblings(n: Net, s: number) {
    if (!n.siblings?.length) return
    const g = xy(n.dst % NN)
    const far = (c: number) => {
      const q = xy(c)
      return Math.hypot(q.x - g.x, q.y - g.y) > GATHER_FREE
    }
    for (const o of n.siblings) {
      const st = o.stamp
      if (!st) continue
      const thin = st.tThin ?? st.t
      const keep = new Set(st.viaKeep ?? [])
      for (let l = 0; l < NL; l++) {
        for (const c of st.t[l]) occT[l][c] -= s
        // the partner's via is held against the stub everywhere; its trace only away from the gather point
        for (const c of thin[l]) if (far(c) || keep.has(c)) occT[l][c] += s
      }
    }
  }
  function withExemptions<T>(n: Net, fn: () => T): T {
    stampNet(n, -1)
    for (const o of n.ignore) stampNet(o, -1)
    thinSiblings(n, +1)
    for (const st of n.ownPads) applyPad(st, -1)
    const r = fn()
    for (const st of n.ownPads) applyPad(st, +1)
    thinSiblings(n, -1)
    for (const o of n.ignore) stampNet(o, +1)
    stampNet(n, +1)
    return r
  }
  function ripAndRoute(n: Net): boolean {
    const before = n.path
      ? { path: n.path, laneAt: n.laneAt, laneLayer: n.laneLayer, fatLayer: n.fatLayer, src: n.src, dst: n.dst, exactVias: n.exactVias }
      : null
    stampNet(n, -1)
    for (const o of n.ignore) stampNet(o, -1)
    thinSiblings(n, +1)
    for (const st of n.ownPads) applyPad(st, -1)
    const boardPres = presFac
    if (n.presMul !== undefined) presFac *= n.presMul
    let ok: boolean
    try {
      ok = route(n)
    } finally {
      presFac = boardPres
    }
    if (!ok && cfg.debugNoPath) {
      const d = (id: number) => {
        const l = layerOf(id),
          c = id - l * NN,
          q = xy(c)
        return `${LAYERS[l][0]}(${q.x.toFixed(2)},${q.y.toFixed(2)}) T=${staticT[l][c]} F=${staticF[l][c]} V=${staticV[c]} occT=${occT[l][c]}`
      }
      log(
        `NOPATH ${n.label} kind=${n.kind} src ${d(n.src)} dst ${d(n.dst)} own=${n.ownPads.length} viaCost=${n.viaCost}`,
      )
    }
    for (const st of n.ownPads) applyPad(st, +1)
    thinSiblings(n, -1)
    for (const o of n.ignore) stampNet(o, +1)
    if (ok) buildStamp(n)
    else if (capHit && before && routeStepCap === cfg.negRouteSteps && (n.capHits ?? 0) > 0) {
      // out of budget, not out of room: the net keeps its route, in conflict, for history to price
      Object.assign(n, before)
      buildStamp(n)
      stampNet(n, +1)
      return true
    } else {
      n.stamp = undefined
      n.path = undefined
      n.laneAt = undefined
    }
    stampNet(n, +1)
    return ok
  }
  /** what each of a net's conflicts is (debug) */
  function confKinds(n: Net): string[] {
    const kinds: string[] = []
    withExemptions(n, () => {
      const occ = n.kind === "fat" ? occF : occT
      n.path!.forEach((id, k) => {
        const l = layerOf(id),
          c = id - l * NN,
          q = xy(c)
        if (occ[l][c]) {
        const who = nets
          .filter((m) => m !== n && m.active && m.stamp && (m.kind === "fat" ? m.stamp.f : m.stamp.t)[l].includes(c))
          .map((m) => m.label)
        kinds.push(`cell ${LAYERS[l]}(${q.x.toFixed(2)},${q.y.toFixed(2)})x${occ[l][c]} with ${who.join("|") || "?"}`)
      }
        if (k && layerOf(n.path![k - 1]) !== l && occV[c]) kinds.push(`via (${q.x.toFixed(2)},${q.y.toFixed(2)})x${occV[c]}`)
      })
      if (n.stamp?.lane) {
        const [l, a, b] = n.stamp.lane
        for (let j = Math.max(0, a); j <= Math.min(NY - 1, b); j++) if (occLane[l][j]) kinds.push(`lane ${l}:${j}`)
      }
      const st = n.stamp?.stitch ?? []
      const own = copperOf([n, ...n.ignore])
      for (let k = 0; k < st.length; k += 2) {
        const site = st[k + 1] % NN,
          q = xy(st[k])
        if (st[k + 1] < 0) kinds.push(`stitch none at (${q.x.toFixed(2)},${q.y.toFixed(2)})`)
        else if (occV[site] !== (stitchHeld.has(st[k + 1]) ? 1 : 0)) kinds.push(`stitch site occV ${occV[site]}`)
        else if (stitchTouches(site, own.thin, own.wide)) kinds.push(`stitch site touches own copper`)
      }
    })
    return kinds
  }
  function conflictsOf(n: Net, bumpHist: number): number {
    if (!n.path) return 1
    return withExemptions(n, () => {
      let cnt = 0
      const path = n.path!,
        occ = n.kind === "fat" ? occF : occT
      for (let k = 0; k < path.length; k++) {
        const id = path[k],
          l = layerOf(id),
          c = id - l * NN
        if (occ[l][c]) {
          cnt++
          histT[l][c] += bumpHist
        }
        if (k && layerOf(path[k - 1]) !== l && occV[c]) {
          cnt++
          histV[c] += bumpHist
        }
      }
      if (n.stamp?.lane) {
        const [l, a, b] = n.stamp.lane
        let hit = false
        for (let j = Math.max(0, a); j <= Math.min(NY - 1, b); j++)
          if (occLane[l][j]) {
            hit = true
            histLane[l][j] += bumpHist * 0.5
          }
        if (hit) cnt++
      }
      if (n.stamp?.stitch.length) {
        // a stitching site must stay clear of the other nets, and of the net's own copper
        const own = copperOf([n, ...n.ignore]),
          stitch = n.stamp.stitch
        for (let k = 0; k < stitch.length; k += 2) {
          const c = stitch[k],
            site = stitch[k + 1] % NN
          // a site other nets hold as well carries its own stamp
          if (
            stitch[k + 1] >= 0 &&
            occV[site] === (stitchHeld.has(stitch[k + 1]) ? 1 : 0) &&
            !stitchTouches(site, own.thin, own.wide)
          )
            continue
          cnt++
          histV[c] += bumpHist
          if (stitch[k + 1] >= 0) histV[site] += bumpHist
        }
      }
      return cnt
    })
  }
  const xy = (id: number): Pt => ({
    x: wx((id % NN) % NX),
    y: wy(((id % NN) / NX) | 0),
  })
  const plen = (pts: Pt[]) =>
    pts.reduce(
      (s, p, i) =>
        i ? s + Math.hypot(p.x - pts[i - 1].x, p.y - pts[i - 1].y) : 0,
      0,
    )
  const viaCount = (n: Net) => {
    let v = 0
    const p = n.path ?? []
    for (let k = 1; k < p.length; k++) if (p[k] >= NN !== p[k - 1] >= NN) v++
    return v
  }

  // ---------- geometry ----------
  function bump(
    x: number,
    y: number,
    a: number,
    dir: number,
    W = BW,
    ch = CH,
  ): Pt[] {
    const c = Math.min(ch, a / 2)
    return [
      { x: x - c, y },
      { x, y: y + dir * c },
      { x, y: y + dir * (a - c) },
      { x: x + c, y: y + dir * a },
      { x: x + W - c, y: y + dir * a },
      { x: x + W, y: y + dir * (a - c) },
      { x: x + W, y: y + dir * c },
      { x: x + W + c, y },
    ]
  }
  function simplify(pts: Pt[]): Pt[] {
    const out: Pt[] = []
    for (const p of pts) {
      const m = out.length
      if (m && Math.hypot(out[m - 1].x - p.x, out[m - 1].y - p.y) < 1e-9)
        continue
      if (m >= 2) {
        const a = out[m - 2],
          b = out[m - 1]
        const cr = (b.x - a.x) * (p.y - b.y) - (b.y - a.y) * (p.x - b.x),
          dot = (b.x - a.x) * (p.x - b.x) + (b.y - a.y) * (p.y - b.y)
        if (Math.abs(cr) < 1e-9 && dot >= 0) {
          out[m - 1] = p
          continue
        }
      }
      out.push(p)
    }
    return out
  }
  /** Offset of a polyline by d (left of travel for d > 0), mitred. An outer corner sharper than 45
   *  degrees reaches |d| / cos(turn / 2) from the centreline, beyond the clearance the centreline
   *  reserved; `bevel(i)` selects such corners to bevel instead (no point then lies farther than |d|).
   *  `from[i]` is the index in the result of the (first) point offset from pts[i]; `sharp` lists the
   *  sharp outer corners as [vertex index, mitre point]. */
  function offsetPolyline(
    pts: Pt[],
    d: number,
    bevel: (i: number) => boolean = () => false,
  ): Pt[] & { from: number[]; sharp: [number, Pt][] } {
    const out = [] as unknown as Pt[] & {
      from: number[]
      sharp: [number, Pt][]
    }
    out.from = []
    out.sharp = []
    const nrm = (a: Pt, b: Pt) => {
      const L = Math.hypot(b.x - a.x, b.y - a.y)
      return { x: -(b.y - a.y) / L, y: (b.x - a.x) / L }
    }
    for (let i = 0; i < pts.length; i++) {
      out.from.push(out.length)
      if (i === 0 || i === pts.length - 1) {
        const n = i === 0 ? nrm(pts[0], pts[1]) : nrm(pts[i - 1], pts[i])
        out.push({ x: pts[i].x + n.x * d, y: pts[i].y + n.y * d })
        continue
      }
      const n1 = nrm(pts[i - 1], pts[i]),
        n2 = nrm(pts[i], pts[i + 1]),
        cos = n1.x * n2.x + n1.y * n2.y,
        // left turn: n1 x n2 > 0; the offset is on the outside when it lies right of a left turn
        turn = n1.x * n2.y - n1.y * n2.x
      const k = d / (1 + cos),
        mitre = {
          x: pts[i].x + (n1.x + n2.x) * k,
          y: pts[i].y + (n1.y + n2.y) * k,
        }
      if (cos < Math.SQRT1_2 - 1e-6 && turn * d < 0) {
        out.sharp.push([i, mitre])
        if (bevel(i)) {
          out.push({ x: pts[i].x + n1.x * d, y: pts[i].y + n1.y * d })
          out.push({ x: pts[i].x + n2.x * d, y: pts[i].y + n2.y * d })
          continue
        }
      }
      out.push(mitre)
    }
    return out
  }
  /** Single-trace centreline (pad to pad on the grid) split at its lane. */
  function singleParts(n: Net) {
    const p = n.path!,
      a = p.slice(0, n.laneAt! + 1),
      b = p.slice(n.laneAt! + 1)
    return { a, b }
  }
  const pathLen = (ids: number[]) => {
    let s = 0
    for (let k = 1; k < ids.length; k++) {
      const u = xy(ids[k - 1]),
        v = xy(ids[k]),
        lu = (ids[k - 1] / NN) | 0,
        lv = (ids[k] / NN) | 0
      // a layer change at one site is a via: its barrel, not a planar step
      s += lu === lv ? Math.hypot(u.x - v.x, u.y - v.y) * ld(lu) : Math.hypot(u.x - v.x, u.y - v.y) * ld(lu) + (physMode ? 0 : viaEq(lu, lv))
    }
    return s
  }
  /** Bump count and amplitude that add `e` to a single lane (shared by the strip reservation and the emitted copper). */
  function singleBumps(e: number): { k: number; a: number } {
    const k = Math.max(1, Math.min(kSingle, Math.ceil(e / bumpExtra(0.3))))
    return { k, a: bumpAmp(e / k) }
  }
  function singleLane(xL: number, xR: number, y: number, e: number): Pt[] {
    const pts: Pt[] = [{ x: xL, y }]
    if (e > 1e-6) {
      const { k, a } = singleBumps(e),
        span = k * BW + (k - 1) * BG,
        x0 = xL + (xR - xL - span) / 2
      for (let b = 0; b < k; b++)
        pts.push(...bump(x0 + b * (BW + BG), y, a, +1))
    }
    pts.push({ x: xR, y })
    return pts
  }
  /** Pair centreline end to end; `ec` of coupled extra length is added in the lane. */
  function pairCentre(n: Net, ec: number): Pt[] {
    const pr = n.pair!,
      p = n.path!,
      la = n.laneAt!
    const head = p.slice(0, la + 1).map(xy),
      tail = p.slice(la + 1).map(xy),
      y = head.at(-1)!.y,
      xL = head.at(-1)!.x
    const laneBumps: Pt[] = []
    if (ec > 0) {
      let k = Math.max(
          1,
          Math.min(kPair, Math.round(ec / bumpExtra(0.9, PCH))),
        ),
        a = bumpAmp(ec / k, PCH)
      if (a < PAIR_MIN_AMP) {
        k = 1
        a = Math.max(PAIR_MIN_AMP, bumpAmp(ec, PCH))
      }
      for (let b = 0; b < k; b++)
        laneBumps.push(
          ...bump(xL + TRIM_LEN + 0.4 + b * (PW + PG), y, a, +1, PW, PCH),
        )
    }
    return [
      pr.G[0],
      ...head,
      { x: xL + 0.3, y },
      ...laneBumps,
      ...tail,
      pr.G[1],
    ]
  }
  function unknot(pts: Pt[], keepPt?: Pt): Pt[] {
    if (!cfg.unknot) return pts
    const out = [...pts]
    for (let i = 0; i < out.length - 2; i++) {
      let run = 0,
        cut = -1
      for (let j = i + 1; j < Math.min(out.length, i + 9); j++) {
        run += Math.hypot(out[j].x - out[j - 1].x, out[j].y - out[j - 1].y)
        if (out[j] === keepPt || (out[j - 1] === keepPt && j - 1 > i)) break
        const chord = Math.hypot(out[j].x - out[i].x, out[j].y - out[i].y)
        if (run > 0.8) break
        if (j > i + 1 && chord < 0.3 && run > 1.5 * chord + 0.05) cut = j
      }
      if (cut > 0) out.splice(i + 1, cut - i - 1)
    }
    return out
  }
  function pairMembers(
    n: Net,
    ec: number,
    trims: [number, number],
  ): { pts: [Pt[], Pt[]]; ok: boolean; sharp: [string, Pt][][] } {
    const pr = n.pair!,
      centre = pairCentre(n, ec),
      xL = xy(n.path![n.laneAt!]).x
    const keep = (pts: Pt[]) =>
      pts.filter(
        (q, i) =>
          i === 0 || Math.hypot(q.x - pts[i - 1].x, q.y - pts[i - 1].y) > 1e-9,
      )
    const yL = xy(n.path![n.laneAt!]).y,
      isTrim = (q: Pt) =>
        Math.abs(q.x - (xL + 0.3)) < 1e-9 && Math.abs(q.y - yL) < 1e-9
    // drop collinear grid nodes (a mitred offset of a 1-cell segment would backtrack), keeping the trim anchor
    const c1 = keep(centre),
      c2 = c1.filter((q, i) => {
        if (i === 0 || i === c1.length - 1 || isTrim(q)) return true
        const a = c1[i - 1],
          b = c1[i + 1],
          cr = (q.x - a.x) * (b.y - q.y) - (q.y - a.y) * (b.x - q.x),
          dot = (q.x - a.x) * (b.x - q.x) + (q.y - a.y) * (b.y - q.y)
        return !(Math.abs(cr) < 1e-9 && dot > 0)
      })
    const iTrim = c2.findIndex(
      (q) =>
        Math.abs(q.x - (xL + 0.3)) < 1e-9 &&
        Math.abs(q.y - xy(n.path![n.laneAt!]).y) < 1e-9,
    )
    // straight centreline after the lane start, measured along +x from xL to the next turn
    const runAfterTrim =
      iTrim >= 0 &&
      iTrim + 1 < c2.length &&
      Math.abs(c2[iTrim + 1].y - c2[iTrim].y) < 1e-9 &&
      c2[iTrim + 1].x > c2[iTrim].x
        ? c2[iTrim + 1].x - xL
        : 0
    let ok = true
    const vkey = (q: Pt) => `${q.x.toFixed(4)},${q.y.toFixed(4)}`
    const sharp: [string, Pt][][] = [[], []]
    const out = [0, 1].map((m) => {
      const side = m === pr.leftMember ? +1 : -1
      const raw = offsetPolyline(c2, side * H, (i) =>
        !!n.bevel?.[m].has(vkey(c2[i])),
      )
      for (const [i, q] of raw.sharp)
        if (!n.bevel?.[m].has(vkey(c2[i]))) sharp[m].push([vkey(c2[i]), q])
      const anchor = iTrim >= 0 ? raw[raw.from[iTrim]] : undefined
      // On the inside of a sharp turn the offset folds into a tiny knot: take the chord instead (the
      // length it saves is given back by the member's trim).
      let poly = unknot(raw, anchor)
      const iT = anchor ? poly.indexOf(anchor) : -1
      const e = trims[m]
      if (e > 1e-6) {
        // the bumps must end before the centreline's next turn, clear of both members' corners there
        const kFit = Math.min(
          3,
          Math.floor((runAfterTrim - 0.35 - cfg.w / 2 - GAP - H) / 0.5 + 1e-9),
        )
        let k = 1
        while (k < kFit && bumpAmp(e / k, 0.1) > 0.4) k++
        const a = bumpAmp(e / k, 0.1)
        if (a > TRIM - 0.02 || iT < 0 || kFit < 1) ok = false
        const y = poly[iT]?.y ?? 0,
          ins: Pt[] = []
        for (let b = 0; b < k; b++)
          ins.push(...bump(xL + 0.5 + b * 0.5, y, a, side, 0.25, 0.1))
        poly = [...poly.slice(0, iT + 1), ...ins, ...poly.slice(iT + 1)]
      }
      return poly
    }) as [Pt[], Pt[]]
    return { pts: out, ok, sharp }
  }
  const stubLen = (st: Net) =>
    st.path
      ? pathLen(st.path) +
        Math.hypot(
          xy(st.path.at(-1)!).x - st.exact!.x,
          xy(st.path.at(-1)!).y - st.exact!.y,
        )
      : Infinity
  /** Where a member's stub meets its offset line the two can form a hairpin (the stub runs out to the
   *  gather point and the member comes straight back). Drop the points of that hairpin so the stub runs
   *  directly onto the member; lengths and emitted copper both use this joined form. */
  function joinMember(
    n: Net,
    k: number,
    memIn: Pt[],
  ): { a: number[]; mem: Pt[]; b: number[]; len: number } {
    const pr = n.pair!,
      a = [...pr.stubs[k * 2].path!],
      b = [...pr.stubs[k * 2 + 1].path!]
    let mem = [...memIn]
    // micro-segments at the ends (offset rounding) would hide the real turn
    if (cfg.joinStubs) {
      while (
        mem.length > 6 &&
        Math.hypot(mem[1].x - mem[0].x, mem[1].y - mem[0].y) < 0.05
      )
        mem.splice(1, 1)
      while (
        mem.length > 6 &&
        Math.hypot(
          mem.at(-2)!.x - mem.at(-1)!.x,
          mem.at(-2)!.y - mem.at(-1)!.y,
        ) < 0.05
      )
        mem.splice(-2, 1)
    }
    const ang = (p: Pt, j: Pt, q: Pt) => {
      const u = [p.x - j.x, p.y - j.y],
        v = [q.x - j.x, q.y - j.y],
        lu = Math.hypot(u[0], u[1]),
        lv = Math.hypot(v[0], v[1])
      return lu < 1e-6 || lv < 1e-6
        ? 180
        : (Math.acos(
            Math.max(-1, Math.min(1, (u[0] * v[0] + u[1] * v[1]) / (lu * lv))),
          ) *
            180) /
            Math.PI
    }
    const sameLayer = (ids: number[]) =>
      ids.length >= 2 && layerOf(ids.at(-1)!) === layerOf(ids.at(-2)!)
    if (cfg.joinStubs)
      for (const [ids, front] of [
        [a, true],
        [b, false],
      ] as [number[], boolean][])
        for (let g = 0; g < 6; g++) {
          const m0 = front ? mem[0] : mem.at(-1)!,
            m1 = front ? mem[1] : mem.at(-2)!,
            e = xy(ids.at(-1)!)
          if (mem.length < 6 || !m1) break
          if (Math.hypot(e.x - m0.x, e.y - m0.y) < 0.08) {
            // stub ends on the member's first point: is the turn there a hairpin?
            if (!sameLayer(ids) || ang(xy(ids.at(-2)!), m0, m1) >= 100) break
            ids.pop()
            if (front) mem.shift()
            else mem.pop()
            continue
          }
          if (ang(e, m0, m1) < 100) {
            if (front) mem.shift()
            else mem.pop()
            continue
          }
          if (sameLayer(ids) && ang(xy(ids.at(-2)!), e, m0) < 100) {
            ids.pop()
            continue
          }
          break
        }
    // the member must not come back past the via its stub arrived through: run straight from the via to
    // the first member point that is outside the via's clearance ring
    if (cfg.joinStubs)
      for (const [ids, front] of [
        [a, true],
        [b, false],
      ] as [number[], boolean][]) {
        if (n.keepStub?.[k][front ? 0 : 1]) continue
        let vi = -1
        for (let k = ids.length - 1; k > 0; k--)
          if (layerOf(ids[k]) !== layerOf(ids[k - 1])) {
            vi = k
            break
          }
        if (vi < 0) continue
        const v = xy(ids[vi]),
          ring = cfg.viaD / 2 + cfg.w / 2 + 0.1,
          pts = front ? mem : [...mem].reverse()
        const dseg = (p: Pt, q: Pt) => {
          const vx = q.x - p.x,
            vy = q.y - p.y,
            L = vx * vx + vy * vy
          let t = L ? ((v.x - p.x) * vx + (v.y - p.y) * vy) / L : 0
          t = Math.max(0, Math.min(1, t))
          return Math.hypot(v.x - p.x - t * vx, v.y - p.y - t * vy)
        }
        let keep = 0,
          run = 0
        for (let k = 1; k < Math.min(pts.length - 3, 10); k++) {
          run += Math.hypot(pts[k].x - pts[k - 1].x, pts[k].y - pts[k - 1].y)
          if (run > 1.6) break
          if (
            dseg(pts[k - 1], pts[k]) < ring &&
            Math.hypot(pts[k].x - v.x, pts[k].y - v.y) >= ring
          )
            keep = k
        }
        if (!keep) continue
        ids.length = vi + 1 // the stub ends at its via
        if (front) mem = mem.slice(keep)
        else mem = mem.slice(0, mem.length - keep)
      }
    const ea = xy(a.at(-1)!),
      eb = xy(b.at(-1)!)
    const len =
      pathLen(a) +
      (Math.hypot(ea.x - mem[0].x, ea.y - mem[0].y) +
        plen(mem) +
        Math.hypot(eb.x - mem.at(-1)!.x, eb.y - mem.at(-1)!.y)) *
        ld(n.fatLayer ?? 0) +
      pathLen(b) +
      fixedOf(pr.conns[k].name)
    return { a, mem, b, len }
  }
  /** Lengths of the two members with no added tuning. */
  function pairBase(n: Net): [number, number] {
    const m = pairMembers(n, 0, [0, 0]).pts
    return [0, 1].map((k) => joinMember(n, k, m[k]).len) as [number, number]
  }
  /** Coupled extra plus per-member trims that bring both members to `target`. */
  function pairTune(
    n: Net,
    target: number,
  ): { ec: number; trims: [number, number]; amp: number; ok: boolean } {
    const need = (ec: number) => {
      const m = pairMembers(n, ec, [0, 0]).pts
      return [0, 1].map((k) => target - joinMember(n, k, m[k]).len)
    }
    let ec = 0
    const n0 = need(0),
      want = Math.min(n0[0], n0[1])
    if (want >= PAIR_MIN_EXTRA + 0.02) {
      let lo = PAIR_MIN_EXTRA,
        hi = want + 1
      for (let it = 0; it < 40; it++) {
        const mid = (lo + hi) / 2,
          r = need(mid)
        if (Math.min(r[0], r[1]) > 0.004) lo = mid
        else hi = mid
      }
      ec = lo
    }
    // a trim is plane length on the pair's layer; `need` is electrical length
    const r = need(ec),
      ld = LD[n.fatLayer ?? 0],
      trims: [number, number] = [Math.max(0, r[0] / ld), Math.max(0, r[1] / ld)]
    const k =
      ec > 0
        ? Math.max(1, Math.min(kPair, Math.round(ec / bumpExtra(0.9, PCH))))
        : 0
    const amp = ec > 0 ? Math.max(PAIR_MIN_AMP, bumpAmp(ec / k, PCH)) : 0
    const mem = pairMembers(n, ec, trims)
    // a centreline that reverses on itself has no valid offset: such geometry never counts as tuned
    const sane = mem.pts.every((pl) =>
      pl.every((q) => Number.isFinite(q.x) && Number.isFinite(q.y)),
    )
    // judge the copper the trims actually produce, not the trims asked for: a trim the run cannot hold
    // comes out shorter, and the pair would pass as tuned while its members still differ
    const joined = sane ? [0, 1].map((k) => joinMember(n, k, mem.pts[k])) : null
    const got = joined ? joined.map((j) => j.len) : [0, Infinity]
    return {
      ec,
      trims,
      amp,
      ok:
        sane &&
        r[0] > -0.01 &&
        r[1] > -0.01 &&
        mem.ok &&
        Math.abs(got[0] - got[1]) <= 0.05 &&
        membersClear(n, joined!),
    }
  }
  /** The two members of a pair as drawn (stubs and offset centreline) keep their clearance from each
   * other. Where the stubs leave two balls that stand one behind the other, the members can come out
   * folded over one another: a centreline that produces that is not a route for this pair. */
  function membersClear(
    n: Net,
    joined: { a: number[]; mem: Pt[]; b: number[] }[],
  ): boolean {
    const copper = joined.map((j) => {
      const segments: { layer: number; from: Pt; to: Pt }[] = []
      for (const ids of [j.a, j.b])
        for (let k = 1; k < ids.length; k++)
          if (layerOf(ids[k]) === layerOf(ids[k - 1]))
            segments.push({
              layer: layerOf(ids[k]),
              from: xy(ids[k - 1]),
              to: xy(ids[k]),
            })
      for (let k = 1; k < j.mem.length; k++)
        segments.push({
          layer: n.fatLayer ?? 0,
          from: j.mem[k - 1],
          to: j.mem[k],
        })
      // the joins from each stub's end to its member's offset line, drawn as straight copper (emit)
      if (j.mem.length) {
        segments.push({ layer: n.fatLayer ?? 0, from: xy(j.a.at(-1)!), to: j.mem[0] })
        segments.push({ layer: n.fatLayer ?? 0, from: j.mem.at(-1)!, to: xy(j.b.at(-1)!) })
      }
      return segments
    })
    const apart = cfg.w + GAP - 0.005
    // each member's vias (its stubs' layer changes) against the other member's copper on every layer
    const viasOf = (j: { a: number[]; b: number[] }) =>
      [j.a, j.b].flatMap((ids) =>
        ids.filter((id, k) => k > 0 && layerOf(id) !== layerOf(ids[k - 1])).map((id) => xy(id)),
      )
    const vias = joined.map(viasOf)
    const viaApart = cfg.viaD / 2 + cfg.w / 2 + GAP - 0.005
    for (const m of [0, 1]) {
      for (const v of vias[m]) {
        if (copper[1 - m].some((t) => segmentDistance([v, v], [t.from, t.to]) < viaApart)) return false
        if (vias[1 - m].some((u) => Math.hypot(u.x - v.x, u.y - v.y) < cfg.viaD + GAP - 0.005)) return false
      }
    }
    return copper[0].every((s) =>
      copper[1].every(
        (t) =>
          s.layer !== t.layer ||
          segmentDistance([s.from, s.to], [t.from, t.to]) >= apart,
      ),
    )
  }

  // ---------- targets ----------
  /** a routed net's length as matched: in delay, or with `withPhys` in mm of copper */
  const baseOf = (n: Net): number =>
    n.kind === "single"
      ? pathLen(singleParts(n).a) +
        laneLen * ld(n.laneLayer!) +
        pathLen(singleParts(n).b) +
        fixedOf(n.conn.name)
      : Math.max(...pairBase(n))
  /** `settled`: no net is in conflict, so the geometry is final enough to judge clearances on. */
  function evaluate(settled = false): {
    ok: boolean
    msgs: string[]
    over: Net[]
    changed: Net[]
    untunable: Net[]
  } {
    const msgs: string[] = [],
      over: Net[] = [],
      changed: Net[] = [],
      untunable: Net[] = []
    let ok = true
    const routable = nets.filter((n) => n.kind !== "stub" && n.active)
    const tuned = new Map<Net, ReturnType<typeof pairTune>>()
    for (const n of routable) {
      if (
        !n.path ||
        n.laneAt === undefined ||
        (n.kind === "fat" && n.pair!.stubs.some((s) => !s.path))
      ) {
        n.base = Infinity
        ok = false
        continue
      }
      n.base = baseOf(n)
      // the length a member has on its first, near-direct route: where its bus window belongs
      if (n.baseFirst === undefined && Number.isFinite(n.base)) n.baseFirst = n.base
      // broken geometry (a pair centreline that reverses on itself) must never pass as routed
      if (Number.isNaN(n.base)) {
        n.base = Infinity
        ok = false
        msgs.push(`${n.label} has no valid geometry`)
        if (n.kind === "fat") untunable.push(n)
      }
    }
    for (const bus of srj.buses ?? []) {
      const ms = routable.filter((n) => n.bus === bus)
      if (!ms.length) continue
      let top: number, lo: number
      // the emitted copper differs a little from the length model (bevels, clean-up), more on long
      // lanes: the allowance is 2 % of the rule, never less than cfg.skewMargin
      const skewMargin = Math.max(cfg.skewMargin, 0.02 * (bus.maxLengthSkew ?? 0))
      // with a delay model: the members' physical lengths, for the bus's physical bounds
      const physBound = delayMode && bus.maxLength !== undefined
      const phys = new Map<Net, number>(
        physBound ? ms.map((n) => [n, Number.isFinite(n.base!) ? withPhys(() => baseOf(n)) : Infinity]) : [],
      )
      const ldLane = (n: Net) => LD[(n.kind === "single" ? n.laneLayer : n.fatLayer) ?? 0]
      const minP =
        physBound && bus.minLength !== undefined ? bus.minLength + cfg.windowMargin : -Infinity
      if (cfg.busWindow?.[bus.busId]) [lo, top] = cfg.busWindow[bus.busId]
      else if (bus.minLength !== undefined && !delayMode) {
        top = bus.maxLength - 0.05
        lo = Math.max(
          bus.minLength + cfg.windowMargin,
          top - (bus.maxLengthSkew ?? Infinity) + skewMargin,
        )
      } else if (bus.maxLength !== undefined && !delayMode) {
        top = bus.maxLength - 0.02
        lo = top - (bus.maxLengthSkew ?? 0.635) + skewMargin
      } else {
        const skew = bus.maxLengthSkew ?? 0.635,
          // a member physically shorter than the bus's minLength must gain that much copper anyway
          // placed on the members' near-direct lengths: a member detoured by congestion is sent back,
          // not followed by the whole bus
          bases = ms
            .map((n) => {
              const b = cfg.windowFromFirst ? Math.min(n.base!, n.baseFirst ?? n.base!) : n.base!
              return b + Math.max(0, minP - (phys.get(n) ?? 0)) * ldLane(n)
            })
            .filter(Number.isFinite)
        // The window sits where the members need the least work: length added to the short ones
        // plus, weighted heavier, length the long ones must lose. Pinning it to the longest member
        // makes one detour lengthen every other member of the bus, and the taller tuning strips
        // that takes push more members onto detours.
        const cost = (t: number) =>
          bases.reduce(
            (s2, b) =>
              s2 +
              Math.max(0, t - skew - b) +
              cfg.overLengthWeight * Math.max(0, b - t),
            0,
          )
        // frozen members bound the window: top >= the longest, top - skew <= the shortest
        const frozen = (bus.connectionNames as string[])
            .filter((name) => !routedNames.has(name))
            .map((name) => frozenLen.get(name))
            .filter((v): v is number => v !== undefined && v > 0),
          fMin = Math.min(...frozen) + skew - skewMargin - 0.04,
          fMax = Math.max(...frozen),
          clamp = (t: number) =>
            frozen.length && fMax <= fMin ? Math.min(Math.max(t, fMax), fMin) : t
        let best = clamp(Math.max(...bases))
        for (const b of bases)
          for (const t of [b, b + skew].map(clamp))
            // equal work: the higher window, which leaves the members their whole skew room
            if (cost(t) < cost(best) - 1e-9 || (cost(t) < cost(best) + 1e-9 && t > best)) best = t
        top = best + 0.02
        lo = top - skew + skewMargin
      }
      if (settled && process.env.LANE_DEBUG)
        log(
          `window ${bus.busId}: ${lo.toFixed(3)} to ${top.toFixed(3)}, members ${Math.min(...ms.map((n) => n.base!)).toFixed(3)} to ${Math.max(...ms.map((n) => n.base!)).toFixed(3)}`,
        )
      for (const n of ms) {
        n.top = top
        n.lo = lo
        // tuned to the window, a member must stay within the bus's physical maxLength
        const tunedPhys = physBound
          ? phys.get(n)! + Math.max(0, Math.max(Math.min(n.base!, top), lo) - n.base!) / ldLane(n)
          : 0
        if (physBound && tunedPhys > bus.maxLength - 0.02 && msgs.length < 40)
          msgs.push(`${n.label} physical ${tunedPhys.toFixed(2)} > ${bus.maxLength.toFixed(2)}`)
        // A pair that cannot reach its window within the physical limit on the balls' layer moves to the
        // slower layer, as its byte's data lines do: the same delay in less copper.
        if (physBound && tunedPhys > bus.maxLength - 0.02 && n.kind === "fat" && n.exactVias !== 2 && cfg.layerZ) {
          n.exactVias = 2
          changed.push(n)
          for (const st of n.pair!.stubs) changed.push(st)
          log(`  ${n.label}: over the physical limit on its layer -> moves to a slower layer`)
        }
        if (n.base! > top + 1e-6 || (physBound && tunedPhys > bus.maxLength - 0.02)) {
          ok = false
          over.push(n)
          n.lenWeight = Math.min(n.lenWeight * cfg.weightGrow, cfg.weightMax)
          if (settled && n.base! > top + 1e-6) {
            n.overSeen = (n.overSeen ?? 0) + 1
            n.overMin = Math.min(n.overMin ?? Infinity, n.base!)
            if (n.overSeen >= cfg.windowFollowAfter && n.baseFirst !== undefined && n.overMin > n.baseFirst) {
              // a step at a time: a net kept long by the negotiation of the moment does not stretch its
              // whole bus at once, and the next step needs as many settled rounds again
              const to = Math.min(n.overMin, n.baseFirst + cfg.windowFollowStep)
              if (process.env.LANE_DEBUG) console.log(`FOLLOW ${n.label}: window follows its reachable length ${n.baseFirst.toFixed(2)} -> ${to.toFixed(2)} (reached ${n.overMin.toFixed(2)})`)
              n.baseFirst = to
              n.overSeen = 0
              // the next follow is judged on the lengths reached from here on
              n.overMin = undefined
            }
          }
        }
        n.target = Math.max(Math.min(n.base!, top), lo)
      }
    }
    for (const n of routable) {
      if (n.target === undefined || !Number.isFinite(n.base!)) {
        n.target ??= n.base
        continue
      }
      if (n.kind === "single") {
        // bumps are plane length on the lane's layer; the window is electrical length
        const e = (n.target - n.base!) / LD[n.laneLayer!],
          need =
            e <= 1e-6
              ? 0
              : Math.max(
                  0,
                  Math.ceil((singleBumps(e).a + 0.004 + LP) / P - 1e-9) - 5,
                )
        if (need > n.above || n.above - need > 2) {
          if (need > n.above) ok = false
          msgs.push(`${n.label} strip ${n.above}->${need}`)
          n.above = need
          changed.push(n)
        }
      } else {
        const t = pairTune(n, n.target)
        tuned.set(n, t)
        if (!t.ok) {
          ok = false
          msgs.push(
            `${n.label} pair cannot be tuned (trims ${t.trims.map((x) => x.toFixed(2)).join("/")})`,
          )
          // the members' stubs differ by more than a trim can absorb: the stubs take the short way with rising priority
          untunable.push(n)
        }
        const side = Math.ceil((H + TRIM + 0.06) / P),
          up = Math.ceil((H + Math.max(t.amp, TRIM) + 0.06) / P)
        if (up > n.above || n.above - up > 2 || side !== n.below) {
          if (up > n.above || side > n.below) ok = false
          msgs.push(`${n.label} pair strip ${n.above}->${up}`)
          n.above = up
          n.below = side
          changed.push(n, ...n.pair!.stubs)
        }
      }
    }
    // A pair member's outer mitre at a sharp corner reaches past the clearance its centreline reserved.
    // Once nothing is in conflict, a corner whose mitre comes too close to another net's copper is
    // bevelled (which only removes copper) and the pair is re-tuned; every other corner keeps its mitre.
    const fats = routable.filter((n) => n.kind === "fat" && tuned.has(n))
    if (settled && fats.length) {
      const memOf = new Map<Net, [Pt[], Pt[]]>()
      const sharpOf = new Map<Net, [string, Pt][][]>()
      const joinOf = new Map<Net, { a: number[]; mem: Pt[]; b: number[] }[]>()
      for (const n of fats) {
        const t = tuned.get(n)!,
          r = pairMembers(n, t.ec, t.trims),
          // the copper actually emitted: each member joined onto its stubs (hairpins dropped)
          joins = [0, 1].map((k) => joinMember(n, k, r.pts[k])),
          joined = joins.map((j) => j.mem) as [Pt[], Pt[]]
        memOf.set(n, joined)
        joinOf.set(n, joins)
        sharpOf.set(
          n,
          r.sharp.map((list, k) =>
            list.filter(([, q]) =>
              joined[k].some((j) => Math.hypot(j.x - q.x, j.y - q.y) < 1e-9),
            ),
          ),
        )
      }
      const segD = (p: Pt, ax: number, ay: number, bx: number, by: number) => {
        const dx = bx - ax,
          dy = by - ay,
          L = dx * dx + dy * dy,
          k = L
            ? Math.max(0, Math.min(1, ((p.x - ax) * dx + (p.y - ay) * dy) / L))
            : 0
        return Math.hypot(p.x - ax - k * dx, p.y - ay - k * dy)
      }
      const polyD = (p: Pt, pl: Pt[]) => {
        let m = Infinity
        for (let i = 1; i < pl.length; i++)
          m = Math.min(m, segD(p, pl[i - 1].x, pl[i - 1].y, pl[i].x, pl[i].y))
        return m
      }
      // distance from p to a routed path's copper centreline on layer l (its vias counted by their rim)
      const pathD = (p: Pt, ids: number[], l: number) => {
        let m = Infinity
        for (let i = 1; i < ids.length; i++) {
          const la = layerOf(ids[i - 1]),
            lb = layerOf(ids[i]),
            a = xy(ids[i - 1] - la * NN),
            b = xy(ids[i] - lb * NN)
          if (la === l && lb === l) m = Math.min(m, segD(p, a.x, a.y, b.x, b.y))
          else if (la !== lb)
            m = Math.min(
              m,
              Math.hypot(p.x - a.x, p.y - a.y) - cfg.viaD / 2 + cfg.w / 2,
            )
        }
        return m
      }
      const padClear = srj.minTraceToPadEdgeClearance ?? 0.12
      const clashes = (n: Net, p: Pt) => {
        const l = n.fatLayer ?? 0,
          own = new Set(
            n.pair!.conns.flatMap((c: any) => c.pointsToConnect.map(padKey)),
          )
        for (const o of fats)
          if (o !== n && (o.fatLayer ?? 0) === l)
            for (const pl of memOf.get(o)!)
              if (polyD(p, pl) < cfg.w + GAP - 1e-6) return true
        for (const o of nets) {
          if (o === n || !o.active || !o.path || o.kind === "fat") continue
          if (o.kind === "stub" && n.pair!.stubs.includes(o)) continue
          if (pathD(p, o.path, l) < cfg.w + GAP - 1e-6) return true
        }
        for (const g of frozenSegs[l])
          if (segD(p, g[0], g[1], g[2], g[3]) < cfg.w / 2 + g[4] + GAP - 1e-6)
            return true
        for (const g of frozenVias)
          if (Math.hypot(p.x - g[0], p.y - g[1]) < cfg.w / 2 + g[2] + GAP - 1e-6)
            return true
        for (const o of srj.obstacles) {
          if (
            o.isCopperPour ||
            !o.layers.includes(LAYERS[l]) ||
            own.has(padKey(o.center))
          )
            continue
          const dx = Math.abs(p.x - o.center.x),
            dy = Math.abs(p.y - o.center.y),
            hx = Math.abs(o.width) / 2,
            hy = Math.abs(o.height) / 2
          if (dx > hx + 1 || dy > hy + 1) continue
          const d =
            o.shape === "circle"
              ? Math.hypot(dx, dy) - hx
              : Math.hypot(Math.max(0, dx - hx), Math.max(0, dy - hy))
          if (d < cfg.w / 2 + padClear - 1e-6) return true
        }
        return false
      }
      for (const n of fats)
        sharpOf.get(n)!.forEach((list, m) => {
          for (const [k, p] of list)
            if (clashes(n, p)) {
              n.bevel ??= [new Set(), new Set()]
              n.bevel[m].add(k)
              ok = false
              msgs.push(`${n.label} bevels a corner at ${k}`)
            }
        })
      // A member joined straight from its stub's via (so it does not double back past the via) runs where
      // no routed cell did: where that run cuts into another net's clearance, the end keeps its stub instead.
      for (const n of fats)
        joinOf.get(n)!.forEach((j, m) => {
          const ends: [Pt, Pt, 0 | 1][] = [
            [xy(j.a.at(-1)!), j.mem[0], 0],
            [j.mem.at(-1)!, xy(j.b.at(-1)!), 1],
          ]
          for (const [p, q, e] of ends) {
            if (n.keepStub?.[m][e]) continue
            const len = Math.hypot(q.x - p.x, q.y - p.y)
            if (len < 2 * P) continue
            const steps = Math.ceil(len / (P / 2))
            for (let i = 1; i < steps; i++) {
              const t = i / steps
              if (clashes(n, { x: p.x + t * (q.x - p.x), y: p.y + t * (q.y - p.y) })) {
                n.keepStub ??= [
                  [false, false],
                  [false, false],
                ]
                n.keepStub[m][e] = true
                ok = false
                msgs.push(`${n.label} member ${m} keeps its stub at end ${e}`)
                break
              }
            }
          }
        })
    }
    return { ok, msgs, over, changed, untunable }
  }

  /** The nets whose copper lies on the short way of an untunable pair's stubs; those cells cost more. */
  function yieldTo(n: Net): Net[] {
    const pairNets = new Set<Net>([n, ...n.pair!.stubs])
    const wanted = new Map<number, number>() // layer * NN + cell -> 1 trace, 2 via
    const oldPres = presFac
    for (const st of n.pair!.stubs) {
      if (!st.path) continue
      const save = { path: st.path, stamp: st.stamp, laneAt: st.laneAt }
      stampNet(st, -1)
      st.stamp = undefined
      presFac = 0
      const ok = ripAndRoute(st)
      presFac = oldPres
      const ideal = ok ? st.path! : null
      stampNet(st, -1)
      Object.assign(st, save)
      stampNet(st, +1)
      if (!ideal) continue
      for (let k = 0; k < ideal.length; k++) {
        const l = layerOf(ideal[k]),
          c = ideal[k] - l * NN
        wanted.set(l * NN + c, 1)
        if (k && layerOf(ideal[k - 1]) !== l) wanted.set(-1 - c, 2)
      }
    }
    const owners = new Set<Net>()
    for (const m of nets) {
      if (!m.active || !m.stamp || pairNets.has(m)) continue
      let hit = false
      for (let l = 0; l < NL && !hit; l++)
        for (const c of m.stamp.t[l])
          if (wanted.has(l * NN + c)) {
            hit = true
            histT[l][c] += cfg.histInc
          }
      for (const c of m.stamp.v)
        if (wanted.has(-1 - c)) {
          hit = true
          histV[c] += cfg.histInc
        }
      // its reserved stitching vias stand in every layer's way
      for (let k = 1; k < m.stamp.stitch.length; k += 2) {
        const coded: number = m.stamp.stitch[k]
        if (coded < 0) continue
        const site = coded % NN
        for (const q of collect([site], D.viaT))
          for (let l = 0; l < NL; l++)
            if (wanted.has(l * NN + q)) {
              hit = true
              histV[site] += cfg.histInc
            }
      }
      if (hit) {
        owners.add(m)
        if (m.pair) {
          owners.add(m.pair.fat)
          for (const st of m.pair.stubs) owners.add(st)
        }
      }
    }
    if (owners.size) log(`  ${n.label} untunable: ${[...owners].filter((m) => m.kind !== "stub").map((m) => m.label).join(", ")} asked to yield`)
    return [...owners]
  }

  /** see NegotiatedLaneResult.blockers */
  function findBlockers(): { what: string; at: Pt; score: number; move: Pt }[] {
    const hot: { p: Pt; h: number }[] = []
    let hmax = 0
    for (let l = 0; l < NL; l++)
      for (let c = 0; c < NN; c++) if (histT[l][c] > hmax) hmax = histT[l][c]
    if (hmax <= 0) return []
    for (let l = 0; l < NL; l++)
      for (let c = 0; c < NN; c++)
        if (histT[l][c] >= 0.25 * hmax) hot.push({ p: xy(c), h: histT[l][c] })
    const reach = 0.45
    const items: { what: string; at: Pt; half: number }[] = []
    // small parts (not the packages the nets connect): a part of at most four pads
    const byComp = new Map<string, any[]>()
    for (const o of srj.obstacles ?? [])
      if (o.componentId) byComp.set(o.componentId, [...(byComp.get(o.componentId) ?? []), o])
    for (const [id, pads] of byComp) {
      if (pads.length > 4) continue
      const at = {
        x: pads.reduce((s2: number, o: any) => s2 + o.center.x, 0) / pads.length,
        y: pads.reduce((s2: number, o: any) => s2 + o.center.y, 0) / pads.length,
      }
      const half = Math.max(...pads.map((o: any) => Math.hypot(o.center.x - at.x, o.center.y - at.y) + Math.max(o.width, o.height) / 2))
      items.push({ what: id, at, half })
    }
    // fixed vias (supplied copper)
    for (const t of preTraces)
      for (const a of t.route ?? [])
        if (a.route_type === "via") items.push({ what: `${t.connection_name ?? "fixed"} via`, at: { x: a.x, y: a.y }, half: cfg.viaD / 2 })
    const out: { what: string; at: Pt; score: number; move: Pt }[] = []
    for (const it of items) {
      let score = 0,
        cx = 0,
        cy = 0
      for (const { p, h } of hot) {
        const d = Math.hypot(p.x - it.at.x, p.y - it.at.y)
        if (d > it.half + reach) continue
        score += h
        cx += p.x * h
        cy += p.y * h
      }
      if (!score) continue
      cx /= score
      cy /= score
      // away from where the nets fought, far enough for one trace with its clearance to pass
      let dx = it.at.x - cx,
        dy = it.at.y - cy
      const len = Math.hypot(dx, dy) || 1
      const dist = cfg.w + 2 * GAP + it.half * 0.5
      dx = (dx / len) * dist
      dy = (dy / len) * dist
      out.push({ what: it.what, at: it.at, score, move: { x: +dx.toFixed(2), y: +dy.toFixed(2) } })
    }
    out.sort((a, b) => b.score - a.score)
    const top = out[0]?.score ?? 0
    return out.filter((b) => b.score >= 0.2 * top).slice(0, 8)
  }

  /** see NegotiatedLaneResult.wantWindows */
  function wantedWindows(minTop: Record<string, number> = {}, proven = false): Record<string, [number, number]> {
    const out: Record<string, [number, number]> = {}
    // only lengths from a conflict-free state say what the members need; in congestion they are detours
    // (unless minTop holds lengths no route can beat, see loneLengths)
    if (!zeroOver && !proven) return out
    for (const bus of srj.buses ?? []) {
      if (cfg.busWindow?.[bus.busId] || !(bus.maxLengthSkew > 0)) continue
      const ms = nets.filter((n) => n.active && n.kind !== "stub" && n.bus === bus && n.path)
      const bases = ms.map((n) => n.base!).filter((v) => v !== undefined && Number.isFinite(v))
      const frozen = (bus.connectionNames as string[])
        .filter((name) => !routedNames.has(name))
        .map((name) => frozenLen.get(name))
        .filter((v): v is number => v !== undefined && v > 0)
      if (!bases.length || !frozen.length) continue
      const skew = bus.maxLengthSkew
      const margin = Math.max(cfg.skewMargin, 0.02 * skew)
      // where this stage's members need least work (as evaluate places a window without fixed members)
      const cost = (t: number) =>
        bases.reduce(
          (s2, b) => s2 + Math.max(0, t - skew - b) + cfg.overLengthWeight * Math.max(0, b - t),
          0,
        )
      let top = Math.max(...bases)
      for (const b of bases) for (const t of [b, b + skew]) if (cost(t) < cost(top) - 1e-9) top = t
      top += 0.02
      // without a conflict-free state the lengths are detours: only the proven lengths count
      if (!zeroOver) top = -Infinity
      // members that keep settling this long: the window has to reach them
      if (minTop[bus.busId] !== undefined) top = Math.max(top, minTop[bus.busId] + 0.02)
      let lo = top - skew + margin
      // the fixed members are tuned up to lo: never past what they can reach within the bus's physical
      // maxLength (tuning adds copper at the fastest layer's delay, the least delay per mm)
      if (delayMode && bus.maxLength !== undefined) {
        const reach = Math.min(
          ...(bus.connectionNames as string[])
            .filter((name) => !routedNames.has(name) && frozenLen.has(name))
            .map((name) => frozenLen.get(name)! + (bus.maxLength - 0.05 - (frozenPhys.get(name) ?? 0)) * LDmin),
        )
        if (Number.isFinite(reach) && lo > reach) {
          lo = reach
          top = lo + skew - margin
        }
      }
      // the fixed members already fit: nothing to ask of the earlier stage
      if (Math.min(...frozen) >= lo - 1e-6 && Math.max(...frozen) <= top + 1e-6) continue
      out[bus.busId] = [lo, top]
    }
    return out
  }

  // ---------- endgame ----------
  // Negotiation cannot undo a deadlock that needs several nets to move together (two nets crossing
  // under a package, one of them at its length cap). So when only a few nets are left in conflict, that
  // small neighbourhood is ripped up and re-placed one net at a time with hard blocking, trying many
  // orders (tightest first, then shuffles) until one order fits them all. Everything else stays put.
  let routeStepCap: number = cfg.negRouteSteps
  // A small neighbourhood is much easier to re-place with hard blocking than a large one: the endgame
  // grows it step by step (the nets in conflict and their 2 nearest neighbours, then 5, then finishMax),
  // sharing its work budget between the steps.
  function finish(conflicted: Net[], budget = Infinity): boolean {
    const e0 = expansions
    try {
      return finishSteps(conflicted, budget)
    } finally {
      endgameWork += expansions - e0
    }
  }
  function finishSteps(conflicted: Net[], budget: number): boolean {
    const steps = [...new Set([2, 5, cfg.finishMax].map((k) => Math.min(cfg.finishMax, k)))]
    for (let i = 0; i < steps.length; i++)
      if (finishWith(conflicted, budget / (steps.length - i), steps[i])) return true
    return false
  }
  function finishWith(conflicted: Net[], budget: number, neighbours: number): boolean {
    // with hard blocking a route that cannot fit searches the whole board: here it gives up early
    const capBefore = routeStepCap
    routeStepCap = cfg.finishRouteSteps
    try {
      return finishInner(conflicted, budget, neighbours)
    } finally {
      routeStepCap = capBefore
    }
  }
  /** Re-routes one net too long for its window with every other net fixed (hard blocking) and its window
   * as the length cap; keeps the new route only if it is clear and within the window. */
  function reshortAlone(n: Net): boolean {
    const saved = {
      path: n.path,
      laneAt: n.laneAt,
      laneLayer: n.laneLayer,
      stamp: n.stamp,
      fatLayer: n.fatLayer,
      src: n.src,
      dst: n.dst,
    }
    const oldPres = presFac,
      capBefore = routeStepCap
    presFac = 1e5
    routeStepCap = cfg.finishRouteSteps
    let ok = false
    const e0 = expansions
    try {
      ok = ripAndRoute(n) && !conflictsOf(n, 0) && baseOf(n) <= (n.top ?? Infinity) + 1e-6
    } finally {
      presFac = oldPres
      routeStepCap = capBefore
      endgameWork += expansions - e0
    }
    if (ok) return true
    stampNet(n, -1)
    Object.assign(n, saved)
    stampNet(n, +1)
    return false
  }
  function finishInner(conflicted: Net[], budget: number, neighbours: number): boolean {
    const spentAtStart = expansions
    const spots: Pt[] = []
    for (const n of conflicted) {
      if (!n.path) continue
      withExemptions(n, () => {
        const occ = n.kind === "fat" ? occF : occT
        for (const id of n.path!) {
          const l = layerOf(id),
            c = id - l * NN
          if (occ[l][c]) spots.push(xy(c))
        }
      })
    }
    // a net with no conflict (one too long) is re-placed with the nets along its direct way
    for (const n of conflicted) {
      if (n.kind !== "single" || !n.path) continue
      const has = n.path.some((id) => {
        const l = layerOf(id)
        return occT[l][id - l * NN] > 1
      })
      if (has) continue
      const [p, q] = sortedPads(n.conn)
      const steps = Math.max(1, Math.ceil(Math.hypot(q.x - p.x, q.y - p.y) / 0.5))
      for (let k = 0; k <= steps; k++)
        spots.push({ x: p.x + ((q.x - p.x) * k) / steps, y: p.y + ((q.y - p.y) * k) / steps })
    }
    const R = cfg.finishRadius,
      dist = (n: Net) => {
        let best = Infinity
        if (!n.path) return 0
        for (let k = 0; k < n.path.length; k += 3) {
          const p = xy(n.path[k])
          for (const q of spots) {
            const d = Math.max(Math.abs(p.x - q.x), Math.abs(p.y - q.y))
            if (d < best) best = d
          }
        }
        return best
      }
    const singles = nets.filter((n) => n.active && n.kind === "single")
    // A pair is re-placed as a unit: its centreline, then its stubs. A unit is named by its single net
    // or its pair's centreline.
    const unitOf = (n: Net) => (n.pair ? n.pair.fat : n)
    const membersOf = (u: Net) => (u.pair ? [u, ...u.pair.stubs] : [u])
    const hot = [...new Set(conflicted.map(unitOf))]
    const near = nets
      .filter((n) => n.active && (n.kind === "single" || n.kind === "fat") && !hot.includes(n))
      .map((n) => ({ n, d: Math.min(...membersOf(n).map(dist)) }))
      .filter((e) => e.d < R)
      .sort((a, b) => a.d - b.d)
      .slice(0, Math.max(0, Math.min(neighbours, cfg.finishMax - hot.length)))
      .map((e) => e.n)
    const units = [...hot, ...near]
    const S = units.flatMap(membersOf)
    const saved = S.map((n) => ({
      n,
      path: n.path,
      laneAt: n.laneAt,
      laneLayer: n.laneLayer,
      stamp: n.stamp,
      fatLayer: n.fatLayer,
      src: n.src,
      dst: n.dst,
    }))
    // pairs first (they have the least freedom), then the singles tightest first
    const slack = (n: Net) =>
      n.kind === "fat" ? -1e9 : capOf(n) - oct(...sortedPads(n.conn))
    const oldPres = presFac
    // with the whole set lifted every net has the most room it will get: one that cannot reach its
    // target now cannot in any order
    for (const n of S) {
      stampNet(n, -1)
      n.stamp = undefined
    }
    const hopeless = S.find(
      (n) => n.kind === "single" && !withExemptions(n, () => reachable(n)),
    )
    if (hopeless) {
      for (const e of saved) {
        e.n.stamp = e.stamp
        stampNet(e.n, +1)
      }
      log(`  endgame: ${hopeless.label} has no path with the ${S.length} nets lifted`)
      if (process.env.LANE_STATS) console.log(`STAT endgame hopeless ${hopeless.label} lifted ${S.length}`)
      return false
    }
    // Each unit's route with the whole set lifted (the others fixed): in the look-ahead tries a unit placed
    // before others pays for crossing their routes, so two nets knotted together do not each take the
    // way the other needs, whichever goes first.
    const ideal = new Map<Net, number[][]>()
    if (cfg.finishLookahead > 0 && units.length > 1) {
      presFac = 1e5
      for (const u of units) {
        const cells: number[][] = LAYERS.map(() => [])
        let ok = true
        for (const m of membersOf(u)) {
          if (!ok || expansions - spentAtStart > budget / 4 || !ripAndRoute(m)) {
            ok = false
            continue
          }
          const byLayer: number[][] = LAYERS.map(() => [])
          for (const id of m.path!) {
            const l = layerOf(id)
            byLayer[l].push(id - l * NN)
          }
          byLayer.forEach((cs, l) => {
            if (cs.length) cells[l].push(...collect(cs, D.thinT))
          })
        }
        for (const m of membersOf(u)) {
          stampNet(m, -1)
          m.stamp = undefined
        }
        if (ok) ideal.set(u, cells)
      }
      presFac = oldPres
    }
    const look = (u: Net, s: number) => {
      const cells = ideal.get(u)
      if (!cells || !lookT) return
      cells.forEach((cs, l) => {
        for (const c of cs) lookT![l][c] += s * cfg.finishLookahead
      })
    }
    const lookTries = ideal.size > 1 ? 2 : 0
    let bestPlaced = 0
    for (let t = 0; t < cfg.finishTries; t++) {
      if (expansions - spentAtStart > budget) break
      for (const n of S) {
        stampNet(n, -1)
        n.stamp = undefined
      }
      // tries: tightest first, as given, then each of those with look-ahead, then shuffled
      const lookNow = t >= 2 && t < 2 + lookTries
      const k = lookNow ? t - 2 : t
      const unitOrder =
        k === 0
          ? [...units].sort((a, b) => slack(a) - slack(b))
          : k === 1
            ? units
            : units
                .map((n) => ({ n, k: rng() }))
                .sort((a, b) => a.k - b.k)
                .map((e) => e.n)
      if (lookNow) {
        lookT = LAYERS.map(() => new Float32Array(NN))
        for (const u of unitOrder) look(u, +1)
      }
      presFac = 1e5
      let placed = 0
      try {
        place: for (const u of unitOrder) {
          if (lookNow) look(u, -1)
          for (const n of membersOf(u)) {
            if (expansions - spentAtStart > budget) break place
            const routed = ripAndRoute(n)
            if (!routed || conflictsOf(n, 0)) {
              if (process.env.CONF_DEBUG)
                console.log(`ENDFAIL try ${t} ${n.label} (${placed} placed) routed ${routed} stepCap ${capHit} conf ${routed ? conflictsOf(n, 0) : "-"} cap ${capOf(n).toFixed(2)} ${routed ? confKinds(n).slice(0, 4).join("; ") : ""}`)
              break place
            }
            placed++
          }
        }
      } finally {
        lookT = null
        presFac = oldPres
      }
      if (placed > bestPlaced) bestPlaced = placed
      if (placed === S.length) {
        log(
          `  endgame: ${S.length} nets (${conflicted.length} in conflict) re-placed in order ${t}`,
        )
        if (process.env.LANE_STATS) console.log(`STAT endgame placed ${S.length} in try ${t}${t >= 2 && t < 2 + lookTries ? ' (look-ahead)' : ''}`)
        return true
      }
    }
    for (const n of S) {
      stampNet(n, -1)
      n.stamp = undefined
    }
    for (const e of saved) {
      e.n.path = e.path
      e.n.laneAt = e.laneAt
      e.n.laneLayer = e.laneLayer
      e.n.stamp = e.stamp
      e.n.fatLayer = e.fatLayer
      e.n.src = e.src
      e.n.dst = e.dst
      stampNet(e.n, +1)
    }
    log(
      `  endgame: no order fits ${S.length} nets (best ${bestPlaced}) in ${cfg.finishTries} tries`,
    )
    if (process.env.LANE_STATS) console.log(`STAT endgame nofit ${S.length} best ${bestPlaced}`)
    return false
  }

  // ---------- negotiation ----------
  // A different seed gives a different (deterministic) routing order: a cheap, independent retry.
  let rngState = (cfg.seed * 2654435761) >>> 0
  const rng = () => {
    rngState =
      (Math.imul(rngState ^ (rngState >>> 15), 2246822507) + 0x9e3779b9) >>> 0
    return rngState / 4294967296
  }
  const shuffled = cfg.seed
    ? nets
        .map((n) => ({ n, k: rng() }))
        .sort((a, b) => a.k - b.k)
        .map((e) => e.n)
    : [...nets]
  const order = shuffled.sort(
    (a, b) =>
      ({ fat: 0, stub: 1, single: 2 })[a.kind] -
      { fat: 0, stub: 1, single: 2 }[b.kind],
  )
  const gridSignature = [P, X0, Y0, NX, NY, zXL, zXR, LAYERS.join(",")].join("|")
  /** whether a net's (restored) path is clear of everything fixed, as its own search would require */
  function pathClear(n: Net): boolean {
    const path = n.path!,
      sStat = n.kind === "fat" ? staticF : staticT
    for (const st of n.ownPads) applyPad(st, -1)
    let clear = true
    for (let k = 0; k < path.length && clear; k++) {
      const id = path[k],
        l = layerOf(id),
        c = id - l * NN
      if (k > 0 && k < path.length - 1 && sStat[l][c]) clear = false
      if (avoidT[l][c]) clear = false
      if (k === 0) continue
      const pl = layerOf(path[k - 1]),
        pc = path[k - 1] - pl * NN
      if (pl !== l) {
        // a via
        if (staticV[c] && !(crowdOpen[c] && staticV[c] === padV[c])) clear = false
        if (k < path.length - 1 && staticT[l][c]) clear = false
      } else if (pc % NX === zXL && c % NX === zXR && zXR - zXL > 1) {
        // the tuning lane across the zone
        if (laneBlocked[l][(c / NX) | 0]) clear = false
      }
    }
    for (const st of n.ownPads) applyPad(st, +1)
    return clear
  }
  /** Restores the routes of `cfg.warm` that are still clear; returns the nets left to route, or null
   * when there is nothing to restore. */
  function restoreWarm(): Set<Net> | null {
    const warm = cfg.warm
    if (process.env.WARM_DEBUG) console.log('WARM', !!warm, warm?.signature, gridSignature, warm ? Object.keys(warm.nets).slice(0,4) : '', nets.slice(0,4).map((n) => n.label))
    if (!warm || warm.signature !== gridSignature) return null
    const kinds = { fat: 0, stub: 1, single: 2 }
    let restored = 0
    for (const n of [...nets].sort((a, b) => kinds[a.kind] - kinds[b.kind])) {
      const w = warm.nets[n.label]
      // a pair's stubs follow its centreline: without the centreline they are routed afresh
      if (!w || (n.kind === "stub" && !n.pair!.fat.path)) continue
      const cold = {
        path: n.path,
        laneAt: n.laneAt,
        laneLayer: n.laneLayer,
        fatLayer: n.fatLayer,
        exactVias: n.exactVias,
        lenWeight: n.lenWeight,
        src: n.src,
        dst: n.dst,
      }
      Object.assign(n, w, { path: [...w.path] })
      if (process.env.WARM_DEBUG) console.log('WARM net', n.label, n.kind, pathClear(n))
      if (!pathClear(n)) {
        Object.assign(n, cold)
        continue
      }
      buildStamp(n)
      stampNet(n, +1)
      restored++
    }
    if (!restored) return null
    for (const n of nets) n.active = true
    const open = new Set<Net>()
    for (const n of nets) {
      if (n.path) continue
      open.add(n)
      if (n.pair) {
        open.add(n.pair.fat)
        for (const st of n.pair.stubs) open.add(st)
      }
    }
    log(`  warm start: ${restored} routes kept, ${open.size} to route`)
    return open
  }
  /** a conflict-free state was reached with members over their windows (see wantedWindows) */
  /** nets whose lone lengths have been checked against their pinned window (see loneLengths) */
  const loneChecked = new Set<Net>()
  /** Each net's length routed with every net of this stage lifted (only the fixed copper in its way): no
   * route of it in this stage can be shorter. Every net is put back as it was. */
  function loneLengths(ms: Net[]): Map<Net, number> {
    const out = new Map<Net, number>()
    const lifted = nets.filter((n) => n.active && n.path)
    const saved = lifted.map((n) => ({
      n,
      path: n.path,
      laneAt: n.laneAt,
      laneLayer: n.laneLayer,
      stamp: n.stamp,
      fatLayer: n.fatLayer,
      src: n.src,
      dst: n.dst,
      exactVias: n.exactVias,
    }))
    const oldPres = presFac,
      capBefore = routeStepCap,
      e0 = expansions
    for (const n of lifted) {
      stampNet(n, -1)
      n.stamp = undefined
    }
    presFac = 1e5
    routeStepCap = cfg.finishRouteSteps
    // the search prices length alone: no history, territory or look-ahead, and each net weighted to its
    // length (so its route is its shortest up to via costs)
    const hist = histT.slice(),
      terr = terrT.slice(),
      look = lookT,
      zero = () => new Float32Array(NN)
    for (let l = 0; l < histT.length; l++) histT[l] = zero()
    for (let g = 0; g < terrT.length; g++) terrT[g] = LAYERS.map(() => zero())
    lookT = null
    try {
      for (const m of ms) {
        const w = m.lenWeight
        m.lenWeight = Math.max(w, cfg.overWeightMax)
        try {
          if (ripAndRoute(m)) out.set(m, baseOf(m))
        } finally {
          m.lenWeight = w
        }
        stampNet(m, -1)
        m.stamp = undefined
      }
    } finally {
      hist.forEach((a, l) => (histT[l] = a))
      terr.forEach((a, g) => (terrT[g] = a))
      lookT = look
      presFac = oldPres
      routeStepCap = capBefore
      endgameWork += expansions - e0
      for (const e of saved) {
        stampNet(e.n, -1)
        Object.assign(e.n, {
          path: e.path,
          laneAt: e.laneAt,
          laneLayer: e.laneLayer,
          stamp: e.stamp,
          fatLayer: e.fatLayer,
          src: e.src,
          dst: e.dst,
          exactVias: e.exactVias,
        })
        stampNet(e.n, +1)
      }
    }
    return out
  }
  /** per bus: settled states in which members were over its pinned window by more than cfg.pinnedOverMm */
  const farOverBus = new Map<string, number>()
  /** per bus: over the settled states in which it was well over its window, the least length of its longest member */
  const busNeed = new Map<string, number>()
  /** the windows asked for by an early end (see cfg.pinnedWindowExit) */
  let exitWant: Record<string, [number, number]> | null = null
  let zeroOver = false
  /** nets with no path even on the open board (see negotiate) */
  const walledIn: Net[] = []
  function* negotiate(): Generator<number, boolean> {
    // Only nets that are in conflict (or whose reservation changed) are ripped up: re-routing settled
    // nets every round makes crossing pairs swap places for ever instead of one of them taking a via.
    let dirty: Set<Net> | null = null,
      best = Infinity,
      bestAt = 0,
      kicks = 0,
      phase = 0,
      lastFinish = -1e9
    let finishFails = 0,
      overFails = 0
    const roundStart: number[] = [] // negotiation search work done before each round (endgame work excluded)
    const phases: string[][] = process.env.ONLY_NETS
      ? [process.env.ONLY_NETS.split(",")]
      : cfg.phases?.length
        ? cfg.phases
        : [srj.connections.map((c: any) => c.name)]
    {
      const first = new Set(phases[0])
      for (const n of nets)
        n.active = (
          n.pair ? n.pair.conns.map((c: any) => c.name) : [n.conn.name]
        ).some((x: string) => first.has(x))
    }
    // A net that cannot reach its target on the board as it stands, before any other net of this run
    // is routed, cannot in any order: the run ends here and names those nets, instead of negotiating
    // the others around a net that will never arrive.
    for (const n of nets)
      if (n.kind === "single" && !withExemptions(n, () => reachable(n)))
        walledIn.push(n)
    if (walledIn.length) {
      if (process.env.WALL_DEBUG) for (const n of walledIn) withExemptions(n, () => {
        reachable(n) // leaves REACHED at reachGen
        const dc = n.dst % NN, di = dc % NX, dj = (dc / NX) | 0, R = Math.round(1.2 / P)
        const seen: Record<string, number> = {}; let viaOk = 0, viaStatic = 0, viaNoStitch = 0
        for (let j = dj - R; j <= dj + R; j++) for (let i = di - R; i <= di + R; i++) { if (i < 0 || j < 0 || i >= NX || j >= NY) continue; const c = j * NX + i
          for (let l = 0; l < NL; l++) for (let v = 0; v < VIA_STATES; v++) if (REACHED[c + (l + NL * v) * NN] === reachGen) seen[`${LAYERS[l]}/v${v}`] = (seen[`${LAYERS[l]}/v${v}`] ?? 0) + 1
          if (staticV[c] && !(crowdOpen[c] && staticV[c] === padV[c])) viaStatic++
          else if (stitching && stitching.price(0, NL - 1, c, 1) === Infinity) viaNoStitch++
          else viaOk++ }
        console.log("WALLED-AT-DST", n.label, "dst layer", LAYERS[layerOf(n.dst)], "reached within 1.2 mm of dst:", JSON.stringify(seen), "| via cells there: ok", viaOk, "fixed copper", viaStatic, "no stitching site", viaNoStitch, "| top cells static there", (() => { let k = 0; for (let j = dj - R; j <= dj + R; j++) for (let i = di - R; i <= di + R; i++) if (staticT[0][j * NX + i]) k++; return k })(), "of", (2 * R + 1) ** 2)
      })
      if (process.env.WALL_DEBUG) console.log("WALLED", walledIn.map((n) => `${n.label} stitchless=${withExemptions(n, () => reachable(n, false))} src=${JSON.stringify(xy(n.src % NN))} dst=${JSON.stringify(xy(n.dst % NN))}`).join("; "))
      log(`  no path on the open board: ${walledIn.map((n) => `${n.label}${withExemptions(n, () => reachable(n, false)) ? " (for want of a stitching site)" : ""}`).join(", ")}`)
      return false
    }
    const warmOpen = restoreWarm()
    if (warmOpen) {
      dirty = warmOpen
      phase = phases.length - 1
      // the kept routes are a settled solution: the nets still to route go around them from the first
      // pass, as at the end of a negotiation, instead of opening it again
      presFac = cfg.presMax
    }
    for (let it = 0; it < cfg.maxIters; it++) {
      if (it) yield expansions
      if (process.env.LANE_STATS && it) { const now = performance.now(); console.log(`STAT it ${it} routes ${statRoutes} exp ${expansions - statExp} ms ${(now - statT).toFixed(0)} NX ${NX} NY ${NY} perRoute ${((expansions - statExp) / Math.max(1, statRoutes)).toFixed(0)}`); statRoutes = 0; statExp = expansions; statT = now }
      iterations = it + 1
      roundStart[it] = expansions - endgameWork
      for (const n of order)
        if (n.active && (!dirty || dirty.has(n)))
          if (!ripAndRoute(n)) log(`  no path for ${n.label}`)
      let total = 0
      const bad: string[] = []
      dirty = new Set()
      for (const n of nets) {
        if (!n.active) continue
        const c = conflictsOf(n, cfg.histInc)
        if (c) {
          total += c
          bad.push(n.label)
          dirty.add(n)
          if (n.pair) {
            dirty.add(n.pair.fat)
            for (const st of n.pair.stubs) dirty.add(st)
          }
        }
      }
      // A pair whose members carry unequal vias, or more than a signal may, moves off its balls'
      // layer: there each member changes layer once at each end.
      for (const pair of pairs) {
        if (!pair.fat.active || pair.fat.exactVias === 2) continue
        const viasOf = (st: Net) =>
          (st.path ?? []).filter(
            (id, k, a) => k > 0 && layerOf(id) !== layerOf(a[k - 1]),
          ).length
        const member = (m: 0 | 1) =>
          pair.stubs
            .filter((st) => st.member === m)
            .reduce((sum, st) => sum + viasOf(st), 0)
        const [a, b] = [member(0), member(1)]
        if (a === b && a <= cfg.maxViasPerSignal) continue
        pair.fat.exactVias = 2
        total++
        dirty.add(pair.fat)
        for (const st of pair.stubs) dirty.add(st)
        log(`  ${pair.fat.label}: member vias ${a}/${b} -> pair moves off the terminal layer (equal vias)`)
      }
      // A pair whose stubs keep finding no way to its gather points leaves its balls another way.
      for (const pair of pairs) {
        if (!pair.fat.active || !pair.applyPick || !pair.picks) continue
        const lost = pair.stubs.some((st) => !st.path)
        pair.stubless = lost ? (pair.stubless ?? 0) + 1 : 0
        if (pair.stubless < cfg.repickAfter || pair.pickAt! + 1 >= pair.picks.length) continue
        for (const m of [pair.fat, ...pair.stubs]) {
          stampNet(m, -1)
          m.stamp = undefined
          m.path = undefined
          m.laneAt = undefined
        }
        pair.applyPick(pair.pickAt! + 1)
        pair.stubless = 0
        total++
        if (dirty) {
          dirty.add(pair.fat)
          for (const st of pair.stubs) dirty.add(st)
        }
        log(`  ${pair.fat.label}: its stubs have no path; leaves its balls another way (${pair.pickAt! + 1} of ${pair.picks.length})`)
      }
      if (!cfg.incremental) dirty = null
      if (dirty && cfg.neighbourRip > 0 && total) {
        const R = cfg.neighbourRip
        const hot = new Uint8Array(NN)
        const Rc = Math.ceil(R / P)
        for (const n of [...dirty]) {
          if (!n.path) continue
          withExemptions(n, () => {
            const occ = n.kind === "fat" ? occF : occT
            for (const id of n.path!) {
              const l = layerOf(id),
                c = id - l * NN
              if (!occ[l][c]) continue
              const ci = c % NX,
                cj = (c / NX) | 0
              for (let dj = -Rc; dj <= Rc; dj += 2)
                for (let di = -Rc; di <= Rc; di += 2) {
                  const i = ci + di,
                    j = cj + dj
                  if (i >= 0 && j >= 0 && i < NX && j < NY) hot[j * NX + i] = 1
                }
            }
          })
        }
        for (const n of nets) {
          if (!n.active || !n.path || dirty.has(n) || n.kind === "stub") continue
          if (n.path.some((id) => hot[id % NN])) {
            dirty.add(n)
            if (n.pair) {
              dirty.add(n.pair.fat)
              for (const st of n.pair.stubs) dirty.add(st)
            }
          }
        }
      }
      // A net that stays in conflict while close to its length cap has no other way round: its
      // neighbours have to make room, so it gains priority and takes its direct route through them.
      for (const n of nets) {
        if (n.kind === "stub" || !n.active) continue
        const hit = dirty ? dirty.has(n) : false
        n.stuckRounds = hit ? (n.stuckRounds ?? 0) + 1 : 0
        if (
          n.stuckRounds > cfg.stuckRounds &&
          n.path &&
          pathLen(n.path) > capOf(n) - cfg.capMargin
        ) {
          n.lenWeight = Math.min(
            n.lenWeight * cfg.stuckBoost,
            cfg.overWeightMax,
          )
          n.stuckRounds = 0
        }
      }
      if (total < best) {
        best = total
        bestAt = it
      }
      if (
        total &&
        bad.length <= cfg.finishAt &&
        it - bestAt > cfg.finishAfter &&
        it - lastFinish > cfg.finishAfter &&
        dirty
      ) {
        lastFinish = it
        const fT = performance.now(), fE = expansions, fR = statRoutes
        // an endgame that keeps failing here gets less of the negotiation's work each time
        const fOk = finish(
          [...dirty].filter((n) => n.kind !== "stub"),
          Math.max(
            cfg.finishMinWork,
            cfg.finishWorkShare *
              0.5 ** Math.min(finishFails, cfg.finishDecayMax) *
              (expansions - endgameWork - roundStart[Math.max(0, it - cfg.finishAfter)]),
          ),
        )
        finishFails = fOk ? 0 : finishFails + 1
        if (process.env.LANE_STATS) console.log(`STAT finish it ${it} ok ${fOk} ms ${(performance.now() - fT).toFixed(0)} exp ${expansions - fE} routes ${statRoutes - fR}`)
        if (fOk) {
          dirty = new Set()
          best = 0
          bestAt = it
          continue
        }
      }
      if (it - bestAt > cfg.stallIters && total && dirty) {
        if (kicks >= cfg.maxKicks) {
          log(`  stalled at ${total} conflicts for ${cfg.stallIters} rounds`)
          return false
        }
        // Stalled: the nets in conflict have no other way, and their settled neighbours are never asked
        // to move. Rip up everything that passes near the conflicts and renegotiate that neighbourhood.
        kicks++
        const spots: Pt[] = []
        for (const n of dirty ?? []) {
          if (!n.path) continue
          withExemptions(n, () => {
            const occ = n.kind === "fat" ? occF : occT
            for (const id of n.path!) {
              const l = layerOf(id),
                c = id - l * NN
              if (occ[l][c]) spots.push(xy(c))
            }
          })
        }
        const R = cfg.kickRadius * (1 + cfg.kickGrowth * (kicks - 1)),
          near = (n: Net) =>
            !!n.path &&
            n.path.some(
              (id, k) =>
                k % 4 === 0 &&
                spots.some((q) => {
                  const p = xy(id)
                  return Math.abs(p.x - q.x) < R && Math.abs(p.y - q.y) < R
                }),
            )
        const before = dirty?.size ?? 0
        for (const n of nets)
          if (n.active && near(n)) {
            dirty!.add(n)
            if (n.pair) {
              dirty!.add(n.pair.fat)
              for (const st of n.pair.stubs) dirty!.add(st)
            }
          }
        log(
          `  stalled at ${total} conflicts: kick ${kicks}, ripping up ${dirty!.size} nets (was ${before}) within ${R.toFixed(1)} mm`,
        )
        if (process.env.LANE_STATS) console.log(`STAT kick ${kicks} it ${it} conflicts ${total} rip ${dirty!.size}`)
        if (cfg.kickPrivilege) {
          // the ripped neighbourhood renegotiates as if from the start, the rest of the board keeps the
          // pressure it reached (a restart of the whole pressure undoes everything settled elsewhere)
          const mul = Math.min(1, cfg.presRestart / presFac)
          for (const n of dirty!) n.presMul = mul
        } else presFac = cfg.presRestart
        best = Infinity
        bestAt = it
        continue
      }
      if (process.env.ONLY_NETS && !total) {
        for (const n of nets) if (n.active && n.path) console.log("ALONE", n.label, pathLen(n.path).toFixed(1), "vias", viaCount(n), "cap", capOf(n).toFixed(1))
        process.exit(0)
      }
      const eT = performance.now()
      const ev =
        it % cfg.evalEvery === cfg.evalEvery - 1 || !total ? evaluate(!total) : null
      if (ev)
        for (const n of nets)
          if (n.presMul !== undefined) {
            const owner = n.kind === "stub" ? n.pair!.fat : n
            if (!ev.over.includes(owner)) n.presMul = undefined
          }
      if (process.env.LANE_STATS && ev) console.log(`STAT eval it ${it} ms ${(performance.now() - eT).toFixed(0)} total ${total}`)
      if (process.env.PAIR_DEBUG && ev && !total && !ev.ok) console.log(`EVAL it ${it} ok=${ev.ok} over=${ev.over.map((v: any) => `${v.label}:${v.base?.toFixed(2)}>${v.top?.toFixed(2)}`).join(',')} untunable=${ev.untunable.map((v: any) => v.label).join(',')} msgs=${ev.msgs.slice(0, 4).join(' ; ')}`)
      if (process.env.ZERO_DUMP && ev && !total && !ev.ok && !(globalThis as any).__zeroDumped) {
        ;(globalThis as any).__zeroDumped = true
        require("node:fs").writeFileSync(process.env.ZERO_DUMP, JSON.stringify({ traces: emit(), over: ev.over.map((v) => [v.label, v.base, v.top]) }))
      }
      if (process.env.CONF_DEBUG && total > 0 && total <= +(process.env.CONF_MAX ?? 4))
        for (const n of nets.filter((m) => m.active && m.path && conflictsOf(m, 0))) {
          const kinds = confKinds(n)
          console.log(`CONF it ${it} ${n.label}: ${kinds.slice(0, 8).join("; ")}`)
        }
      if (process.env.LANE_STATS && (it % 5 === 4 || !total))
        console.log(`ITER ${it} pres=${presFac.toFixed(1)} conflicts=${total} nets=${bad.length} ${bad.slice(0, 10).join(",")}` + (ev ? ` over=${ev.over.map((v) => `${v.label}:${v.base!.toFixed(2)}>${v.top!.toFixed(2)}`).join(",")}` : ""))
      if (it % 5 === 4 || !total)
        log(
          `  iter ${it} [${((performance.now() - t0) / 1e3).toFixed(0)}s] pres=${presFac.toFixed(1)} conflicts=${total} nets=${bad.length} ${bad.slice(0, 8).join(",")} vias=${nets.reduce((s, n) => s + viaCount(n), 0)}` +
            (ev
              ? ` | ok=${ev.ok} over=${ev.over.map((v) => `${v.label}:${v.base!.toFixed(2)}>${v.top!.toFixed(2)}`).join(",")} ${ev.msgs.slice(0, 3).join("; ")}`
              : ""),
        )
      if (!total && ev?.ok) {
        if (process.env.MODEL_DUMP && phase >= phases.length - 1)
          require("node:fs").writeFileSync(
            `${process.env.MODEL_DUMP}.${Date.now()}.json`,
            JSON.stringify(nets.filter((m) => m.path).map((m) => ({ label: m.label, kind: m.kind, laneAt: m.laneAt, fatLayer: m.fatLayer ?? null, raw: m.path!.slice(0, 3), NN, NL, layers: LAYERS, path: m.path!.map((id) => { const q = xy(id % NN); return [+q.x.toFixed(3), +q.y.toFixed(3), LAYERS[layerOf(id)]] }) }))),
          )
        if (process.env.STRIPCHK) {
          for (const n of nets) {
            if (!n.active || n.kind !== "single" || !n.stamp?.lane || n.target === undefined) continue
            const e = (n.target - n.base!) / LD[n.laneLayer!]
            const need = e <= 1e-6 ? 0 : Math.max(0, Math.ceil((singleBumps(e).a + 0.004 + LP) / P - 1e-9) - 5)
            const [l, a, b] = n.stamp.lane
            const row = ((n.path![n.laneAt!] % NN) / NX) | 0
            let other = 0
            for (let j = a; j <= b; j++) if (occLane[l][j] > 1) other++
            console.log(`STRIPCHK ${n.label} row ${row} stamp ${a}..${b} above ${n.above} need ${need} e ${e.toFixed(3)} amp ${singleBumps(e).a.toFixed(3)} shared ${other}`)
          }
        }
        if (phase >= phases.length - 1) return true
        // Soft staging: the next, less important group joins. The nets already placed stay where they
        // are but are not frozen: one that walls in a newcomer is ripped up like any net in conflict.
        phase++
        const add = new Set(phases[phase])
        let cnt = 0
        for (const n of nets) {
          const names = n.pair
            ? n.pair.conns.map((c: any) => c.name)
            : [n.conn.name]
          if (!n.active && names.some((x: string) => add.has(x))) {
            n.active = true
            dirty!.add(n)
            cnt++
          }
        }
        log(`  phase ${phase}: +${cnt} nets at iter ${it}`)
        presFac = cfg.presRestart
        best = Infinity
        bestAt = it
        kicks = 0
        continue
      }
      if (ev && dirty) {
        for (const n of ev.changed) dirty.add(n)
        if (!total)
          for (const n of ev.over) {
            dirty.add(n)
            if (n.pair) for (const st of n.pair.stubs) dirty.add(st)
          }
      }
      if (!total && ev && ev.untunable.length && dirty) {
        // Conflict-free, but a pair's members differ by more than a trim can absorb: its stubs take the
        // short way with rising priority and the nets in their way are renegotiated.
        for (const n of ev.untunable) {
          dirty.add(n)
          // Delay-aware matching: members whose stubs carry different via counts (the rear member
          // passing under its partner's ball) differ by whole via barrels, more than a trim can absorb.
          // Such a pair moves off its terminals' layer, so each member changes layer once at each end:
          // equal vias, equal barrels, and the rear member no longer needs to pass under its partner.
          if (cfg.layerZ && n.exactVias !== 2) {
            const vias = (st: Net) =>
              (st.path ?? []).filter((id, k, a) => k > 0 && ((id / NN) | 0) !== ((a[k - 1] / NN) | 0)).length
            const st = n.pair!.stubs,
              v0 = vias(st[0]) + vias(st[1]),
              v1 = vias(st[2]) + vias(st[3])
            if (v0 !== v1) {
              n.exactVias = 2
              log(`  ${n.label}: member vias ${v0}/${v1} -> pair moves off the terminal layer (symmetric vias)`)
            }
          }
          for (const st of n.pair!.stubs) {
            st.lenWeight = Math.min(
              st.lenWeight * cfg.stubBoost,
              cfg.overWeightMax,
            )
            dirty.add(st)
          }
          // The copper that makes a member detour is asked to move: each stub's short way on the board
          // as it stands without the other nets is found, and the nets on it are rerouted with its cells
          // priced up, so they leave the pair's way instead of the pair going round them for ever.
          if (cfg.untunableYield) for (const m of yieldTo(n)) dirty.add(m)
          // Once the stubs cannot be weighted any further the same search returns the same centreline
          // again. A centreline that cannot hold the pair's trims is then priced like one in conflict:
          // each round it stays untunable its cells cost more, until a route beside it is the cheaper.
          if (
            n.pair!.stubs.every((st) => st.lenWeight >= cfg.overWeightMax)
          )
            for (const id of n.path ?? []) {
              const l = layerOf(id)
              histT[l][id - l * NN] += cfg.histInc
            }
        }
        presFac = Math.max(cfg.presRestart, presFac / 4)
      }
      if (!total && ev && ev.over.length) zeroOver = true
      // A member over a window pinned by an earlier stage's members is routed with this whole stage lifted,
      // once per net: if even that route is well over the window, no negotiation can bring it in, and the
      // run ends at once with the window it needs.
      if (ev && ev.over.length && cfg.pinnedWindowExit) {
        const cand = ev.over.filter(
          (n) =>
            n.kind === "single" &&
            n.bus &&
            !cfg.noPinnedExit.includes(n.bus.busId) &&
            !loneChecked.has(n) &&
            n.base! > n.top! + cfg.pinnedOverMm &&
            wantedWindows({ [n.bus.busId]: n.base! }, true)[n.bus.busId],
        )
        for (const n of cand) loneChecked.add(n)
        if (cand.length) {
          const lone = loneLengths(cand)
          const minTop: Record<string, number> = {}
          for (const [n, len] of lone)
            if (len > n.top! + cfg.loneOverMm)
              minTop[n.bus!.busId] = Math.max(minTop[n.bus!.busId] ?? 0, len)
          if (process.env.PINNED_DEBUG)
            console.log(`LONECHK it ${it} ${[...lone].map(([n, l]) => `${n.label} ${n.base!.toFixed(2)}/${l.toFixed(2)}>${n.top!.toFixed(2)}`).join(" ")}`)
          const want = Object.keys(minTop).length ? wantedWindows(minTop, true) : {}
          for (const b of Object.keys(want)) if (minTop[b] === undefined) delete want[b]
          if (Object.keys(want).length) {
            exitWant = want
            log(
              `  members over windows pinned by an earlier stage even with this stage lifted: ${Object.entries(exitWant)
                .map(([b, w]) => `${b} wants ${w[0].toFixed(2)}-${w[1].toFixed(2)}`)
                .join(", ")}`,
            )
            if (process.env.LANE_STATS) console.log(`STAT lone-exit it ${it} ${JSON.stringify(exitWant)}`)
            return false
          }
        }
      }
      // A member that keeps settling over a window the members of an earlier stage pinned (a strobe
      // routed with the pairs) cannot be helped here: the window cannot follow it past those members.
      // The run ends at once with the window it needs (wantWindows), for the earlier stage to tune to.
      if (!total && ev && ev.over.length && cfg.pinnedWindowExit) {
        // a bus whose members (any of them) settle well over its window, again and again; the shortest
        // length each such member settled at is what the window has to reach
        // Per bus, its longest member in this settled state. Over the states in which the bus was well over
        // its window, the least of those is the room it asks for: whichever member it was, one has had to
        // take the long way each time, and the earlier stage has to leave at least that much.
        const longest = new Map<string, number>(),
          topOf = new Map<string, number>()
        for (const n of nets)
          if (n.active && n.kind !== "stub" && n.bus && Number.isFinite(n.base ?? Infinity)) {
            longest.set(n.bus.busId, Math.max(longest.get(n.bus.busId) ?? 0, n.base!))
            if (n.top !== undefined) topOf.set(n.bus.busId, n.top)
          }
        const far = new Set<string>()
        for (const n of ev.over)
          if (n.bus && !cfg.noPinnedExit.includes(n.bus.busId) && n.base! > n.top! + cfg.pinnedOverMm) far.add(n.bus.busId)
        for (const b of far) {
          farOverBus.set(b, (farOverBus.get(b) ?? 0) + 1)
          busNeed.set(b, Math.min(busNeed.get(b) ?? Infinity, longest.get(b)!))
        }
        const minTop: Record<string, number> = {}
        for (const b of far)
          if (farOverBus.get(b)! >= cfg.pinnedExitAfter && busNeed.get(b)! > (topOf.get(b) ?? Infinity) + cfg.pinnedOverMm)
            minTop[b] = busNeed.get(b)!
        // only a window pinned by an earlier stage's members is a reason to stop (wantedWindows skips the rest)
        const want = Object.keys(minTop).length ? wantedWindows(minTop) : {}
        if (process.env.PINNED_DEBUG) console.log(`PINCHK it ${it} far ${[...far]} counts ${JSON.stringify([...farOverBus])} minTop ${JSON.stringify(minTop)} want ${JSON.stringify(want)}`)
        const pinned = ev.over.filter((n) => n.bus && want[n.bus.busId] && minTop[n.bus.busId] !== undefined)
        if (pinned.length) {
          exitWant = Object.fromEntries(Object.entries(want).filter(([b]) => minTop[b] !== undefined))
          log(
            `  ${pinned.map((n) => n.label).join(", ")} settle over windows pinned by an earlier stage: ${Object.entries(want)
              .map(([b, w]) => `${b} wants ${w[0].toFixed(2)}-${w[1].toFixed(2)}`)
              .join(", ")}`,
          )
          if (process.env.LANE_STATS) console.log(`STAT pinned-exit it ${it} ${pinned.map((n) => n.label).join(",")} ${JSON.stringify(want)}`)
          return false
        }
      }
      if (
        !total &&
        ev &&
        ev.over.length &&
        ev.over.length <= 2 * cfg.finishMax &&
        !ev.untunable.length &&
        // the endgame re-places single nets; a long pair is weighted up by the negotiation below
        ev.over.some((n) => n.kind === "single")
      ) {
        // Conflict-free with a few nets too long: the endgame re-places them and their neighbours, each
        // net's search held to its window, before the negotiation is reopened for them.
        const wasCap = cfg.windowCap
        cfg.windowCap = true
        // the furthest over first: the endgame re-places at most finishMax nets at a time
        const worst = ev.over
          .filter((n) => n.kind === "single")
          .sort((a, b) => b.base! - b.top! - (a.base! - a.top!))
          .slice(0, Math.max(1, cfg.finishMax >> 1))
        // first each long net alone, every other net fixed and its window a hard cap: most come back
        // within it by a route the others leave free, without disturbing anything
        const left = worst.filter((n) => !reshortAlone(n))
        if (left.length < worst.length)
          log(`  endgame: ${worst.length - left.length} of ${worst.length} long nets back in their windows alone`)
        const fOk =
          !left.length ||
          finish(
            left,
            cfg.finishWorkShare *
              0.5 ** Math.min(overFails, cfg.finishDecayMax) *
              (expansions - endgameWork - roundStart[Math.max(0, it - cfg.finishAfter)]),
          )
        cfg.windowCap = wasCap
        overFails = fOk ? 0 : overFails + 1
        if (process.env.LANE_STATS) console.log(`STAT over-endgame it ${it} over ${ev.over.length} ok ${fOk} left ${left.length}/${worst.length} [${ev.over.map((n) => `${n.label} ${n.kind} base ${n.base?.toFixed(2)} top ${n.top?.toFixed(2)}`).join('; ')}]`)
        if (fOk) {
          dirty = new Set()
          continue
        }
      }
      if (!total && ev && ev.over.length) {
        // Conflict-free but a net is longer than its window allows: the others have settled on its
        // direct route. Reopen the negotiation with that net weighted up so it can take the route back.
        for (const n of ev.over)
          n.lenWeight = Math.min(n.lenWeight * cfg.overBoost, cfg.overWeightMax)
        // the rest of the board stays settled: only the long nets come back, at the pressure reached, and
        // the nets on their short routes have to make room (restarting the pressure rips up everything)
        if (cfg.overPrivilege) {
          // only the long nets come back as if the negotiation restarted: they take their short routes
          // back at the restart pressure, while the settled nets keep the pressure reached and move aside
          const mul = Math.min(1, cfg.presRestart / presFac)
          for (const n of ev.over) {
            n.presMul = mul
            if (n.pair) for (const st of n.pair.stubs) st.presMul = mul
          }
        } else if (!cfg.overKeepPressure) presFac = Math.max(cfg.presRestart, presFac / cfg.overPresDiv)
        continue
      }
      presFac = Math.min(presFac * cfg.presGrowth, cfg.presMax)
    }
    return false
  }

  // ---------- output ----------
  function emit(): any[] {
    const traces: any[] = []
    const wire = (p: Pt, l: number) => ({
      route_type: "wire",
      x: +p.x.toFixed(5),
      y: +p.y.toFixed(5),
      layer: LAYERS[l],
      width: cfg.w,
    })
    // a node that is a terminal's grid node is emitted at the terminal's exact centre, so a via-in-pad is centred
    const exactAt = new Map<number, Pt>()
    for (const c of origProblem.connections)
      for (const q of c.pointsToConnect)
        exactAt.set(nodeOf(q), { x: q.x, y: q.y })
    const fromIds = (ids: number[]): any[] => {
      const r: any[] = []
      for (let k = 0; k < ids.length; k++) {
        const id = ids[k],
          l = layerOf(id),
          p = exactAt.get(id % NN) ?? xy(id)
        if (k && layerOf(ids[k - 1]) !== l)
          r.push({
            route_type: "via",
            x: +p.x.toFixed(5),
            y: +p.y.toFixed(5),
            from_layer: LAYERS[layerOf(ids[k - 1])],
            to_layer: LAYERS[l],
            via_diameter: cfg.viaD,
            via_hole_diameter: cfg.viaHole,
          })
        r.push(wire(p, l))
      }
      return r
    }
    // A V-notch: wire points A, B, C on one layer where A to C is at most about two grid steps
    // and B sits off that line. The grid search leaves one where a lane joins a path; it adds
    // nothing but a same-net sliver. Cut it while the net keeps `allowance` mm of length to give.
    const cutNotches = (route: any[], allowance: number) => {
      const r = [...route]
      let left = allowance
      for (let i = 1; i < r.length - 1; i++) {
        const a = r[i - 1],
          b = r[i],
          c = r[i + 1]
        if (
          [a, b, c].some((p) => p.route_type !== "wire" || p.layer !== b.layer)
        )
          continue
        const ac = Math.hypot(c.x - a.x, c.y - a.y),
          abc =
            Math.hypot(b.x - a.x, b.y - a.y) + Math.hypot(c.x - b.x, c.y - b.y)
        if (ac <= 2.2 * P && abc > ac + 0.4 * P && abc - ac <= left) {
          r.splice(i, 1)
          left -= abc - ac
          i = Math.max(0, i - 2)
        }
      }
      return r
    }
    const tidy = (route: any[], notchAllowance = 0) => {
      const out: any[] = []
      for (const r of cutNotches(route, notchAllowance)) {
        const m = out.length
        if (
          r.route_type === "wire" &&
          m &&
          out[m - 1].route_type === "wire" &&
          out[m - 1].layer === r.layer &&
          Math.hypot(out[m - 1].x - r.x, out[m - 1].y - r.y) < 1e-7
        )
          continue
        if (
          r.route_type === "wire" &&
          m >= 2 &&
          out[m - 1].route_type === "wire" &&
          out[m - 2].route_type === "wire" &&
          out[m - 1].layer === r.layer &&
          out[m - 2].layer === r.layer
        ) {
          const cr =
              (out[m - 1].x - out[m - 2].x) * (r.y - out[m - 1].y) -
              (out[m - 1].y - out[m - 2].y) * (r.x - out[m - 1].x),
            dot =
              (out[m - 1].x - out[m - 2].x) * (r.x - out[m - 1].x) +
              (out[m - 1].y - out[m - 2].y) * (r.y - out[m - 1].y)
          if (Math.abs(cr) < 1e-9 && dot >= 0) {
            out[m - 1] = r
            continue
          }
        }
        out.push(r)
      }
      return out
    }
    const trace = (c: any, route: any[], notchAllowance = 0) =>
      traces.push({
        type: "pcb_trace",
        pcb_trace_id: `ddr_lane_${c.name}`,
        connection_name: c.name,
        source_trace_id: c.source_trace_id ?? c.name,
        route: tidy(route, notchAllowance),
      })
    // a single may give up length down to the bottom of its window; pair members keep theirs (pair skew)
    const allowanceOf = (n: Net) =>
      !cfg.cutNotches
        ? 0
        : n.lo === undefined
          ? Infinity
          : Math.max(0, n.target! - n.lo - 1e-6)
    for (const n of nets) {
      if (n.kind === "single") {
        const { a, b } = singleParts(n),
          pads = sortedPads(n.conn),
          u = xy(a.at(-1)!),
          v = xy(b[0]),
          l = n.laneLayer!
        trace(
          n.conn,
          [
            wire(pads[0], LOf(pads[0])),
            ...fromIds(a),
            ...singleLane(u.x, v.x, u.y, (n.target! - n.base!) / LD[l])
              .slice(1)
              .map((q) => wire(q, l)),
            ...fromIds(b).slice(1),
            wire(pads[1], LOf(pads[1])),
          ],
          allowanceOf(n),
        )
      } else if (n.kind === "fat") {
        const pr = n.pair!,
          t = pairTune(n, n.target!),
          mem = pairMembers(n, t.ec, t.trims).pts
        for (const m of [0, 1]) {
          const pads = sortedPads(pr.conns[m]),
            j = joinMember(n, m, mem[m])
          trace(pr.conns[m], [
            wire(pads[0], LOf(pads[0])),
            ...fromIds(j.a),
            ...j.mem.map((q) => wire(q, n.fatLayer ?? 0)),
            ...fromIds([...j.b].reverse()),
            wire(pads[1], LOf(pads[1])),
          ])
        }
      }
    }
    // the reserved stitching sites become through vias of their reference nets
    const stitched = new Set<number>()
    for (const n of nets)
      for (const coded of (n.stamp?.stitch ?? []).filter((_, k) => k % 2)) {
        if (coded < 0 || stitched.has(coded)) continue
        stitched.add(coded)
        const at = xy(coded % NN),
          net = stitchNets[(coded / NN) | 0]
        traces.push({
          type: "pcb_trace",
          pcb_trace_id: `ddr_stitch_${net}_${coded % NN}`,
          connection_name: net,
          // a via with its wire ends on both layers, as every drawn layer change has
          route: [
            { route_type: "wire", x: +at.x.toFixed(5), y: +at.y.toFixed(5), width: cfg.w, layer: "top" },
            {
              route_type: "via",
              x: +at.x.toFixed(5),
              y: +at.y.toFixed(5),
              from_layer: "top",
              to_layer: "bottom",
              via_diameter: cfg.viaD,
              via_hole_diameter: cfg.viaHole,
            },
            { route_type: "wire", x: +at.x.toFixed(5), y: +at.y.toFixed(5), width: cfg.w, layer: "bottom" },
          ],
        })
      }
    return traces
  }

  // ---------- main ----------
  log(
    `grid ${NX}x${NY} @${P}mm, ${nets.filter((n) => n.kind === "single").length} single nets, ${pairs.length} pairs, lane ${laneLen.toFixed(2)}mm (${kSingle} bumps, ${kPair} pair bumps)`,
  )
  for (const pr of pairs)
    log(
      `  pair ${pr.fat.label}: leaves ${JSON.stringify(pr.d[0])} at (${pr.G[0].x.toFixed(2)},${pr.G[0].y.toFixed(2)}), arrives from ${JSON.stringify(pr.d[1])} at (${pr.G[1].x.toFixed(2)},${pr.G[1].y.toFixed(2)})`,
    )
  const success = yield* negotiate()
  if (success) {
    log(`SOLVED in ${((performance.now() - t0) / 1e3).toFixed(0)}s`)
    const out = emit()
    // Self-check on the emitted copper, with the same delay model the matching used: each pair's
    // member skew, against the model's own value, so a gap between the two shows up here.
    const emittedLen = (name: string) => {
      let s = 0
      for (const t of out.filter((t: any) => t.connection_name === name)) {
        const r = t.route
        for (let k = 1; k < r.length; k++) {
          const a = r[k - 1], b = r[k]
          if (a.route_type === "wire" && b.route_type === "wire" && a.layer === b.layer)
            s += Math.hypot(b.x - a.x, b.y - a.y) * LD[Math.max(0, LAYERS.indexOf(a.layer))]
          if (b.route_type === "via") s += viaEq(LAYERS.indexOf(b.from_layer), LAYERS.indexOf(b.to_layer))
        }
      }
      return s + fixedOf(name)
    }
    if (process.env.LANE_DEBUG) {
      // the drawn copper against the length model, worst nets first
      const off = nets
        .filter((n) => n.kind === "single" && n.target !== undefined)
        .map((n) => ({ n, d: emittedLen(n.conn.name) - n.target! }))
        .sort((p, q) => Math.abs(q.d) - Math.abs(p.d))
      log(
        `window drawn-minus-model: ${off
          .slice(0, 6)
          .map((e) => `${e.n.label} ${e.d.toFixed(3)} (target ${e.n.target!.toFixed(2)}, vias ${viaCount(e.n)})`)
          .join("; ")}`,
      )
    }
    for (const pr of pairs) {
      const [a, b] = pr.conns.map((c: any) => emittedLen(c.name))
      const mdl = pairTune(pr.fat, pr.fat.target ?? 0)
      const mm = [0, 1].map((k) => joinMember(pr.fat, k, pairMembers(pr.fat, mdl.ec, mdl.trims).pts[k]).len)
      log(`  pair ${pr.fat.label}: emitted skew ${(a - b).toFixed(3)} mm (model ${(mm[0] - mm[1]).toFixed(3)} mm)`)
    }
    return {
      solved: true,
      state: {
        signature: gridSignature,
        nets: Object.fromEntries(
          nets
            .filter((n) => n.path)
            .map((n) => [
              n.label,
              {
                path: [...n.path!],
                laneAt: n.laneAt,
                laneLayer: n.laneLayer,
                fatLayer: n.fatLayer,
                exactVias: n.exactVias,
                lenWeight: n.lenWeight,
                src: n.src,
                dst: n.dst,
              },
            ]),
        ),
      },
      traces: out,
      stuck: [],
      log: logLines,
      iterations,
    }
  }
  // Report what is still in the way: nets in conflict or without a path, else the nets over their window.
  const namesOf = (n: Net): string[] =>
    n.pair ? n.pair.conns.map((c: any) => c.name) : [n.conn.name]
  const stuck = new Set<string>()
  for (const n of walledIn) for (const name of namesOf(n)) stuck.add(name)
  for (const n of nets)
    if (!walledIn.length && n.active && (!n.path || conflictsOf(n, 0)))
      for (const name of namesOf(n)) stuck.add(name)
  if (!stuck.size)
    for (const n of evaluate().over)
      for (const name of namesOf(n)) stuck.add(name)
  for (const n of nets) {
    if (!n.active) continue
    if (!n.path) {
      log(`DIAG ${n.label}: no path`)
      continue
    }
    withExemptions(n, () => {
      const path = n.path!,
        occ = n.kind === "fat" ? occF : occT,
        tc: string[] = [],
        vc: string[] = []
      for (let k = 0; k < path.length; k++) {
        const id = path[k],
          l = layerOf(id),
          c = id - l * NN,
          q = xy(c)
        if (occ[l][c]) {
          const who = nets.filter((m) => m !== n && m.stamp && (n.kind === "fat" ? m.stamp.f : m.stamp.t)[l].includes(c)).map((m) => m.label)
          const stitchWho = nets.filter((m) => m.stamp?.stitch.some((v, i) => i % 2 === 1 && v >= 0 && collect([v % NN], D.viaT).includes(c))).map((m) => m.label + "/stitch")
          tc.push(
            `${LAYERS[l][0]}(${q.x.toFixed(2)},${q.y.toFixed(2)})h${histT[l][c].toFixed(0)}[${[...who, ...stitchWho].join("|")}]`,
          )
        }
        if (k && layerOf(path[k - 1]) !== l && occV[c])
          vc.push(
            `(${q.x.toFixed(2)},${q.y.toFixed(2)})h${histV[c].toFixed(0)}`,
          )
      }
      let lane = ""
      if (n.stamp?.lane) {
        const [l, a, b] = n.stamp.lane
        for (let j = Math.max(0, a); j <= Math.min(NY - 1, b); j++)
          if (occLane[l][j]) lane += ` ${LAYERS[l][0]}y${wy(j).toFixed(2)}`
      }
      const sc: string[] = []
      if (n.stamp?.stitch.length) {
        const own = copperOf([n, ...n.ignore]),
          st = n.stamp.stitch
        for (let k = 0; k < st.length; k += 2) {
          const site = st[k + 1] % NN
          const bad =
            st[k + 1] < 0 ||
            occV[site] !== (stitchHeld.has(st[k + 1]) ? 1 : 0) ||
            stitchTouches(site, own.thin, own.wide)
          if (!bad) continue
          const q = xy(st[k]),
            r = st[k + 1] >= 0 ? xy(site) : null
          const near = r
            ? nets.filter((m) => m !== n && m.stamp && (m.stamp.v as any).includes?.(site)).map((m) => m.label)
            : []
          sc.push(`via(${q.x.toFixed(2)},${q.y.toFixed(2)})->${r ? `site(${r.x.toFixed(2)},${r.y.toFixed(2)})[${near.join("|")}]` : "no site"}`)
        }
      }
      if (sc.length) log(`DIAG ${n.label} stitch: ${sc.join(" ")}`)
      if (tc.length || vc.length || lane)
        log(
          `DIAG ${n.label} fatLayer=${n.fatLayer} w=${n.lenWeight.toFixed(1)} len=${pathLen(path).toFixed(1)} cap=${capOf(n).toFixed(1)} trace[${tc.length}]: ${tc.slice(0, 4).join(" ")} .. ${tc.slice(-1).join(" ")} | via: ${vc.join(" ")} | lane:${lane.slice(0, 120)}`,
        )
    })
  }
  log(
    `FAILED after ${((performance.now() - t0) / 1e3).toFixed(0)}s, stuck: ${[...stuck].map(label).join(",")}`,
  )
  if (process.env.HIST_DUMP) {
    const hot: [number, number, string, number][] = []
    for (let l = 0; l < NL; l++)
      for (let c = 0; c < NN; c++)
        if (histT[l][c] > 2) hot.push([+wx(c % NX).toFixed(3), +wy((c / NX) | 0).toFixed(3), LAYERS[l], +histT[l][c].toFixed(1)])
    require("node:fs").writeFileSync(process.env.HIST_DUMP, JSON.stringify(hot))
  }
  let partial: any[] = []
  try {
    for (const n of nets)
      if (n.kind !== "stub" && n.path && Number.isFinite(n.base ?? Infinity))
        n.target = n.base
    partial = emit()
  } catch {}
  return {
    solved: false,
    traces: [],
    partial,
    // the routes as they stand, for a joint run to start from (see the lane solver's splitGroups)
    state: {
      signature: gridSignature,
      nets: Object.fromEntries(
        nets
          .filter((n) => n.path)
          .map((n) => [
            n.label,
            {
              path: [...n.path!],
              laneAt: n.laneAt,
              laneLayer: n.laneLayer,
              fatLayer: n.fatLayer,
              exactVias: n.exactVias,
              lenWeight: n.lenWeight,
              src: n.src,
              dst: n.dst,
            },
          ]),
      ),
    },
    stuck: [...stuck],
    wantWindows: exitWant ?? wantedWindows(),
    blockers: findBlockers(),
    unstitched: walledIn
      .filter((n) => withExemptions(n, () => reachable(n, false)))
      .flatMap(namesOf),
    unreachable: walledIn
      .filter((n) => !withExemptions(n, () => reachable(n, false)))
      .flatMap(namesOf),
    log: logLines,
    iterations,
  } as NegotiatedLaneResult
}
