import { planLaneLayers } from "./plan-lane-layers"
import { BaseSolver } from "@tscircuit/solver-utils"
import type { GraphicsObject } from "graphics-debug"
import { layerColor } from "./layer-colors"
import {
  type LaneRouteState,
  negotiatedLanePasses,
} from "./negotiated-lane-router"
import {
  type ReturnPathRules,
  stitchReservedSites,
  stitchReturnPaths,
} from "./stitch-return-paths"
import {
  type Stackup,
  drawnCopperIssues,
  lengthRuleReports,
} from "./negotiated-route-checks"
import type { SimpleRouteJson, Trace } from "./types"

export interface NegotiatedLaneStage {
  connectionNames: string[]
  /** Router options for this stage only (zone, viaCost, maxIters, ...). */
  options?: Record<string, unknown>
}

export interface NegotiatedLaneOptions {
  /** Routing stages in priority order; derived from bus tolerances when omitted. */
  stages?: NegotiatedLaneStage[]
  /** false: an earlier stage's stitching vias are fixed for the later stages, as placed */
  deferStitching?: boolean
  /** false: no layer plan (see planLaneLayers); the negotiation then finds the layers alone */
  planLayers?: boolean
  /** Tuning-lane band between the two packages along the travel axis, in mm. */
  zone?: [number, number]
  /** Routing window; defaults to the terminals' bounds grown by `margin`. */
  region?: { minX: number; maxX: number; minY: number; maxY: number }
  margin?: number
  /** Via price in mm of detour for the tightest buses and for everything else. */
  criticalViaCost?: number
  viaCost?: number
  /** Routing orders tried per stage before its stuck nets are promoted. */
  attemptsPerStage?: number
  /** Router options of the n-th attempt at a stage, over `router` (e.g. more congestion pressure on a retry). */
  attemptRouter?: Record<string, unknown>[]
  /** Route states of an earlier solved run, by stage (`NegotiatedLaneSolver.states`): each stage's
   * first attempt starts from them. */
  warmStates?: (LaneRouteState | undefined)[]
  /** Routing order of the first attempt; later attempts take the next ones. */
  firstSeed?: number
  /** Times a stage may hand its stuck nets to the stage before it. */
  maxPromotions?: number
  /** a later-stage net walled in by an earlier stage first gets its ways out of the ball fields kept
   * (fixed copper for the earlier stages) before it joins an earlier stage; on by default */
  reserveEscapes?: boolean
  /** groups' territories from where each routes alone, divided per layer (else their terminals' hulls); on by default */
  territoryRoutes?: boolean
  /** earlier stages pay 1 per mm for crossing the later stages' lone routes; on by default */
  priceLaterLone?: boolean
  /** price per mm of an earlier stage's copper on a later net's lone path, and the fraction of it charged on the other layers */
  laterLoneCost?: number
  laterLoneCrossLayers?: number
  /** Passed to every stage of the router. */
  router?: Record<string, unknown>
  /** A stage whose buses fall into groups that never cross (their pad-to-pad lines) is split into one
   * stage per group, after one pass of the whole stage finds no net walled in; on by default. */
  splitGroups?: boolean
  /** With split groups, the later groups' paths alone are priced for the earlier ones; on by default. */
  splitWishes?: boolean
}

type Point = { x: number; y: number }

/** convex hull, counter-clockwise (monotone chain) */
const convexHull = (pts: Point[]): Point[] => {
  const P = [...pts].sort((a, b) => a.x - b.x || a.y - b.y)
  if (P.length < 3) return P
  const cr = (o: Point, a: Point, b: Point) => (a.x - o.x) * (b.y - o.y) - (a.y - o.y) * (b.x - o.x)
  const lo: Point[] = [],
    up: Point[] = []
  for (const p of P) {
    while (lo.length >= 2 && cr(lo[lo.length - 2], lo[lo.length - 1], p) <= 0) lo.pop()
    lo.push(p)
  }
  for (const p of [...P].reverse()) {
    while (up.length >= 2 && cr(up[up.length - 2], up[up.length - 1], p) <= 0) up.pop()
    up.push(p)
  }
  return [...lo.slice(0, -1), ...up.slice(0, -1)]
}

/** The layers the lanes may use: the allowed layers together with the layers the terminals are on
 * (a carrier restricted to inner layers still starts and ends on the pads' layer), in stack order. */
const signalLayers = (input: SimpleRouteJson): string[] | undefined => {
  if (!input.allowedLayers) return undefined
  const used = new Set([
    ...input.allowedLayers,
    ...input.connections.flatMap((c) => c.pointsToConnect.map((p) => p.layer)),
  ])
  const stack = [
    "top",
    ...Array.from({ length: Math.max(0, input.layerCount - 2) }, (_, k) => `inner${k + 1}`),
    "bottom",
  ]
  return stack.filter((layer) => used.has(layer))
}

/** The router geometry the input itself states: clearance, via size, via-in-pad, signal layers.
 * A pair is drawn at the router's own coupled gap, never closer than the stated one allows. */
const designRules = (input: SimpleRouteJson): Record<string, unknown> => {
  const stated: Record<string, unknown> = {
    gap: input.minTraceToPadEdgeClearance,
    viaD: input.minViaPadDiameter ?? (input as { minViaDiameter?: number }).minViaDiameter,
    viaHole: input.minViaHoleDiameter,
    allowViaInPad: input.allowViaInPad,
    layers: signalLayers(input),
  }
  return Object.fromEntries(Object.entries(stated).filter(([, rule]) => rule !== undefined))
}

/** Where the lanes of an input run: the frame they are routed in (lanes travel along x, so a
 * vertically stacked pair of packages is transposed) and the tuning zone between the two packages.
 * An input the lanes cannot take (a terminal off the top layer, a branching net, no clear band
 * between the packages) is answered with the reason instead. */
