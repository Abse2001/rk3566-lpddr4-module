// Build the tscircuit logo as filled silkscreen regions (pcb_silkscreen_graphic BRep) from the
// official vector SVG: rounded square = outer ring, pin-1 dot and "ts" letters = holes.
// Usage: bun logo.ts <in.circuit.json> <out.circuit.json>
import { readFileSync, writeFileSync } from "node:fs"
import SVGPathCommander from "svg-path-commander"

type Pt = { x: number; y: number }
type Ring = { vertices: Pt[] }

const VIEW = 460
const RX = 94
const DOT = { cx: 76.75, cy: 82.75, r: 22.5 }

function letterRings(): Pt[][] {
  const svg = readFileSync(new URL("./ts-logo.svg", import.meta.url), "utf8")
  const d = svg.match(/<path[^>]* d="([^"]+)"/)![1]
  const segs = new SVGPathCommander(d).toAbsolute().normalize().toCurve().segments as any[]
  const rings: Pt[][] = []
  let cur: Pt[] = []
  let p: Pt = { x: 0, y: 0 }
  for (const s of segs) {
    if (s[0] === "M") {
      if (cur.length > 2) rings.push(cur)
      p = { x: s[1], y: s[2] }
      cur = [p]
    } else if (s[0] === "C") {
      const [x1, y1, x2, y2, x, y] = s.slice(1)
      const n = 24
      for (let i = 1; i <= n; i++) {
        const t = i / n
        const u = 1 - t
        cur.push({
          x: u * u * u * p.x + 3 * u * u * t * x1 + 3 * u * t * t * x2 + t * t * t * x,
          y: u * u * u * p.y + 3 * u * u * t * y1 + 3 * u * t * t * y2 + t * t * t * y,
        })
      }
      p = { x, y }
    } else if (s[0] === "Z") {
      if (cur.length > 2) rings.push(cur)
      cur = []
    }
  }
  if (cur.length > 2) rings.push(cur)
  return rings.map(dedupe)
}

function dedupe(r: Pt[]): Pt[] {
  const out: Pt[] = []
  for (const q of r) {
    const l = out[out.length - 1]
    if (!l || Math.hypot(q.x - l.x, q.y - l.y) > 0.05) out.push(q)
  }
  const f = out[0]
  const l = out[out.length - 1]
  if (Math.hypot(f.x - l.x, f.y - l.y) < 0.05) out.pop()
  return out
}

function roundedSquare(): Pt[] {
  const pts: Pt[] = []
  const corners = [
    { cx: VIEW - RX, cy: RX, a0: -90 },
    { cx: VIEW - RX, cy: VIEW - RX, a0: 0 },
    { cx: RX, cy: VIEW - RX, a0: 90 },
    { cx: RX, cy: RX, a0: 180 },
  ]
  for (const c of corners)
    for (let i = 0; i <= 32; i++) {
      const a = ((c.a0 + (90 * i) / 32) * Math.PI) / 180
      pts.push({ x: c.cx + RX * Math.cos(a), y: c.cy + RX * Math.sin(a) })
    }
  return pts
}

function circle(): Pt[] {
  return Array.from({ length: 64 }, (_, i) => {
    const a = (2 * Math.PI * i) / 64
    return { x: DOT.cx + DOT.r * Math.cos(a), y: DOT.cy + DOT.r * Math.sin(a) }
  })
}

const signedArea = (r: Pt[]): number =>
  r.reduce((s, p, i) => {
    const q = r[(i + 1) % r.length]
    return s + p.x * q.y - q.x * p.y
  }, 0) / 2

function orient(r: Pt[], ccw: boolean): Pt[] {
  return signedArea(r) > 0 === ccw ? r : [...r].reverse()
}

function place(r: Pt[], cx: number, cy: number, size: number, mirror: boolean): Pt[] {
  const s = size / VIEW
  const m = mirror ? -1 : 1
  return r.map((p) => ({
    x: +(cx + m * (p.x - VIEW / 2) * s).toFixed(4),
    y: +(cy - (p.y - VIEW / 2) * s).toFixed(4),
  }))
}

function logo(id: string, cx: number, cy: number, size: number, layer: "top" | "bottom") {
  const mirror = layer === "bottom"
  const outer = orient(place(roundedSquare(), cx, cy, size, mirror), true)
  const holes = [circle(), ...letterRings()].map((h) => orient(place(h, cx, cy, size, mirror), false))
  return {
    type: "pcb_silkscreen_graphic",
    pcb_silkscreen_graphic_id: id,
    pcb_component_id: "pcb_component_0",
    layer,
    shape: "brep",
    brep_shape: { outer_ring: { vertices: outer }, inner_rings: holes.map((v): Ring => ({ vertices: v })) },
  }
}

const [inPath, outPath] = process.argv.slice(2)
const cj = JSON.parse(readFileSync(inPath, "utf8")) as any[]
const inBox = (e: any, cx: number, cy: number, half: number): boolean =>
  e.route.every((p: Pt) => Math.abs(p.x - cx) <= half + 0.2 && Math.abs(p.y - cy) <= half + 0.2)
const LOGOS = [
  { id: "pcb_silkscreen_graphic_logo_top", cx: 15.9, cy: -19.1, size: 5.4, layer: "top" as const },
  { id: "pcb_silkscreen_graphic_logo_bottom", cx: 15.35, cy: -18.5, size: 6.4, layer: "bottom" as const },
]
let removed = 0
const kept = cj.filter((e) => {
  if (e.type === "pcb_silkscreen_graphic" && String(e.pcb_silkscreen_graphic_id).includes("logo")) return false
  if (e.type !== "pcb_silkscreen_path") return true
  const hit = LOGOS.some((l) => e.layer === l.layer && e.stroke_width === 0.15 && e.route.length === 2 && e.route[0].y === e.route[1].y && inBox(e, l.cx, l.cy, l.size / 2))
  if (hit) removed++
  return !hit
})
const added = LOGOS.map((l) => logo(l.id, l.cx, l.cy, l.size, l.layer))
writeFileSync(outPath, JSON.stringify([...kept, ...added]))
console.log(`removed ${removed} scanline paths, added ${added.length} logos with holes:`, added.map((a) => a.brep_shape.inner_rings.length))
