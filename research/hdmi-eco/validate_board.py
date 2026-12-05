"""Reproducible computational validation; hardware signoff deliberately fails closed."""
import argparse,subprocess,sys,os,json,time
from pathlib import Path
from verify_validation_inputs import verify
R=Path(__file__).resolve().parents[2];P=R/'research/hdmi-eco';O=P/'validation'
def run():
    a=argparse.ArgumentParser();a.add_argument('--carrier-archive',required=True,help='Official CM4IO KiCad ZIP');a.add_argument('--rerun-fdtd',action='store_true',help='Rerun unchanged generic openEMS cases with the separately installed bindings');a.add_argument('--report-only',action='store_true',help='Summarize existing results after verifying frozen source inputs');args=a.parse_args()
    verify();runs=[]
    def command(name,argv,env=None,accept=(0,)):
        t=time.monotonic()
        with (O/(name+'.log')).open('w') as f:q=subprocess.run(argv,cwd=R,env=dict(os.environ,**(env or {})),stdout=f,stderr=subprocess.STDOUT)
        runs.append({'name':name,'command':argv,'exit_code':q.returncode,'seconds':time.monotonic()-t})
        assert q.returncode in accept,(name,q.returncode,'inspect log')
    py=sys.executable
    if not args.report_only:
        command('prepare-model-inputs',[py,str(P/'prepare_si.py')])
        command('ddr-timing',[py,'source/route/ddr_timing.py',str(P/'si/ddr-board-precision.json')])
        baseline=json.loads((P/'si/baseline-copper.json').read_text())
        fixed={k:[v for v in baseline[k] if v['net'].startswith('DDR_')] for k in ['traces','vias']}
        (R/'source/route/fixed.json').write_text(json.dumps(fixed)+'\n')
        command('carrier-extraction',[py,str(P/'carrier_extract.py'),args.carrier_archive])
        command('board-static',[py,str(P/'board_validation_checks.py'),args.carrier_archive])
        command('frozen-route-check',[py,str(P/'verify_eco.py')])
        command('native-rerun',[py,str(P/'run_si.py')])
        command('native-board-check',[py,'source/check.py'],{'COPPER':str(P/'si/updated-copper.json'),'PLANES':str(P/'si/updated-planes.json')},accept=(0,1))
        command('all-ddr',[py,str(P/'ddr_all_nets.py')])
        command('hdmi-frequency',[py,str(P/'hdmi_frequency_sweep.py')])
        command('operating-clock',[py,str(P/'operating_clock_sim.py')])
        command('simulator-validation',[py,str(P/'validate_simulator.py')])
        if args.rerun_fdtd:
            import shutil
            for case in ['via','ms','sl']:
                command('openems-'+case,[os.environ.get('OPENEMS_PYTHON',py),'source/si/via_openems.py'],{'CASE':case})
                for suffix in ['json','s2p']:shutil.copyfile(R/'source/si/out'/f'{case}.{suffix}',O/f'openems-{case}.{suffix}')
        (O/'validation-runs.json').write_text(json.dumps(runs,indent=2)+'\n')
    command('summary',[py,str(P/'validation_summary.py')],accept=(2,))
    print('Computational checks complete. Full hardware signoff is BLOCKED; see validation/REPORT.md.')
    return 2
if __name__=='__main__':sys.exit(run())