export const negotiatedLaneFrame = (
  input: SimpleRouteJson,
  options: NegotiatedLaneOptions = {},
):
  | { rejection: string }
  | {
      transposed: boolean
      working: SimpleRouteJson
      points: SimpleRouteJson["connections"][number]["pointsToConnect"]
      zone: [number, number]
    } => {
  if (
    input.connections.some(
      (c) =>
        c.pointsToConnect.length !== 2 ||
        c.pointsToConnect.some((p) => p.layer !== "top" && p.layer !== "bottom"),
    )
  )
    return {
      rejection:
        "Negotiated lanes require two outer-layer terminals per connection",
    }
  const ends = input.connections.map((c) => c.pointsToConnect)
  const spread = (axis: "x" | "y") =>
    Math.min(...ends.map(([a, b]) => Math.abs(a[axis] - b[axis])))
  // lanes run along x; a vertically stacked pair of packages is routed transposed
  const transposed = spread("y") > spread("x")
  const working = transposed ? transposeSrj(input) : input
  const points = working.connections.flatMap((c) => c.pointsToConnect)
  const first = working.connections.map((c) =>
    Math.min(...c.pointsToConnect.map((p) => p.x)),
  )
  const second = working.connections.map((c) =>
    Math.max(...c.pointsToConnect.map((p) => p.x)),
  )
  const gapStart = Math.max(...first)
  const gapEnd = Math.min(...second)
  if (gapEnd - gapStart < 3)
    return { rejection: "Negotiated lanes need a clear band between the packages" }
  const gap = gapEnd - gapStart
  // Each end of the tuning zone keeps room past the package's nearest ball for a pair to leave
  // the ball field and gather: the ball, its clearance, a pair width, the gather run and the lead
  // into the zone. A fixed share of the gap is less than that between small, close packages.
  const ro = (options.router ?? {}) as {
    w?: number
    pairGap?: number
    pairLead?: number
  }
  // package balls bound the zone; other fixed copper (reserved escape stubs, keep-outs) does not
  const pads = working.obstacles.filter(
    (o) => !(o as { isCopperPour?: boolean }).isCopperPour,
  )
  const owned = pads.filter((o) => (o as { componentId?: string }).componentId)
  // of the parts on the board, only the ones a routed connection ends on are the two packages:
  // a capacitor or resistor lying in the band is an obstacle, not a rim of it
  const packageIds = new Set(
    points.flatMap((point) =>
      owned
        .filter(
          (o) =>
            Math.abs(o.center.x - point.x) <= Math.abs(o.width) / 2 + 1e-6 &&
            Math.abs(o.center.y - point.y) <= Math.abs(o.height) / 2 + 1e-6,
        )
        .map((o) => (o as { componentId?: string }).componentId),
    ),
  )
  const packages = owned.filter((o) => packageIds.has((o as { componentId?: string }).componentId))
  const balls = packages.length ? packages : owned.length ? owned : pads
  const mid = (gapStart + gapEnd) / 2
  const rim = (o: (typeof balls)[number], side: 1 | -1) =>
    o.center.x + (side * Math.abs(o.width)) / 2
  const padStart = Math.max(
    gapStart,
    ...balls.filter((o) => o.center.x < mid).map((o) => rim(o, 1)),
  )
  const padEnd = Math.min(
    gapEnd,
    ...balls.filter((o) => o.center.x >= mid).map((o) => rim(o, -1)),
  )
  const escape =
    (input.minTraceToPadEdgeClearance ?? 0.12) +
    2 * (ro.w ?? input.minTraceWidth) +
    (ro.pairGap ?? 0.18) +
    0.7 +
    (ro.pairLead ?? 0.3)
  const zoneStart = Math.max(gapStart + 0.3 * gap, padStart + escape),
    zoneEnd = Math.min(gapEnd - 0.2 * gap, padEnd - escape)
  if (zoneEnd - zoneStart < 1.5)
    return { rejection: "Negotiated lanes need a clear band between the packages" }
  return { transposed, working, points, zone: [zoneStart, zoneEnd] }
}

/** Routes length-matched buses between two packages on the top and bottom layers.
 *
 * Unlike the single-carrier bus-lanes model, a matched signal may change layer
 * anywhere along its route. This is what a pinout needs whose ball order cannot
 * be untangled on two layers (most BGA processor to memory links on a four-layer
 * board). Routing is negotiated congestion on a fine grid; every net crosses a
 * tuning zone between the packages on a lane of its own whose neighbouring strip
 * holds its meander, a differential pair is one coupled centreline on one layer,
 * and the search never returns a path longer than its bus window.
 *
 * By default the pairs route first and freeze their copper, then every other
 * net is negotiated jointly; explicit stages can impose a finer priority order. Vias are priced per stage, so the timing
 * critical nets keep them to a minimum and the later stages absorb the rest. A
 * net that a stage cannot place is promoted into the previous stage.
 *
 * `solved` means complete connectivity, with the copper as drawn checked for clearance and
 * against every bus and pair length rule; a stage whose copper fails that check counts as a
 * failed attempt. One step is one negotiation pass.
 */
export class NegotiatedLaneSolver extends BaseSolver {
  readonly input: SimpleRouteJson
  readonly options: NegotiatedLaneOptions
  traces: Trace[] = []
  stages: NegotiatedLaneStage[]
  stageIndex = 0
  promotions = 0
  /** bus windows set from a later stage's need (see NegotiatedLaneResult.wantWindows) */
  windows: Record<string, [number, number]> = {}
  /** Paths that nets of a later stage want, in the working frame, priced for the stages before
   * `wishStage` (see _step); the price grows each round. */
  wishes: any[] = []
  /** stitching vias of solved stages, kept out of the later stages' fixed copper (see _step) */
  deferred: Record<number, any[]> = {}
  /** ways out tried per pair (by its first connection), when its balls wall in another stage's nets */
  pickByPair: Record<string, number> = {}
  /** pairs whose ways out were already tried for walled-in nets */
  pickTried = new Set<string>()
  /** escapes reserved for later-stage nets an earlier stage walled in: each net's lone route from its
   * ball to just outside the ball field, fixed copper for every stage that does not route that net */
  escapes = new Map<string, any[]>()
  escapeTried = new Set<string>()
  /** the longest pair route (as a share of the current one) a new way out of the balls may take */
  pickDetourMax = 1.25
  wishRound = 0
  wishStage = 0
  /** the wishes before the latest round, and the nets that round added */
  private prevWishes: any[] = []
  private lastWished: string[] = []
  private wishDone = false
  log: string[] = []
  /** Routing orders already tried for the current stage. */
  attempt = 0
  private readonly transposed: boolean
  private readonly working: SimpleRouteJson
  private done: Trace[][] = []
  private readonly routerOptions: Record<string, unknown>
  /** The negotiation of the current stage, advanced one pass per step. */
  private routing: ReturnType<typeof negotiatedLanePasses> | null = null
  /** The route state of each solved stage, for a later run to start from (`warmStates`). */
  states: (LaneRouteState | undefined)[] = []
  /** Nets the fixed copper walls in, once the solver has stopped for them. */
  unreachable: string[] = []
  private warmTried: boolean[] = []
  /** Reference vias placed ahead of the stages for nets that had no stitching site (see _step). */
  firstStitches: Trace[] = []
  /** how far the remedy has gone for a net: 1 beside the routed copper, 2 on the open board */
  private stitchedFirst = new Map<string, number>()
  private warmRun: LaneRouteState | null = null
  /** stages whose groups have been routed alone (see splitGroups), the groups still to route alone, and
   * the joined routes of those that solved, per stage */
  private splitDone: boolean[] = []
  private subQueue: string[][] = []
  private splitWarm: (LaneRouteState | undefined)[] = []
  private subRunning = false
  private probing = false
  /** Search nodes expanded so far: a deterministic measure of the work done. */
  work = 0
  private finishedWork = 0

