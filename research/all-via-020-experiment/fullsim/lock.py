"""Board lock: SHA-256 of every input the simulation reads.

  python3 lock.py write <name> <copper.json> <pads.json>   -> locks/<name>.json
  python3 lock.py check <name>                             -> exit 1 if any file changed
The simulation refuses to run on a board whose lock does not match.
"""
import hashlib, json, os, sys, time
D = os.path.dirname(os.path.abspath(__file__))
CARRIER = os.path.normpath(os.path.join(D, '../../hdmi-eco/validation/carrier-hdmi.json'))

def sha(p): return hashlib.sha256(open(p, 'rb').read()).hexdigest()

def write(name, copper, pads):
    files = {'copper': os.path.abspath(copper), 'pads': os.path.abspath(pads), 'carrier_hdmi': CARRIER}
    # paths are stored relative to this folder so the lock works in any clone
    lock = {'name': name, 'locked_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
            'files': {k: {'path': os.path.relpath(v, D), 'sha256': sha(v)} for k, v in files.items()}}
    os.makedirs(os.path.join(D, 'locks'), exist_ok=True)
    json.dump(lock, open(os.path.join(D, 'locks', name + '.json'), 'w'), indent=1)
    return lock

def check(name):
    lock = json.load(open(os.path.join(D, 'locks', name + '.json')))
    for f in lock['files'].values():  # resolve to absolute paths for the caller
        f['path'] = os.path.normpath(os.path.join(D, f['path']))
    bad = [k for k, f in lock['files'].items() if not os.path.exists(f['path']) or sha(f['path']) != f['sha256']]
    if bad: raise SystemExit(f'LOCK BROKEN for {name}: {bad} changed since {lock["locked_utc"]}')
    return lock

if __name__ == '__main__':
    if sys.argv[1] == 'write': print(json.dumps(write(*sys.argv[2:5]), indent=1))
    else: check(sys.argv[2]); print('lock OK', sys.argv[2])
