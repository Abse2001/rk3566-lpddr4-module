import { convertCircuitJsonToGerberFiles } from 'circuit-json-to-gerber'
import { readFileSync, writeFileSync, mkdirSync } from 'node:fs'
const root = new URL('./', import.meta.url)
const data = JSON.parse(readFileSync(new URL('index.circuit.json', root), 'utf8'))
const out = new URL('dist/fabrication/gerbers/', root)
mkdirSync(out, { recursive: true })
const files = convertCircuitJsonToGerberFiles(data)
for (const [name, text] of Object.entries(files)) writeFileSync(new URL(name, out), text as string)
console.log(`Wrote ${Object.keys(files).length} Gerber/drill files to dist/fabrication/gerbers. Export success is not manufacturing approval.`)