  constructor(input: SimpleRouteJson, options: NegotiatedLaneOptions = {}) {
    super()
    this.input = structuredClone(input)
    this.options = structuredClone(options)
    // one step is one negotiation pass; stages, retries and promotions multiply them
    this.MAX_ITERATIONS = 1e6
    if (options.stages && !options.stages.length) throw Error("No stages")
    const frame = negotiatedLaneFrame(this.input, options)
    if ("rejection" in frame) throw Error(frame.rejection)
    this.transposed = frame.transposed
    this.working = frame.working
    const points = frame.points
    const [zoneStart, zoneEnd] = frame.zone
    const margin = options.margin ?? 9
    const pick = (o: unknown) =>
      this.transposed && o ? transposeBox(o as Box) : (o as Box | undefined)
    this.routerOptions = {
      region: pick(options.region) ?? {
        minX: Math.min(...points.map((p) => p.x)) - margin,
        maxX: Math.max(...points.map((p) => p.x)) + margin,
        minY: Math.min(...points.map((p) => p.y)) - margin,
        maxY: Math.max(...points.map((p) => p.y)) + margin,
      },
      zone: options.zone ?? [zoneStart, zoneEnd],
      w: Math.max(
        input.minTraceWidth,
        ...input.connections.map((c) => c.nominalTraceWidth ?? c.width ?? 0),
      ),
      ...designRules(input),
      ...(options.router ?? {}),
    }
    this.stages = options.stages ?? defaultStages(input)
    // the layer plan: crossing nets on different layers where the stack allows (see planLaneLayers)
    const layers = signalLayers(this.working)
    if (options.planLayers !== false && layers && layers.length > 1) {
      const all = this.stages.flatMap((st) => st.connectionNames)
      // groups of buses that never cross: where they share a corridor they are planned onto different layers
      const groupOf: Record<string, number> = {}
      this.crossingGroups(all).forEach((g, k) => {
        for (const n of g) groupOf[n] = k
      })
      const plan = planLaneLayers(this.working, all, layers, Object.keys(groupOf).length ? { groupOf } : undefined)
      // each group's territory: the hull of its terminals (in the working frame)
      const groupsAll = this.crossingGroups(all)
      if (groupsAll.length > 1)
        this.routerOptions.territories = groupsAll.map((g) => ({
          nets: g,
          hull: convexHull(
            this.working.connections
              .filter((c) => g.includes(c.name))
              .flatMap((c) => c.pointsToConnect.map((p) => ({ x: p.x, y: p.y }))),
          ),
        }))
      this.routerOptions.planLayerByNet = plan.layerByNet
      this.log.push(
        `layer plan: ${plan.crossings} crossings between direct lines, ${plan.sharedCrossings} left on a shared layer over ${layers.length} layers; ${plan.corridors} corridors shared between groups, ${plan.sharedCorridors} on one layer`,
      )
    }
  }

