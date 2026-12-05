"""Actual-topology HDMI circuit screening, including the official CM4IO copper.

Uses explicit assumptions, not vendor I/O models. A completed run is NOT HDMI
certification. No limits or original test results are suppressed by this model.
"""
import json,os,math,sys,subprocess,tempfile,concurrent.futures,hashlib
from pathlib import Path
import numpy as np
from topology_channel import Channel
R=Path(__file__).resolve().parents[2];IN=R/'research/hdmi-eco/si';OUT=R/'research/hdmi-eco/validation';OUT.mkdir(exist_ok=True)

def prbs(n=127):
    s=127;bits=[]
    for _ in range(n):b=((s>>6)^(s>>5))&1;s=((s<<1)|b)&127;bits.append(b)
    return bits
def build_models():
    carrier=json.loads((OUT/'carrier-hdmi.json').read_text());models={};checks=[]
    for case in ['baseline','updated']:
        cu=json.loads((IN/(case+'-copper.json')).read_text());pads=json.loads((IN/(case+'-pads.json')).read_text())['pads']
        for base in ['HDMI_TX_CLK','HDMI_TX_D0','HDMI_TX_D1','HDMI_TX_D2']:
            legs=[]
            for side in ['P','N']:
                net=base+side;m=Channel(cu,pads,net,'m'+side.lower()+'_');c=Channel(carrier,carrier['pads'],net,'c'+side.lower()+'_',True)
                path=m.main_path('U1','J2');cpath=c.main_path('Module1','J22')
                assert m.pad_names['J2']==str(int(c.pad_names['Module1'])-100),('carrier pin mismatch',net)
                models[(case,net)]=(m,c,path,cpath)
                checks.append({'case':case,'net':net,'module':path,'carrier':cpath,'carrier_pin':c.pad_names['Module1']})
    # Preserve any effective path change caused by a wide pad touching more than
    # one point of its own net. Frozen trace objects do not imply identical fields.
    (OUT/'topology-checks.json').write_text(json.dumps(checks,indent=2)+'\n')
    return models

