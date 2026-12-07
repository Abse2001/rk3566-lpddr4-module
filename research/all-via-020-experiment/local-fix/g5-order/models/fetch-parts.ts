import { getPlatformConfig } from "/workspace/core/node_modules/@tscircuit/eval/dist/platform-config/getPlatformConfig.js"
import { readFileSync, writeFileSync, mkdirSync } from "node:fs"
const need: string[] = JSON.parse(readFileSync(import.meta.dir + "/need.json", "utf8"))
const cfg: any = getPlatformConfig()
mkdirSync(import.meta.dir + "/parts", { recursive: true })
for (const pn of need) {
  try {
    const r = await cfg.footprintLibraryMap.jlcpcb(pn)
    writeFileSync(`${import.meta.dir}/parts/${pn}.json`, JSON.stringify(r))
    const cad = r.footprintCircuitJson.find((e: any) => e.type === "cad_component")
    console.log(pn, "ok", cad ? Object.keys(cad).filter((k) => k.startsWith("model")).join(",") : "NO CAD", JSON.stringify(r.cadModel)?.slice(0, 160))
  } catch (e: any) { console.log(pn, "ERR", String(e.message).slice(0, 200)) }
}
