import { readFileSync } from "node:fs"
import { stitchReturnPaths } from "./lib/stitch-return-paths"
import { readSample } from "/home/user/bus-lanes-solver/scripts/negotiated/read-sample"
const [inputPath, optionsPath, routedPath] = process.argv.slice(2)
const input = readSample(inputPath)
const options = JSON.parse(readFileSync(optionsPath, "utf8"))
const routed = JSON.parse(readFileSync(routedPath, "utf8"))
const supplied = new Set((input.traces ?? []).map((t: unknown) => JSON.stringify(t)))
const drawn: any[] = routed.traces.filter((t: unknown) => !supplied.has(JSON.stringify(t)))
const matched = new Set([...(input.buses ?? []).flatMap((b: any) => b.connectionNames), ...(input.differentialPairs ?? []).flatMap((p: any) => p.connectionNames)])
const planes = new Set(Object.keys(options.nets?.planeNets ?? {}))
const need = drawn.filter((t) => matched.has(t.connection_name)).flatMap((t) => t.route.filter((p: any) => p.route_type === "via")).length
const run = (label: string, ts: any[]) => console.log(label, "signal vias", need, "stitches placed", stitchReturnPaths(input, ts, options.returnPath).length)
const viasOnly = (t: any) => ({ ...t, route: t.route.filter((p: any) => p.route_type === "via") })
run("all copper", drawn)
run("matched + plane drops", drawn.filter((t) => matched.has(t.connection_name) || planes.has(t.connection_name)))
run("matched only", drawn.filter((t) => matched.has(t.connection_name)))
run("matched vias only (no wires) + plane drops", drawn.filter((t) => matched.has(t.connection_name) || planes.has(t.connection_name)).map((t) => matched.has(t.connection_name) ? viasOnly(t) : t))
