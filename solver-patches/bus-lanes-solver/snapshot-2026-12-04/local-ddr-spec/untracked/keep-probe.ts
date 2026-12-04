import { readFileSync } from "node:fs"
import { gunzipSync } from "node:zlib"
import { NegotiatedNetSolver } from "./lib/negotiated-net-solver"
import { NegotiatedRouteSolver } from "./lib/negotiated-route-solver"
const R = "/home/user/bus-lanes-solver/tests/fixtures/rk3566-core"
const input = JSON.parse(gunzipSync(readFileSync(`${R}/input.srj.json.gz`)).toString())
const options = JSON.parse(readFileSync(`${R}/options.json`, "utf8"))
const ck = JSON.parse(readFileSync("../fast/rk11.ckpt.json", "utf8"))
const ddr = ck.done.flat()
const solver: any = new NegotiatedRouteSolver(input, { ...options })
while (!solver.planeDropSolver?.solved) solver.step()
const nets = ["VDDA_0V9", "VCC_3V3", "VCC_1V8", "VCCA1V8_PMU", "VCCIO_SD", "VCCA_1V8", "VCC3V3_PMU", "VDDA0V9_IMAGE"]
for (const keepNames of [[], [process.env.KEEP ?? "DDR_DQ2_a"]]) {
  const keep = ddr.filter((t: any) => keepNames.includes(t.connection_name))
  const t0 = performance.now(); let lines = 0
  const alone = new NegotiatedNetSolver(input, { ...options.nets, onlyNets: nets, avoidTraces: ddr.filter((t: any) => !keep.includes(t)),
    preloadedTraces: [...solver.planeDropSolver.traces, ...keep], onLog: (l: string) => { if (lines++ < 6 || /SOLVED|FAILED|iter (10|20|40|59)\b/.test(l)) console.log("   ", l.slice(0, 200)) } })
  alone.solve()
  console.log(`keep [${keepNames}] -> solved ${alone.solved} in ${((performance.now() - t0) / 1e3).toFixed(0)}s, stuck ${alone.stuck}`)
}