  override _step() {
    // the groups' territories, once: where each group routes alone (only the fixed copper in its way),
    // divided per layer between them (see the router's territories)
    const terr = (this.routerOptions as any).territories as { nets: string[]; routes?: any[] }[] | undefined
    if (terr?.length && this.options.territoryRoutes !== false && !terr.some((t) => t.routes)) {
      for (const t of terr) t.routes = this.routeAlone(t.nets, { maxIters: 4, territories: [] })
      this.log.push(`territories: each group's lone routes (${terr.map((t) => t.routes!.length).join(", ")}) divide the layers between them`)
      return
    }
    const stage = this.stages[this.stageIndex]
    if (!stage) {
      // the deferred stitching of the earlier stages, around all the copper now on the board
      const returnPath = this.routerOptions.returnPath as ReturnPathRules | undefined
      if (returnPath?.stitchingViaMm)
        for (const k of Object.keys(this.deferred).map(Number)) {
          const others = this.done.flatMap((d, j) => (j === k ? [] : d))
          this.done[k] = [
            ...this.done[k],
            ...stitchReturnPaths(
              { ...this.input, traces: [...(this.input.traces ?? []), ...this.firstStitches, ...others] },
              this.done[k],
              returnPath,
            ),
          ]
        }
      this.deferred = {}
      this.splitDone = []
      this.splitWarm = []
      this.traces = [...this.firstStitches, ...this.done.flat()]
      this.solved = true
      return
    }
    if (!stage.connectionNames.length) {
      this.done[this.stageIndex++] = []
      return
    }
    // supplied copper is already in the working frame; finished stages are kept in the input frame
    const earlier = [
      ...this.firstStitches,
      ...this.done.slice(0, this.stageIndex).flat(),
    ]
    const frozen = [
      ...(this.working.traces ?? []),
      ...(this.transposed ? earlier.map(transposeTrace) : earlier),
      ...[...this.escapes].filter(([n]) => !stage.connectionNames.includes(n)).flatMap(([, t]) => t),
    ]
    // one negotiation pass per step; a stalled negotiation is retried in the next (deterministic) order
    const attempts = this.options.attemptsPerStage ?? 3
    // a stage first starts from its earlier solved routes, when it has them, under the settings of the
    // attempt that found them; if that does not hold, the usual attempts follow from the start
    if (!this.routing && this.options.splitGroups !== false && !this.splitDone[this.stageIndex]) {
      this.splitDone[this.stageIndex] = true
      const groups = this.crossingGroups(stage.connectionNames)
      if (groups.length > 1) {
        // first one pass of the whole stage: nets walled in show at once, before the groups' long runs
        this.subQueue = [stage.connectionNames, ...groups]
        this.probing = true
        this.log.push(`stage ${this.stageIndex}: ${groups.length} groups of buses that never cross (${groups.map((g) => g.length).join(", ")} nets); one pass of the whole stage first`)
      }
    }
    const sub = !this.routing || this.subRunning ? this.subQueue[0] : undefined
    const warmState = sub
      ? undefined
      : this.warmTried[this.stageIndex]
        ? undefined
        : (this.splitWarm[this.stageIndex] ?? this.options.warmStates?.[this.stageIndex])
    if (!this.routing) {
      this.warmRun = warmState ?? null
      this.subRunning = !!sub
    }
    const attempt = this.subRunning
      ? 0
      : this.warmRun
        ? (this.warmRun.attempt ?? 0)
        : this.attempt
    const seed = (this.options.firstSeed ?? 0) + attempt
    this.routing ??= negotiatedLanePasses(this.working, {
      viaCost: this.options.viaCost ?? 1.2,
      viaCostByBus: this.viaCostByBus(),
      ...this.routerOptions,
      ...(stage.options ?? {}),
      ...(this.options.attemptRouter?.[attempt] ?? {}),
      ...(this.subRunning && this.probing ? { maxIters: 1 } : {}),
      ...(Object.keys(this.windows).length
        ? { busWindow: { ...((this.routerOptions as any).busWindow ?? {}), ...this.windows } }
        : {}),
      ...(Object.keys(this.pickByPair).length ? { pickByPair: this.pickByPair } : {}),
      ...(this.noPinnedExit.length ? { noPinnedExit: this.noPinnedExit } : {}),
      ...(() => {
        // priced, not blocked: wanted paths of a later stage, and the earlier stages' deferred stitching
        const wish = this.wishes.length && this.stageIndex < this.wishStage ? this.wishes : []
        const stitches = Object.entries(this.deferred)
          .filter(([k]) => Number(k) < this.stageIndex)
          .flatMap(([, v]) => (this.transposed ? v.map(transposeTrace) : v))
        // the later stages' nets where they would route alone (the territories' lone routes): an earlier
        // stage pays for laying its copper across them, so a pair routed first does not fence off the
        // corridor its own byte's data need
        const now = new Set(this.stages.slice(0, this.stageIndex + 1).flatMap((st) => st.connectionNames))
        const wished = new Set(wish.map((t: any) => t.connection_name))
        const later = this.options.priceLaterLone === false ? [] : ((this.routerOptions as any).territories ?? [])
          .flatMap((t: any) => t.routes ?? [])
          .filter((t: any) => !now.has(t.connection_name) && !wished.has(t.connection_name))
        if (!wish.length && !stitches.length && !later.length) return {}
        return {
          avoidTraces: [...wish, ...later, ...stitches],
          avoidCost: Math.max(wish.length ? 4 ** (this.wishRound - 1) : 0, stitches.length ? 2 : 0, later.length ? (this.options.laterLoneCost ?? 1) : 0),
          ...(later.length ? { avoidCrossLayers: this.options.laterLoneCrossLayers ?? 1 } : {}),
        }
      })(),
      warm: this.warmRun,
      seed,
      preloadedTraces: frozen,
      onlyNets: this.subRunning ? this.subQueue[0] : stage.connectionNames,
    })
    const pass = this.routing.next()
    if (!pass.done) {
      this.work = this.finishedWork + pass.value
      return
    }
    this.routing = null
    this.finishedWork = this.work
    const result = pass.value
    // a group alone that finds nets walled in (or without a stitching site) ends the split: the stage's
    // usual remedies for them (pairs leaving their balls another way, wanted paths) come first
    if (this.subRunning && !result.solved && (result.unreachable?.length || result.unstitched?.length)) {
      this.log.push(`stage ${this.stageIndex} group alone: ${[...(result.unreachable ?? []), ...(result.unstitched ?? [])].join(", ")} walled in; the split ends`)
      this.subQueue = []
      this.subRunning = false
    } else if (this.subRunning && this.probing) {
      this.subQueue.shift()
      this.subRunning = false
      this.probing = false
      const groups = this.subQueue
      this.subQueue = []
      if (result.solved) {
        // the whole stage at once in one pass: nothing to split
        this.splitWarm[this.stageIndex] = result.state && { ...result.state, attempt: 0 }
        return
      }
      // The groups become stages of their own, one after the other: each routes with the copper of the
      // ones before it fixed, and a net a later group finds walled in has its path priced into the earlier
      // ones (wanted paths), as between any two stages. Nets of the stage in no group join the last.
      const stage = this.stages[this.stageIndex]
      const grouped = new Set(groups.flat())
      const rest = stage.connectionNames.filter((n) => !grouped.has(n))
      const parts = groups.map((g, k) => ({
        ...stage,
        connectionNames: k === groups.length - 1 ? [...g, ...rest] : [...g],
      }))
      this.stages.splice(this.stageIndex, 1, ...parts)
      this.log.push(`stage ${this.stageIndex}: split into ${parts.length} stages of ${parts.map((p) => p.connectionNames.length).join(", ")} nets`)
      // A group routed first must leave the later groups their room: they never cross it, but they can
      // still be crowded out of the corridors they need. The later groups' routes alone are priced
      // for the groups before them (wanted paths, at the first round's price).
      // (wanted paths of walled-in nets come first; those of an earlier split end with its stages)
      if (
        this.options.splitWishes !== false &&
        parts.length > 1 &&
        this.wishRound <= 1 &&
        (!this.wishes.length || this.stageIndex >= this.wishStage)
      ) {
        const later = parts.slice(1).flatMap((p) => p.connectionNames)
        // a few passes: each net's own way, not yet negotiated against the others
        const wanted = this.routeAlone(later, { maxIters: 4 })
        if (wanted.length) {
          this.wishes = wanted
          this.wishRound = 1
          this.wishStage = this.stageIndex + parts.length - 1
          this.log.push(`stage ${this.stageIndex}: the later groups' paths alone (${later.length} nets) priced 1 per mm for the groups before them`)
        }
      }
      return
    }
    const drawn = this.transposed
      ? result.traces.map(transposeTrace)
      : result.traces
    // routed is not yet solved: the copper as drawn has to clear everything and meet its length rules
    const defects = result.solved ? this.defects([...earlier, ...drawn]) : []
    if (!result.solved && process.env.PARTIAL_DUMP)
      require("node:fs").writeFileSync(
        `${process.env.PARTIAL_DUMP}.${this.stageIndex}.${attempt}.json`,
        JSON.stringify({ partial: result.partial ?? [], earlier, fixed: this.working.traces ?? [], transposed: this.transposed, stuck: result.stuck }),
      )
    if (defects.length && process.env.DEFECT_DUMP)
      require("node:fs").writeFileSync(
        `${process.env.DEFECT_DUMP}.${this.stageIndex}.${attempt}.json`,
        JSON.stringify({ defects, drawn, earlier, fixed: this.working.traces ?? [], transposed: this.transposed }),
      )
    if (defects.length && process.env.LANE_DEBUG)
      for (const message of [...new Set(defects.map((d) => `${d.connection}: ${d.message}`))].slice(0, 16))
        this.log.push(`stage-detail defect ${message}`)
    // layer changes the negotiation left without a stitching via (those of the pairs) get one from the
    // finished copper, before a later stage takes the room
    const returnPath = this.routerOptions.returnPath as
      | ReturnPathRules
      | undefined
    if (result.solved && !defects.length && returnPath?.stitchingViaMm) {
      const stitches = stitchReturnPaths(
        { ...this.input, traces: [...(this.input.traces ?? []), ...earlier] },
        drawn,
        returnPath,
      )
      // An earlier stage's stitching vias are not frozen for the stages after it: those see them priced,
      // and once every stage is routed the stage is stitched again around all the copper (_step).
      if (this.options.deferStitching !== false && this.stageIndex < this.stages.length - 1)
        this.deferred[this.stageIndex] = stitches
      else drawn.push(...stitches)
    }
    if (defects.length) {
      result.solved = false
      result.stuck = [...new Set(defects.map((defect) => defect.connection))]
    }
    this.log.push(
      `stage ${this.stageIndex} (${stage.connectionNames.length} nets, order ${seed}, ${result.iterations} passes): ${
        defects.length
          ? `REJECTED, ${defects.length} defects in the drawn copper: ${defects[0].message}`
          : result.log.at(-1)
      }`,
    )
    if (process.env.LANE_DEBUG === '2') for (const line of result.log) this.log.push(`stage-detail ${line}`)
    else if (process.env.LANE_DEBUG) for (const line of [...result.log.slice(0, 14), ...result.log.filter((l: string) => /no path|moves off|NOPATH/.test(l)).slice(0, 6), ...result.log.filter((l: string) => /^window/.test(l)).slice(-8), ...result.log.slice(-3)]) this.log.push(`stage-detail ${line}`)
    // Nets the fixed copper walls in cannot be placed by another order, a promotion or a restart: the
    // solver stops and names them, for whoever supplied that copper to make room (`unreachable`).
    // A net of a later stage walled in by the copper of the earlier stages (or left without a stitching
    // site by it): its path on the board without that copper is routed alone, and the earlier stages run
    // again with that path priced, more each round, so their nets make room. Joining an earlier stage
    // is the last resort (below).
    const walled = [...new Set([...(result.unreachable ?? []), ...(result.unstitched ?? [])])].filter(
      (n) => stage.connectionNames.includes(n),
    )
    // First each walled-in net keeps its way out of the ball fields: its lone route, cut where it leaves
    // the field, becomes fixed copper for the stages before its own. The rest of the net still routes
    // with its own stage, so nothing of it is laid across the room the stage's other nets need.
    if (!result.solved && walled.length && this.stageIndex > 0 && this.options.reserveEscapes !== false) {
      // the stage's other nets too: one whose way out the earlier copper already blocks would be walled in
      // by the next run of the earlier stages; all of them are kept now, not one per run
      const fresh = walled.filter((n) => !this.escapeTried.has(n))
      const others = fresh.length ? stage.connectionNames.filter((n) => !this.escapeTried.has(n) && !fresh.includes(n)) : []
      const lone = fresh.length ? this.routeAlone([...fresh, ...others], others.length ? { maxIters: 4 } : {}) : []
      const all = lone.flatMap((t: any) => this.escapeStubs(t))
      const blocked = new Set<string>(fresh)
      if (others.length) {
        const toInput = (t: any) => (this.transposed ? transposeTrace(t) : t)
        const otherStubs = all.filter((t: any) => !fresh.includes(t.connection_name))
        const ids = new Map(otherStubs.map((t: any) => [t.pcb_trace_id, t.connection_name]))
        for (const issue of drawnCopperIssues(this.input, [...earlier, ...otherStubs.map(toInput)]) as any[]) {
          const text = `${issue.message ?? ""} ${issue.connectionName ?? ""}`
          for (const [id, n] of ids) if (text.includes(id)) blocked.add(n as string)
        }
      }
      const stubs = all.filter((t: any) => blocked.has(t.connection_name))
      for (const n of blocked) this.escapeTried.add(n)
      if (stubs.length) {
        for (const t of stubs) this.escapes.set(t.connection_name, [...(this.escapes.get(t.connection_name) ?? []).filter((u: any) => u.pcb_trace_id !== t.pcb_trace_id), t])
        const atRisk = [...blocked].filter((n) => !fresh.includes(n))
        this.log.push(`stage ${this.stageIndex}: ${fresh.join(", ")} walled in${atRisk.length ? ` (and ${atRisk.join(", ")} with their ways out blocked)` : ""}; their ways out of the ball fields are kept for them (${stubs.length} escapes)`)
        const warm: (LaneRouteState | undefined)[] = []
        for (let i = 0; i < this.stageIndex; i++) {
          warm[i] = this.states[i]
          this.warmTried[i] = false
        }
        this.stageIndex = 0
        this.done = []
        this.states = []
        this.deferred = {}
        this.splitDone = []
        this.splitWarm = warm
        this.attempt = 0
        this.routing = null
        return
      }
    }
    // Then the pairs whose balls stand next to a walled-in net's terminal leave their balls another way:
    // a net enclosed between a pair's members is freed by the pair arriving from another side.
    if (!result.solved && walled.length && this.stageIndex > 0) {
      const near = this.pairsNear(walled).filter((k) => !this.pickTried.has(k))
      // each pair's ways out are tried alone: the one that frees the walled-in nets with the shortest
      // pair is kept (the exits' own ranking only looks at their directions, not at the route they lead to)
      const chosen = near.length ? this.pickExits(near, walled) : null
      if (chosen) {
        for (const k of near) this.pickTried.add(k)
        Object.assign(this.pickByPair, chosen.picks)
        this.log.push(
          `stage ${this.stageIndex}: ${walled.join(", ")} walled in beside ${near.join(", ")}; those pairs leave their balls another way (${near.map((k) => this.pickByPair[k]).join(", ")}; ${chosen.note})`,
        )
        this.stageIndex = 0
        this.done = []
        this.deferred = {}
        this.splitDone = []
        this.splitWarm = []
        this.attempt = 0
        this.routing = null
        return
      }
    }
    // Failing that, nets walled in beside a pair's balls join the stage that routes that pair: there the
    // pair's copper is negotiable and the two share the room by their balls, instead of every earlier
    // stage running again with their paths priced.
    if (!result.solved && walled.length && this.stageIndex > 0 && this.promotions < (this.options.maxPromotions ?? 6)) {
      const byStage = new Map<number, string[]>()
      for (const w of walled) {
        const pairs = this.pairsNear([w]).flatMap(
          (k) => (this.input.differentialPairs ?? []).find((p) => p.connectionNames[0] === k)?.connectionNames ?? [],
        )
        const at = this.stages.findIndex((st, i) => i < this.stageIndex && st.connectionNames.some((n) => pairs.includes(n)))
        if (at >= 0) byStage.set(at, [...(byStage.get(at) ?? []), w])
      }
      if (byStage.size) {
        const first = Math.min(...byStage.keys())
        const stage = this.stages[this.stageIndex]
        for (const [at, move] of byStage) {
          stage.connectionNames = stage.connectionNames.filter((n) => !move.includes(n))
          this.stages[at].connectionNames.push(...move)
          this.log.push(`stage ${this.stageIndex}: ${move.join(", ")} walled in beside a pair; joins its stage ${at}`)
        }
        this.promotions++
        // the stages solved since start again from their routes (a warm start keeps what still holds
        // beside the moved nets and routes the rest), instead of from nothing
        const warm: (LaneRouteState | undefined)[] = []
        for (let i = first; i < this.stageIndex; i++) {
          warm[i] = this.states[i]
          this.warmTried[i] = false
        }
        this.stageIndex = first
        this.done = this.done.slice(0, first)
        this.states = this.states.slice(0, first)
        this.deferred = {}
        this.splitDone = []
        this.splitWarm = warm
        this.attempt = 0
        this.routing = null
        return
      }
    }
    if (!result.solved && walled.length && this.stageIndex > 0 && this.wishRound < 3 && !this.wishDone) {
      const wanted = this.routeAlone(walled)
      if (wanted.length) {
        this.wishRound++
        this.wishStage = this.stageIndex
        const names = new Set(this.wishes.map((t: any) => t.connection_name))
        this.prevWishes = this.wishes
        this.lastWished = walled
        this.wishes = [...this.wishes.filter((t: any) => !walled.includes(t.connection_name)), ...wanted]
        this.log.push(
          `stage ${this.stageIndex}: ${walled.join(", ")} walled in by earlier stages' copper; their paths priced ${4 ** (this.wishRound - 1)} per mm for the earlier stages (round ${this.wishRound})${names.size ? ` with ${names.size} earlier` : ""}`,
        )
        this.stageIndex = 0
        this.done = []
        this.deferred = {}
        this.splitDone = []
        this.splitWarm = []
        this.attempt = 0
        this.routing = null
        return
      }
    }
    // In a later stage the copper of the earlier stages is fixed too: a net it walls in joins the earlier
    // stage, where that copper is negotiable (as a stuck net is promoted), before the solver gives up.
    if (
      !result.solved &&
      result.unreachable?.length &&
      this.stageIndex > 0 &&
      this.promotions < (this.options.maxPromotions ?? 6)
    ) {
      const stage = this.stages[this.stageIndex]
      const move = stage.connectionNames.filter((n) => result.unreachable!.includes(n))
      if (move.length) {
        this.log.push(
          `stage ${this.stageIndex}: ${move.join(", ")} walled in by earlier stages' copper; joins stage ${this.stageIndex - 1}`,
        )
        stage.connectionNames = stage.connectionNames.filter((n) => !move.includes(n))
        this.stages[this.stageIndex - 1].connectionNames.push(...move)
        this.promotions++
        this.stageIndex--
        this.attempt = 0
        this.routing = null
        return
      }
    }
    if (!result.solved && result.unreachable?.length) {
      this.unreachable = result.unreachable
      this.error = `Negotiated lanes: ${result.unreachable.join(", ")} walled in by the fixed copper in stage ${this.stageIndex}`
      this.failed = true
      return
    }
    if (this.warmRun && !result.solved) {
      this.warmTried[this.stageIndex] = true
      return
    }
    // A bus whose window members of an earlier stage pinned (a strobe routed with the pairs) where this
    // stage's members cannot reach it: the stages run again from the first with the window these members
    // need, so the earlier members are tuned to it. A bus asks again only for a wider window.
    // a bus asks again only for more room than it was given (windows only grow, up to the physical limit)
    const wanted = Object.entries(result.wantWindows ?? {}).filter(
      ([bus, w]) => !(bus in this.windows) || w[1] > this.windows[bus][1] + 0.5,
    )
    if (!result.solved && this.stageIndex > 0 && wanted.length) {
      this.windowAsked = { stage: this.stageIndex, prev: Object.fromEntries(wanted.map(([b]) => [b, this.windows[b]])) }
      for (const [bus, w] of wanted) this.windows[bus] = w
      this.log.push(
        `stage ${this.stageIndex}: ${wanted.map(([b, w]) => `${b} window ${w[0].toFixed(2)}-${w[1].toFixed(2)}`).join(", ")} wanted; earlier stages again`,
      )
      this.restartWarm()
      return
    }
    this.attempt++
    if (!result.solved && this.attempt < attempts) return
    this.attempt = 0
    if (result.solved) {
      this.states[this.stageIndex] = result.state && { ...result.state, attempt }
      this.done[this.stageIndex++] = drawn
      // the stages before the one that asked for a window have met it
      if (this.windowAsked && this.stageIndex >= this.windowAsked.stage) this.windowAsked = null
      return
    }
    // An earlier stage that cannot hold the latest round of wanted paths: that round is undone (the paths
    // and the price go back) and its nets join the stage before theirs instead, as walled-in nets do.
    if (this.stageIndex < this.wishStage && this.lastWished.length) {
      const late = this.stages[this.wishStage]
      const move = late.connectionNames.filter((n) => this.lastWished.includes(n))
      this.wishes = this.prevWishes
      this.wishRound = Math.max(0, this.wishRound - 1)
      if (move.length) {
        late.connectionNames = late.connectionNames.filter((n) => !move.includes(n))
        this.stages[this.wishStage - 1].connectionNames.push(...move)
        this.promotions++
      }
      this.log.push(
        `stage ${this.stageIndex}: cannot hold the wanted paths of ${this.lastWished.join(", ")}; they join stage ${this.wishStage - 1} instead`,
      )
      this.lastWished = []
      this.wishDone = true // no further rounds: the remaining conflicts are settled by promotion
      this.stageIndex = 0
      this.done = []
      this.deferred = {}
      this.splitDone = []
      this.splitWarm = []
      this.attempt = 0
      this.routing = null
      return
    }
    // A net with no path for want of a stitching site joins an earlier stage (below), where it negotiates
    // its reference vias with the copper that took them, instead of having a via fixed for it beforehand.
    const move = stage.connectionNames.filter((n) => result.stuck.includes(n))
    // An earlier stage that cannot meet the window a later stage asked for, even with its stuck nets moved
    // to the stage before (nothing else is left): the request is withdrawn (the
    // windows go back) and that stage no longer ends early for those buses; it negotiates within them.
    if (this.windowAsked && this.stageIndex < this.windowAsked.stage && (this.stageIndex === 0 || !move.length || this.promotions >= (this.options.maxPromotions ?? 6))) {
      const prev = this.windowAsked.prev
      for (const [b, w] of Object.entries(prev)) {
        if (w) this.windows[b] = w
        else delete this.windows[b]
        if (!this.noPinnedExit.includes(b)) this.noPinnedExit.push(b)
      }
      this.log.push(`stage ${this.stageIndex}: cannot meet the window${Object.keys(prev).length > 1 ? "s" : ""} of ${Object.keys(prev).join(", ")}; withdrawn, the later stage works within the old one`)
      this.windowAsked = null
      this.restartWarm()
      return
    }
    if (
      this.stageIndex === 0 ||
      !move.length ||
      this.promotions >= (this.options.maxPromotions ?? 6)
    ) {
      this.error = `Negotiated lanes could not place ${result.stuck.join(", ")} in stage ${this.stageIndex}` + this.blockerText(result)
      this.failed = true
      return
    }
    // a net walled in by more important copper negotiates with it instead
    stage.connectionNames = stage.connectionNames.filter(
      (n) => !move.includes(n),
    )
    this.stages[this.stageIndex - 1].connectionNames.push(...move)
    this.promotions++
    this.stageIndex--
  }

