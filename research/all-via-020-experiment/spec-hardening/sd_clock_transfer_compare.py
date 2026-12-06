"""Supplemental before/after SD clock reference-port channel comparison.
50-ohm scattering parameters are a reference convention, not SD driver/load
models. Module copper only; no receiver mask, carrier, mutual fields or PDN.
"""
from pathlib import Path
import sys,json,math,types
G=Path(__file__).resolve().parent;R=G.parents[2];sys.path.insert(0,str(R/'research/hdmi-eco'));sys.path.insert(0,str(G.parent))
from geometry_inputs import load_pads
from topology_channel import Channel
from network_frequency import Network
cases=['factory-polished-final',sys.argv[1] if len(sys.argv)>1 else 'bga-passive-balanced-checked'];frequencies=[10e6,104e6,208e6,520e6,1e9,3e9,6e9];records=[];responses=[]
for case in cases:
 cu=json.load(open(G/case/'copper.json'));truth=dict(cu,_use_rendered_pad_baseline=True);pads=load_pads(R,truth)['pads'];m=Channel(cu,pads,'CM4_SD_CLK','module_');ports=[r for r in m.pads if r in ['J1','J2']];assert len(ports)==1;output=ports[0];path=m.main_path('U1',output);m.pads['J2']=m.pads[output]
 dummy=types.SimpleNamespace(edges=[],via_nodes=[],pads={'Module1':'receiver_reference','J22':'receiver_reference'})
 co=dict(port_impedance=50,connector_L=0,connector_C=0,via_cap=.3,C=[0,0],Lg=0)
 network=Network(m,dummy,co,0,port_mode=True);values=[];rows=[]
 for f in frequencies:
  s21,s11=network.solve(f);assert math.isfinite(abs(s21)) and math.isfinite(abs(s11));values.append(s21);rows.append(dict(frequency_Hz=f,S21=[s21.real,s21.imag],insertion_loss_dB=-20*math.log10(abs(s21)),return_loss_dB=-20*math.log10(max(abs(s11),1e-15))))
 responses.append(values);records.append(dict(case=case,module_output=output,path=path,results=rows))
changes=[]
for f,before,after in zip(frequencies,*responses):
 ratio=after/before;changes.append(dict(frequency_Hz=f,insertion_loss_change_dB=-20*math.log10(abs(ratio)),equivalent_delay_change_ps=-math.atan2(ratio.imag,ratio.real)/(2*math.pi*f)*1e12))
out=dict(classification='Reference-port transfer comparison only; NOT SD/SDR104 interface compliance or startup proof',assumptions='Existing uncoupled analytical RLGC/whole-barrel model;50ohm reference ports;0.3pF assumed via capacitance;0.03ohm artificial output contact retained in both cases;exact rendered pad coordinates',cases=records,changes=changes)
P=G/cases[-1]/'simulations';P.mkdir(exist_ok=True);(P/'sd-clock-transfer-comparison.json').write_text(json.dumps(out,indent=2)+'\n');print(changes)
