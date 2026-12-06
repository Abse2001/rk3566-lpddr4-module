"""Rerun the unchanged failing repository HDMI stress case on restored geometry."""
from pathlib import Path
import json,sys
G=Path(__file__).resolve().parent;R=G.parents[2];sys.path.insert(0,str(R/'research/hdmi-eco'))
from topology_channel import Channel
from hdmi_frequency_sweep import task
C=G/(sys.argv[1] if len(sys.argv)>1 else 'hdmi-clock-restored-seed');cu=json.load(open(C/'copper.json'));pads=json.load(open(R/'research/hdmi-eco/si/updated-pads.json'))['pads'];carrier=json.load(open(R/'research/hdmi-eco/validation/carrier-hdmi.json'));models={}
for side in ['P','N']:
 net='HDMI_TX_CLK'+side;models[('updated',net)]=(Channel(cu,pads,net,'m'+side.lower()+'_'),Channel(carrier,carrier['pads'],net,'c'+side.lower()+'_',True),None,None)
co={'name':'high_loading','C':[.32,.32],'Lg':2,'receiver_C':1,'via_cap':.45,'pad_C':.08,'connector_L':1,'connector_C':.4,'delay_scale':1.05,'loss_scale':1.5,'tan_delta':.025}
r=task(('updated','HDMI_TX_CLK',6000,co),models);(C/'clock-stress-rerun.json').write_text(json.dumps(r,indent=2)+'\n');print(r);assert r['finite'] and r['eye_height_mV']>0 and r['positive_eye_width_ps']>0