  /** The parts and fixed vias in the way (NegotiatedLaneResult.blockers), in the input's frame. */
  blockers: { what: string; at: { x: number; y: number }; move: { x: number; y: number } }[] = []
  private blockerText(result: any): string {
    const list = (result.blockers ?? []) as { what: string; at: any; move: any }[]
    this.blockers = list.map((b) => ({
      what: b.what,
      at: this.transposed ? { x: b.at.y, y: b.at.x } : b.at,
      move: this.transposed ? { x: b.move.y, y: b.move.x } : b.move,
    }))
    if (!this.blockers.length) return ""
    return (
      "; in the way: " +
      this.blockers
        .map((b) => `${b.what} at (${b.at.x.toFixed(2)}, ${b.at.y.toFixed(2)}): move about (${b.move.x.toFixed(2)}, ${b.move.y.toFixed(2)}) mm`)
        .join("; ")
    )
  }

  /** Pairs (by their first connection) with a terminal within 1.5 mm of a terminal of `names`. */
  /** The buses among `names` in groups whose members' pad-to-pad lines never cross another group's
   * (connected parts of the crossing graph); nets in no bus join the joint stage only. */
  private crossingGroups(names: string[]): string[][] {
    const busOf = new Map<string, string>()
    for (const b of this.input.buses ?? []) for (const n of b.connectionNames) busOf.set(n, b.busId)
    const segs = new Map<string, [Point, Point]>()
    for (const c of this.input.connections)
      if (names.includes(c.name) && busOf.has(c.name) && c.pointsToConnect.length >= 2)
        segs.set(c.name, [c.pointsToConnect[0], c.pointsToConnect[1]])
    const buses = [...new Set([...segs.keys()].map((n) => busOf.get(n)!))]
    if (buses.length < 2) return []
    const parent = new Map(buses.map((b) => [b, b]))
    const find = (b: string): string => (parent.get(b) === b ? b : find(parent.get(b)!))
    const o = (p: Point, q: Point, r: Point) => (q.x - p.x) * (r.y - p.y) - (q.y - p.y) * (r.x - p.x)
    const list = [...segs.entries()]
    for (let i = 0; i < list.length; i++)
      for (let j = i + 1; j < list.length; j++) {
        const [na, [a, b]] = list[i],
          [nb, [c, d]] = list[j]
        const ba = find(busOf.get(na)!),
          bb = find(busOf.get(nb)!)
        if (ba === bb) continue
        if (o(a, b, c) * o(a, b, d) < 0 && o(c, d, a) * o(c, d, b) < 0) parent.set(ba, bb)
      }
    const groups = new Map<string, string[]>()
    for (const n of segs.keys()) {
      const g = find(busOf.get(n)!)
      groups.set(g, [...(groups.get(g) ?? []), n])
    }
    const out = [...groups.values()].filter((g) => g.length >= 2)
    return out.length > 1 ? out : []
  }

