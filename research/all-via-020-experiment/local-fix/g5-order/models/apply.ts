// Give every placed part its JLCPCB/EasyEDA 3D model, oriented by fitting the supplier's pads onto ours,
// and relabel D9's pins so pin 1 is the anode (tscircuit and JLC convention; the GND pad is the cathode).
// Usage: bun apply.ts <in.circuit.json> <out.circuit.json>
import { readFileSync, writeFileSync } from "node:fs"
import { padsOf, fitSupplierPads } from "./padmatch.ts"

// LCSC parts EasyEDA has no data for: use the model of a JLC part with the same body.
const STAND_IN: Record<string, string> = { C2903663: "C7432760", C1555: "C1549" }
const CDN = "https://modelcdn.tscircuit.com/easyeda_models/assets"
const BOARD_HALF_THICKNESS = 0.6

const [inPath, outPath] = process.argv.slice(2)
const cj: any[] = JSON.parse(readFileSync(inPath, "utf8"))
const byId = (type: string, key: string): Map<string, any> =>
  new Map(cj.filter((e) => e.type === type).map((e) => [e[key], e]))

relabelD9()
const src = byId("source_component", "source_component_id")
const sport = byId("source_port", "source_port_id")
const pport = byId("pcb_port", "pcb_port_id")
const ourPin = (p: any): string | null => {
  const s = sport.get(pport.get(p.pcb_port_id)?.source_port_id)
  return s?.pin_number != null ? String(s.pin_number) : null
}
const theirPin = (p: any): string | null => {
  const h = (p.port_hints ?? []).map(String).find((x: string) => /^(pin)?\d+$/i.test(x))
  return h ? h.replace(/^pin/i, "") : null
}
const POLARISED = new Set(["simple_led", "simple_diode", "simple_chip", "simple_transistor", "simple_mosfet"])

const report: string[] = []
let cadSeq = 0
for (const pc of cj.filter((e) => e.type === "pcb_component")) {
  const s = src.get(pc.source_component_id)
  const pn: string | undefined = s?.supplier_part_numbers?.jlcpcb?.[0]
  if (!s || !pn) continue
  let cad = cj.find((e) => e.type === "cad_component" && e.pcb_component_id === pc.pcb_component_id)
  if (cad?.model_obj_url) continue
  const modelPn = STAND_IN[pn] ?? pn
  const part = JSON.parse(readFileSync(`${import.meta.dir}/parts/${modelPn}.json`, "utf8"))
  const fp: any[] = part.footprintCircuitJson
  const jcad = fp.find((e) => e.type === "cad_component")
  if (!jcad?.model_obj_url) throw new Error(`${s.name}: ${modelPn} has no EasyEDA model`)
  const uuid = String(jcad.model_obj_url).split("/").pop()
  const bottom = pc.layer === "bottom"
  const polarised = POLARISED.has(s.ftype)
  const fit = fitSupplierPads(padsOf(cj, pc.pcb_component_id, ourPin), padsOf(fp, null, theirPin), bottom, polarised)
  if (fit.worst > 0.15) throw new Error(`${s.name} ${pn}: supplier pads do not fit ours (worst ${fit.worst.toFixed(3)} mm)`)
  const offsetZ = jcad.rotation?.z ?? 0
  let rotation: { x: number; y: number; z: number }
  if (cad?.footprinter_string) {
    // passives: keep the placement of the generic model (same body axis); both bodies are symmetric
    const turnMod = ((((bottom ? -cad.rotation.z : cad.rotation.z) - fit.turn) % 180) + 180) % 180
    if (turnMod !== 0) throw new Error(`${s.name}: existing model axis disagrees with the pad fit`)
    rotation = { ...cad.rotation, z: (((cad.rotation.z + offsetZ) % 360) + 360) % 360 }
  } else {
    if (bottom) throw new Error(`${s.name}: no rule checked for new bottom-side models`)
    rotation = { x: 0, y: 0, z: (fit.turn + offsetZ) % 360 }
  }
  const model = {
    position: cad?.footprinter_string ? cad.position : { x: fit.centre.x, y: fit.centre.y, z: bottom ? -BOARD_HALF_THICKNESS : BOARD_HALF_THICKNESS },
    rotation,
    model_obj_url: `${CDN}/${modelPn}.obj?uuid=${uuid}&cachebust_origin=`,
    model_step_url: `${CDN}/${modelPn}.step?uuid=${uuid}&cachebust_origin=`,
    model_origin_alignment: "center_of_component_on_board_surface",
    anchor_alignment: "center_of_component_on_board_surface",
    model_origin_position: jcad.model_origin_position,
  }
  if (cad) {
    delete cad.footprinter_string
    delete cad.show_as_bounding_box
    Object.assign(cad, model)
  } else {
    cad = { type: "cad_component", cad_component_id: `cad_component_jlc${++cadSeq}`, pcb_component_id: pc.pcb_component_id, source_component_id: pc.source_component_id, ...model }
    cj.push(cad)
  }
  report.push(`${s.name.padEnd(5)} ${pn.padEnd(9)} model ${modelPn.padEnd(9)} ${pc.layer.padEnd(6)} turn ${String(fit.turn).padStart(3)} cad z ${String(rotation.z).padStart(3)} fit ${fit.worst.toFixed(3)}${polarised ? " by pin" : ""}`)
}
writeFileSync(outPath, JSON.stringify(cj))
console.log(report.join("\n"))
console.log(`${report.length} models added`)

function relabelD9(): void {
  const d9 = cj.find((e) => e.type === "source_component" && e.name === "D9")
  const ports = cj.filter((e) => e.type === "source_port" && e.source_component_id === d9.source_component_id)
  const gndSide = ports.find((p) => p.port_hints.includes("cathode"))
  if (gndSide.pin_number === 2) return
  for (const p of ports) {
    const anode = p !== gndSide
    p.name = anode ? "pin1" : "pin2"
    p.pin_number = anode ? 1 : 2
    p.port_hints = anode ? ["pin1", "1", "anode", "pos"] : ["pin2", "2", "cathode", "neg"]
    const pcbPort = cj.find((e) => e.type === "pcb_port" && e.source_port_id === p.source_port_id)
    const pad = cj.find((e) => e.type === "pcb_smtpad" && e.pcb_port_id === pcbPort.pcb_port_id)
    pad.port_hints = [anode ? "1" : "2"]
  }
}
