// Renders index.tsx with tscircuit and writes source/tsx/out.circuit.json (local check of the TSX project).
import { Circuit } from "@tscircuit/core"
import { createElement } from "react"
import Board from "../../index"
const t0 = performance.now(), circuit = new Circuit()
circuit.add(createElement(Board))
await circuit.renderUntilSettled()
const cj: any[] = circuit.getCircuitJson()
await Bun.write(import.meta.dir + "/out.circuit.json", JSON.stringify(cj))
const kinds: Record<string, number> = {}; for (const e of cj) if (/pcb_trace$|pcb_via$|pour$|error|source_net$|source_trace$/.test(e.type)) kinds[e.type] = (kinds[e.type] ?? 0) + 1
console.log(`rendered in ${((performance.now() - t0) / 1e3).toFixed(0)}s`, JSON.stringify(kinds))
const byMsg: Record<string, number> = {}; for (const e of cj.filter((e) => e.type.includes("error"))) { const k = e.type + ": " + (e.message ?? "").replace(/[-\d.]+/g, "#").slice(0, 110); byMsg[k] = (byMsg[k] ?? 0) + 1 }
for (const [k, n] of Object.entries(byMsg).sort((a, b) => b[1] - a[1]).slice(0, 12)) console.log(`  ${n} x ${k}`)