  /** For the pairs `keys` beside the walled-in nets `walled`, each pair's ways out of its balls are
   * tried in turn with the pair routed alone: a way out is kept when the walled-in nets can then reach
   * their targets, and among those the one with the shortest pair. Returns the chosen pick per pair, or
   * null when no way out of any pair frees them. */
  private pickExits(keys: string[], walled: string[]): { picks: Record<string, number>; note: string } | null {
    const pairOf = (k: string) => (this.input.differentialPairs ?? []).find((p) => p.connectionNames[0] === k)!
    const lenOf = (ts: any[]) => {
      let L = 0
      for (const t of ts) {
        const r = t.route ?? []
        for (let i = 1; i < r.length; i++)
          if (r[i].route_type === "wire" && r[i - 1].route_type === "wire" && r[i].layer === r[i - 1].layer)
            L += Math.hypot(r[i].x - r[i - 1].x, r[i].y - r[i - 1].y)
      }
      return L
    }
    const all = keys.flatMap((k) => pairOf(k).connectionNames)
    // the copper of the earlier stages as it stands (input frame -> working frame), but these pairs'
    const earlier = (() => {
      const ts = this.done.slice(0, this.stageIndex).flat().filter((t: any) => !all.includes(t.connection_name))
      return this.transposed ? ts.map(transposeTrace) : ts
    })()
    // how many ways out each pair has: a pick past the last is ignored by the router (pick 0 again)
    const counts = keys.map((k) => {
      const names = pairOf(k).connectionNames
      const sigOf = (at: number) => {
        const res = this.probe(names, { pickByPair: { ...this.pickByPair, [k]: at }, maxIters: 1 })
        const ts = (res.solved ? res.traces : res.partial ?? []).filter((t: any) => names.includes(t.connection_name))
        return JSON.stringify(ts.map((t: any) => (t.route ?? []).slice(0, 3).map((p: any) => [p.x, p.y])))
      }
      const s0 = sigOf(0)
      let n = 1
      while (n < 6 && sigOf(n) !== s0) n++
      return n
    })
    // every combination of the pairs' ways out (at most 27), routed together on the earlier copper
    const combos: number[][] = [[]]
    for (const n of counts) {
      const next: number[][] = []
      for (const c of combos) for (let at = 0; at < n; at++) next.push([...c, at])
      combos.splice(0, combos.length, ...next)
    }
    combos.sort((x, y) => x.reduce((s, v) => s + v, 0) - y.reduce((s, v) => s + v, 0))
    const tried: { combo: number[]; len: number; frees: boolean }[] = []
    for (const combo of combos.slice(0, 12)) {
      const pk = { ...this.pickByPair }
      keys.forEach((k, i) => (pk[k] = combo[i]))
      const res = this.probe(all, { pickByPair: pk, maxIters: 12 }, earlier)
      const ts = (res.solved ? res.traces : res.partial ?? []).filter((t: any) => all.includes(t.connection_name))
      if (ts.length < all.length) continue
      const w = this.probe(walled, { maxIters: 1 }, [...earlier, ...ts])
      tried.push({ combo, len: lenOf(ts) / 2, frees: !(w.unreachable ?? []).length && !(w.unstitched ?? []).length })
    }
    const note = `tried ${tried.map((t) => `[${t.combo.join(",")}] ${t.len.toFixed(1)}mm${t.frees ? "" : "x"}`).join(" ")}`
    // a way out that frees them only by a long detour is not taken: the detour runs through other
    // nets' room, and the walled-in nets' other remedies (priced paths, joining the earlier stage) cost less
    const base = tried.find((t) => keys.every((k, i) => t.combo[i] === (this.pickByPair[k] ?? 0)))?.len
    const ok = tried
      .filter((t) => t.frees && (base === undefined || t.len <= base * this.pickDetourMax))
      .sort((a, b) => a.len - b.len)
    if (!ok.length) {
      this.log.push(`stage ${this.stageIndex}: no way out of ${keys.join(", ")} frees ${walled.join(", ")} within ${this.pickDetourMax}x their length (${note})`)
      return null
    }
    const picks: Record<string, number> = {}
    keys.forEach((k, i) => (picks[k] = ok[0].combo[i]))
    return { picks, note }
  }

