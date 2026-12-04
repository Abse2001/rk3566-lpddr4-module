// bun mesh-test.ts <input> <options> <routed with grid> <out>
import { readFileSync, writeFileSync } from "node:fs"
import { MeshOrdinaryNetSolver } from "./lib/mesh-ordinary-nets"
import { laneConnectionNames } from "./lib/negotiated-route-solver"
import { readSample } from "/home/user/bus-lanes-solver/scripts/negotiated/read-sample"
const [inputPath, optionsPath, routedPath, out] = process.argv.slice(2)
const input = readSample(inputPath)
const options = JSON.parse(readFileSync(optionsPath, "utf8"))
const routed = JSON.parse(readFileSync(routedPath, "utf8"))
const lanes = laneConnectionNames(input)
const planes = new Set(Object.keys(options.nets?.planeNets ?? {}))
const fixed = routed.traces.filter((t: any) => lanes.has(t.connection_name) || planes.has(t.connection_name))
const names = input.connections.filter((c: any) => !lanes.has(c.name) && !planes.has(c.name)).map((c: any) => c.name)
console.log("ordinary nets", names.length, "fixed traces", fixed.length)
const s = new MeshOrdinaryNetSolver(input, names, fixed, options.nets ?? {})
const t0 = performance.now()
while (!s.solved && !s.failed && performance.now() - t0 < 900000) s.step()
console.log("MESH", s.solved, s.failed, s.error, "secs", Math.round((performance.now() - t0) / 1000), "traces", s.traces.length)
if (s.solved) writeFileSync(out, JSON.stringify({ ...input, traces: [...(input.traces ?? []), ...fixed, ...s.traces] }))
