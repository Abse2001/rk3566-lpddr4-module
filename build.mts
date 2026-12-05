import { Circuit } from '@tscircuit/core'
import { createElement } from 'react'
import { writeFileSync } from 'node:fs'
import Board from './index.tsx'
const circuit = new Circuit()
circuit.add(createElement((Board as any).default ?? Board))
await circuit.renderUntilSettled()
const data = circuit.getCircuitJson()
writeFileSync(new URL('./index.circuit.json', import.meta.url), JSON.stringify(data))
console.log(`Built ${data.length} circuit elements; ${data.filter((e: any) => e.type.includes('error')).length} diagnostics. Review diagnostics before ordering.`)
