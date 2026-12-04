import { readFileSync } from "node:fs"
import { copperObstacles } from "./lib/mesh-ordinary-nets"
const routed = JSON.parse(readFileSync(process.argv[2], "utf8"))
const o = copperObstacles(routed.traces, ["top","inner1","inner2","inner3","inner4","bottom"], 0.25)
console.log("obstacles", o.length, "input obstacles", routed.obstacles.length)
