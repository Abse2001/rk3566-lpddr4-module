// bun stitch-file.ts <input> <options.json> <routed.json> <out.json>
import { readFileSync, writeFileSync } from "node:fs"
import { stitchReturnPaths } from "./lib/stitch-return-paths"
import { readSample } from "/home/user/bus-lanes-solver/scripts/negotiated/read-sample"
const [inputPath, optionsPath, routedPath, out] = process.argv.slice(2)
const input = readSample(inputPath)
const options = JSON.parse(readFileSync(optionsPath, "utf8"))
const routed = JSON.parse(readFileSync(routedPath, "utf8"))
const supplied = new Set((input.traces ?? []).map((t: unknown) => JSON.stringify(t)))
const drawn = routed.traces.filter((t: unknown) => !supplied.has(JSON.stringify(t)))
const added = stitchReturnPaths(input, drawn, options.returnPath)
console.log("stitching vias added", added.length)
writeFileSync(out, JSON.stringify({ ...routed, traces: [...routed.traces, ...added] }))
