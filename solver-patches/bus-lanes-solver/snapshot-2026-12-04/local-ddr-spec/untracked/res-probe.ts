import { NegotiatedNetSolver } from "./lib/negotiated-net-solver"
import { NegotiatedRouteSolver } from "./lib/negotiated-route-solver"
import { readSample } from "/home/user/bus-lanes-solver/scripts/negotiated/read-sample"
import { readFileSync } from "node:fs"
const input = readSample(process.argv[2]); const o = JSON.parse(readFileSync(process.argv[3], "utf8"))
const r = new NegotiatedRouteSolver(input, { ...o, matchedEngines: ["negotiated"] }) as any
r.step(); while (r.planeDropSolver && !r.planeDropSolver.solved && !r.failed) r.step()
const a = new NegotiatedNetSolver(input, { ...o.nets, onlyNets: [process.argv[4]], preloadedTraces: r.planeDropSolver.traces }); a.solve()
for (const t of a.traces) console.log(t.route.map((p: any) => `${p.route_type[0]}${p.layer ?? ""}(${p.x.toFixed(2)},${p.y.toFixed(2)})`).join(" "))
