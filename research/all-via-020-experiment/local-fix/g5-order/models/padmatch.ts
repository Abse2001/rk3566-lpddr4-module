// Find how a JLCPCB/EasyEDA footprint sits on the board: the quarter turn (and bottom-side mirror) that maps
// the supplier's pads onto our pads, matched by pin number where the part is polarised.
type Pt = { x: number; y: number }
export type Pad = Pt & { pin: string | null; w: number; h: number }
export type Fit = { turn: number; cost: number; centre: Pt; worst: number }

export function padsOf(els: any[], pcbComponentId: string | null, pinOf: (p: any) => string | null): Pad[] {
  return els
    .filter((e) => (e.type === "pcb_smtpad" || e.type === "pcb_plated_hole") && (pcbComponentId === null || e.pcb_component_id === pcbComponentId))
    .map((e) => {
      const c = e.shape === "polygon" ? centroid(e.points) : { x: e.x, y: e.y }
      return { ...c, pin: pinOf(e), w: e.width ?? e.outer_diameter ?? 0, h: e.height ?? e.outer_diameter ?? 0 }
    })
}

export function centroid(ps: Pt[]): Pt {
  return { x: ps.reduce((s, p) => s + p.x, 0) / ps.length, y: ps.reduce((s, p) => s + p.y, 0) / ps.length }
}

// Supplier frame -> board frame: bottom parts are seen mirrored in x from the top, then turned.
export function place(p: Pt, turn: number, bottom: boolean): Pt {
  const x = bottom ? -p.x : p.x
  const a = (turn * Math.PI) / 180
  return { x: x * Math.cos(a) - p.y * Math.sin(a), y: x * Math.sin(a) + p.y * Math.cos(a) }
}

export function fitSupplierPads(ours: Pad[], theirs: Pad[], bottom: boolean, byPin: boolean): Fit {
  if (ours.length !== theirs.length) throw new Error(`pad count differs: ours ${ours.length}, supplier ${theirs.length}`)
  const oc = centroid(ours)
  const tc = centroid(theirs)
  let best: Fit | null = null
  for (const turn of [0, 90, 180, 270]) {
    let cost = 0
    let worst = 0
    for (const t of theirs) {
      const q = place({ x: t.x - tc.x, y: t.y - tc.y }, turn, bottom)
      const cands = byPin ? ours.filter((o) => o.pin === t.pin) : ours
      if (cands.length === 0) throw new Error(`supplier pin ${t.pin} has no pad on the board`)
      const d = Math.min(...cands.map((o) => Math.hypot(o.x - oc.x - q.x, o.y - oc.y - q.y)))
      cost += d
      worst = Math.max(worst, d)
    }
    if (!best || cost < best.cost - 1e-9) {
      const o = place(tc, turn, bottom)
      best = { turn, cost, worst, centre: { x: oc.x - o.x, y: oc.y - o.y } }
    }
  }
  return best!
}