  /** `names` routed with only the supplied copper (and `extra` traces, working frame) and router
   * options `over`. */
  private probe(names: string[], over: Record<string, any>, extra: any[] = []): any {
    const gen = negotiatedLanePasses(this.working, {
      viaCost: this.options.viaCost ?? 1.2,
      viaCostByBus: this.viaCostByBus(),
      ...this.routerOptions,
      seed: 0,
      ...over,
      preloadedTraces: [
        ...(this.working.traces ?? []),
        ...(this.transposed ? this.firstStitches.map(transposeTrace) : this.firstStitches),
        ...extra,
      ],
      onlyNets: names,
    })
    let r = gen.next()
    while (!r.done) r = gen.next()
    return r.value
  }

  private pairsNear(names: string[]): string[] {
    const pts = this.input.connections
      .filter((c) => names.includes(c.name))
      .flatMap((c) => c.pointsToConnect)
    const out: string[] = []
    for (const p of this.input.differentialPairs ?? []) {
      const own = this.input.connections
        .filter((c) => p.connectionNames.includes(c.name))
        .flatMap((c) => c.pointsToConnect)
      if (own.some((a) => pts.some((b) => (a.layer ?? "top") === (b.layer ?? "top") && Math.hypot(a.x - b.x, a.y - b.y) < 1.5)))
        out.push(p.connectionNames[0])
    }
    return out
  }

  /** The paths `names` take on the board with only the supplied copper (no earlier stage), in the
   * working frame. */
  /** the latest window request (see wantWindows): the stage that asked and the windows it replaced */
  windowAsked: { stage: number; prev: Record<string, [number, number] | undefined> } | null = null
  /** buses whose window request an earlier stage could not meet */
  noPinnedExit: string[] = []
  /** run the stages again from the first, each starting from its solved routes where they still hold */
  private restartWarm() {
    const warm: (LaneRouteState | undefined)[] = []
    for (let i = 0; i < this.stageIndex; i++) {
      warm[i] = this.states[i]
      this.warmTried[i] = false
    }
    this.stageIndex = 0
    this.done = []
    this.states = []
    this.deferred = {}
    this.splitDone = []
    this.splitWarm = warm
    this.attempt = 0
    this.routing = null
  }

