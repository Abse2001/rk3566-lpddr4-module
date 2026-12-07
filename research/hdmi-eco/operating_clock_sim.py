"""Periodic clock cases, separate from over-rate PRBS edge-stress cases."""
import json
from hdmi_frequency_sweep import task,build_models,OUT
def run():
    models=build_models();rows=[]
    for rate in [300,680,1200]:
        for case in ['baseline','updated']:
            for name in (['nominal'] if case=='baseline' else ['nominal','high_loading']):
                co={'name':'clock_'+name,'C':[.25,.25],'Lg':1,'pattern':'clock','sps':512}
                if name=='high_loading':co.update(C=[.32,.32],Lg=2,receiver_C=1,via_cap=.45,pad_C=.08,connector_L=1,connector_C=.4,delay_scale=1.05,loss_scale=1.5,tan_delta=.025)
                result=task((case,'HDMI_TX_CLK',rate,co),models);rows.append(result)
                print(rate,case,name,result['eye_height_mV'],flush=True)
    (OUT/'operating-clock-results.json').write_text(json.dumps({'classification':'generic periodic clock screening, not HDMI compliance','rates':'300/680/1200 Mb/s alternating patterns correspond to 150/340/600 MHz clock waveforms. The 600 MHz case is an extra stress case; actual above-3.4Gb/s HDMI clock ratio is negotiated by firmware.','results':rows},indent=2)+'\n')
if __name__=='__main__':run()
