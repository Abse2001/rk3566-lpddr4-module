// HDMI protection ECO. Footprints follow the selected JLC/LCSC component libraries.
import type { ChipProps } from '@tscircuit/props'
import parts from './design/hdmi-protection.json'
export function makeHdmiProtection(c: {ref:string}, common:any) {
 const p=(parts as any[]).find(p=>p.ref===c.ref)!
 return <chip key={c.ref} {...common} manufacturerPartNumber={p.mpn}
   pinLabels={Object.fromEntries(p.pads.map((q:any)=>[`pin${q.pin}`,[q.pin]]))}
   footprint={<footprint>
    {p.pads.map((q:any)=><smtpad key={q.pin} portHints={[q.pin]} pcbX={q.cx} pcbY={q.cy} width={q.w} height={q.h} shape="rect" />)}
    <courtyardoutline outline={[
     {x:-p.body[0]/2-.075,y:-p.body[1]/2-.075},{x:p.body[0]/2+.075,y:-p.body[1]/2-.075},
     {x:p.body[0]/2+.075,y:p.body[1]/2+.075},{x:-p.body[0]/2-.075,y:p.body[1]/2+.075},
     {x:-p.body[0]/2-.075,y:-p.body[1]/2-.075}]} />
   </footprint>} />
}