  /** A route's ends inside a ball field (of a package of 16 or more pads, grown by `margin`): from each
   * terminal to the first point outside the field, as separate traces (working frame). */
  private escapeStubs(t: any, margin = 0.4): any[] {
    if (!this.fieldBoxes) {
      const by = new Map<string, any[]>()
      for (const o of this.working.obstacles as any[])
        if (o.componentId) by.set(o.componentId, [...(by.get(o.componentId) ?? []), o])
      this.fieldBoxes = [...by.values()]
        .filter((pads) => pads.length >= 16)
        .map((pads) => [
          Math.min(...pads.map((o) => o.center.x - Math.abs(o.width) / 2)),
          Math.max(...pads.map((o) => o.center.x + Math.abs(o.width) / 2)),
          Math.min(...pads.map((o) => o.center.y - Math.abs(o.height) / 2)),
          Math.max(...pads.map((o) => o.center.y + Math.abs(o.height) / 2)),
        ])
    }
    const inField = (p: any) =>
      this.fieldBoxes!.some(([x0, x1, y0, y1]) => p.x > x0 - margin && p.x < x1 + margin && p.y > y0 - margin && p.y < y1 + margin)
    const r: any[] = t.route ?? []
    const cut = (pts: any[]) => {
      let k = 0
      while (k < pts.length && (pts[k].route_type !== "wire" || inField(pts[k]))) k++
      return k < pts.length && k > 0 ? pts.slice(0, k + 1) : []
    }
    const head = cut(r),
      tail = cut([...r].reverse())
    if (head.length >= r.length) return [] // never leaves a field
    return [head, tail]
      .filter((pts) => pts.length > 1)
      .map((route, k) => ({ ...t, pcb_trace_id: `${t.pcb_trace_id ?? t.connection_name}_escape${k}`, route }))
  }
  fieldBoxes: number[][] | null = null

  private routeAlone(names: string[], extra: Record<string, unknown> = {}): any[] {
    const gen = negotiatedLanePasses(this.working, {
      viaCost: this.options.viaCost ?? 1.2,
      viaCostByBus: this.viaCostByBus(),
      ...this.routerOptions,
      seed: 0,
      preloadedTraces: [
        ...(this.working.traces ?? []),
        ...(this.transposed ? this.firstStitches.map(transposeTrace) : this.firstStitches),
      ],
      onlyNets: names,
      ...extra,
    })
    let r = gen.next()
    while (!r.done) r = gen.next()
    const res: any = r.value
    const got = (res.solved ? res.traces : res.partial ?? []).filter((t: any) => names.includes(t.connection_name))
    return got
  }

  /** What is wrong with the lanes drawn so far, in the input's own frame: clearance violations, and
   * every bus or pair whose members are all drawn and that misses its length rule. */
  private defects(drawn: Trace[]): { connection: string; message: string }[] {
    const lengths = lengthRuleReports(
      this.input,
      drawn,
      this.routerOptions as Stackup,
    )
    const members = new Map<string, string[]>([
      ...(this.input.buses ?? []).map(
        (bus) => [bus.busId, bus.connectionNames] as [string, string[]],
      ),
      ...(this.input.differentialPairs ?? []).map(
        (pair) =>
          [pair.connectionNames.join("+"), pair.connectionNames] as [
            string,
            string[],
          ],
      ),
    ])
    return [
      ...drawnCopperIssues(this.input, drawn).map((issue) => ({
        connection: issue.connectionName ?? "",
        message: issue.message ?? issue.code ?? "clearance",
      })),
      ...[...lengths.buses, ...lengths.pairs]
        .filter((rule) => !rule.ok)
        .flatMap((rule) =>
          (members.get(rule.name) ?? []).map((connection) => ({
            connection,
            message: `${rule.name} is ${rule.skewMm.toFixed(3)} mm apart${rule.extremes ? ` (${rule.extremes})` : ""}`,
          })),
        ),
    ]
  }

  private viaCostByBus() {
    const buses = this.input.buses ?? []
    const tightest = Math.min(...buses.map((b) => b.maxLengthSkew ?? Infinity))
    return Object.fromEntries(
      buses.map((b) => [
        b.busId,
        (b.maxLengthSkew ?? Infinity) === tightest && buses.length > 1
          ? (this.options.criticalViaCost ?? 4)
          : (this.options.viaCost ?? 1.2),
      ]),
    )
  }

  getOutput(): SimpleRouteJson {
    return {
      ...this.input,
      traces: [...(this.input.traces ?? []), ...this.traces],
    }
  }

  override visualize(): GraphicsObject {
    const traces = [
      ...(this.input.traces ?? []),
      ...(this.solved ? this.traces : this.done.flat()),
    ]
    return {
      rects: this.input.obstacles.map((o) => ({
        center: o.center,
        width: o.width,
        height: o.height,
        fill: "rgba(120,120,120,0.35)",
        layer: o.layers[0],
      })),
      lines: traces.flatMap((t) =>
        t.route.slice(1).flatMap((p, i) => {
          const q = t.route[i]
          return p.route_type === "wire" &&
            q.route_type === "wire" &&
            p.layer === q.layer
            ? [
                {
                  points: [
                    { x: q.x, y: q.y },
                    { x: p.x, y: p.y },
                  ],
                  strokeColor: layerColor(p.layer),
                  strokeWidth: p.width,
                  layer: p.layer,
                  label: t.connection_name,
                },
              ]
            : []
        }),
      ),
      circles: traces.flatMap((t) =>
        t.route.flatMap((p) =>
          p.route_type === "via"
            ? [
                {
                  center: { x: p.x, y: p.y },
                  radius: (p.via_diameter ?? 0.3) / 2,
                  fill: "rgba(240,200,60,0.8)",
                  label: t.connection_name,
                },
              ]
            : [],
        ),
      ),
    }
  }
}

/** All differential pairs first, then every other net in one joint negotiation.
 *
 * Pairs are the least flexible copper (two coupled members, equal vias, a common
 * gather point at each end), so they claim their corridors while the board is
 * empty. Single-ended nets are then negotiated together: freezing a tight class
 * before a looser one lets the first class wall the second in around the ball
 * fields (address/command wrapped round the memory before the data bytes could
 * leave), whereas a joint negotiation lets slack-rich nets give way. Bus windows
 * and via prices per bus still rank the singles inside that negotiation. */
function defaultStages(input: SimpleRouteJson): NegotiatedLaneStage[] {
  const paired = new Set(
    (input.differentialPairs ?? []).flatMap((p) => p.connectionNames),
  )
  const names = input.connections.map((c) => c.name)
  return [
    { connectionNames: names.filter((n) => paired.has(n)) },
    { connectionNames: names.filter((n) => !paired.has(n)) },
  ].filter((stage) => stage.connectionNames.length)
}

type Box = { minX: number; maxX: number; minY: number; maxY: number }
const swap = <T extends Point>(p: T): T => ({ ...p, x: p.y, y: p.x })
const transposeBox = (b: Box): Box => ({
  minX: b.minY,
  maxX: b.maxY,
  minY: b.minX,
  maxY: b.maxX,
})
const transposeTrace = (t: Trace): Trace => ({
  ...t,
  route: t.route.map(swap),
})
function transposeSrj(input: SimpleRouteJson): SimpleRouteJson {
  return {
    ...input,
    bounds: transposeBox(input.bounds),
    obstacles: input.obstacles.map((o) => ({
      ...o,
      center: swap(o.center),
      width: o.height,
      height: o.width,
    })),
    connections: input.connections.map((c) => ({
      ...c,
      pointsToConnect: c.pointsToConnect.map(swap),
    })),
    traces: input.traces?.map(transposeTrace),
  }
}
