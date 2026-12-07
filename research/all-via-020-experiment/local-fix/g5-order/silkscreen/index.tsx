// RK3566 + LPDDR4 compute module (CM4 form factor) as a tscircuit board.
// Parts and placement come from source/design; the routed copper, vias and planes come from board-data/
// (written by source/tsx/gen.ts from the checked board). Nothing is autorouted: the copper is placed as saved.
import { makePart } from "./source/parts"
import netlist from "./source/design/netlist.json"
import placement from "./source/design/placement.json"
import data from "./board-data"
// Branding (tscircuit logo + module name, both sides) and added pin-1 / polarity marks, in board coordinates.
import silk from "./board-data/silkscreen.json"

const BOARD = { x0: -3.5, x1: 36.5, y0: -51.5, y1: 3.5 }
const CX = (BOARD.x0 + BOARD.x1) / 2
const CY = (BOARD.y0 + BOARD.y1) / 2
const place = placement as any

export default () => (
  <board
    width={BOARD.x1 - BOARD.x0}
    height={BOARD.y1 - BOARD.y0}
    layers={6}
    thickness={1.2}
    routingDisabled
    schematicDisabled
    schAutoLayoutEnabled={false}
    minTraceWidth={0.1}
    minTraceToPadEdgeClearance={0.1}
    minViaHoleDiameter={0.15}
    minViaPadDiameter={0.25}
    isViaInPadAllowed={true}
    title="RK3566 + LPDDR4 compute module (CM4 form factor)"
  >
    <group pcbX={-CX} pcbY={-CY}>
      {(netlist.components as any[]).map((c) => makePart(c, place[c.ref]))}
      {[[0, 0], [33, 0], [0, -48], [33, -48]].map(([x, y], i) => (
        <hole key={`H${i + 1}`} name={`H${i + 1}`} pcbX={x} pcbY={y} diameter={2.7} />
      ))}
    </group>
    {/* netlist: every pad to its net */}
    {(data.ports as any[]).map((p, i) => (
      <trace key={`n${i}`} from={p.sel} to={`net.${p.net}`} />
    ))}
    {/* saved copper (board coordinates) */}
    {(data.traces as any[]).map((t, i) => (
      <pcbtrace key={`t${i}`} route={t.route} source_trace_id={t.st} />
    ))}
    {(data.vias as any[]).map((v, i) => (
      <via key={`v${i}`} pcbX={v.x} pcbY={v.y} fromLayer="top" toLayer="bottom" holeDiameter={v.hole} outerDiameter={v.d} connectsTo={`net.${v.net}`} />
    ))}
    {(data.pours as any[]).map((p, i) => (
      <copperpour key={`p${i}`} connectsTo={`net.${p.net}`} layer={p.layer} outline={p.outline} clearance={0} coveredWithSolderMask={true} />
    ))}
    {(silk.paths as any[]).map((p, i) => (
      <silkscreenpath key={`sp${i}`} layer={p.layer} strokeWidth={p.w} route={p.route.map(([x, y]: number[]) => ({ x, y }))} />
    ))}
    {(silk.texts as any[]).map((t, i) => (
      <silkscreentext key={`st${i}`} layer={t.layer} pcbX={t.x} pcbY={t.y} fontSize={t.size} text={t.text} anchorAlignment="center" />
    ))}
    {(silk.circles as any[]).map((c, i) => (
      <silkscreencircle key={`sc${i}`} layer={c.layer} pcbX={c.x} pcbY={c.y} radius={c.r} strokeWidth={c.w} />
    ))}
  </board>
)
