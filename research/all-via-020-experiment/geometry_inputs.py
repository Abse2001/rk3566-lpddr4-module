"""Materialize local passive-placement experiments without changing saved inputs.

Offsets are rigid translations from the original placement, never independent
pad edits. Board packages receive ordinary placement.json coordinates; research
metadata and this helper are not required in the fabricated circuit package.
"""
from pathlib import Path
import copy
import json
import math


def component_moves(copper):
    moves = copper.get('_component_moves', {})
    assert isinstance(moves, dict)
    for ref, move in moves.items():
        assert ref.startswith(('C', 'R', 'Y')) and ref[1:].isdigit(), ref
        assert set(move) == {'dx', 'dy'}, (ref, move)
        assert all(isinstance(move[k], (float, int)) and math.isfinite(move[k]) for k in ['dx', 'dy'])
        assert math.hypot(move['dx'], move['dy']) <= .25, (ref, 'local passive translation exceeds 0.25 mm')
    return moves


def apply_pad_moves(pads, copper):
    result = copy.deepcopy(pads)
    moves = component_moves(copper)
    seen = set()
    for pad in result['pads']:
        if pad['ref'] in moves:
            move = moves[pad['ref']]
            pad['x'] += move['dx']
            pad['y'] += move['dy']
            seen.add(pad['ref'])
    assert seen == set(moves), ('unknown component pad references', set(moves) - seen)
    return result


def load_pads(root, copper):
    baseline = Path(__file__).resolve().parent / 'pads-rendered-baseline.json' if copper.get('_use_rendered_pad_baseline') else Path(root) / 'source/design/pads.json'
    return apply_pad_moves(json.loads(baseline.read_text()), copper)


def apply_placement_moves(placement, copper):
    result = copy.deepcopy(placement)
    for ref, move in component_moves(copper).items():
        assert ref in result, ref
        result[ref]['x'] += move['dx']
        result[ref]['y'] += move['dy']
    return result


def translate_via_attachment(copper, via, dx, dy, tolerance=.002):
    """Translate a drill and its rounded coincident trace vertices together.

    Older fixtures retain submicrometre offsets between a wire end and the
    centre of its annulus. Keep those offsets, rather than missing the wire or
    snapping it. Other pad/annulus contacts still require independent DRC.
    """
    old = (via['x'], via['y'])
    affected = []
    for trace in copper['traces']:
        if trace['net'] != via['net']:
            continue
        indices = []
        for index, point in enumerate(trace['pts']):
            if math.hypot(point['x']-old[0], point['y']-old[1]) <= tolerance:
                point['x'] += dx
                point['y'] += dy
                indices.append(index)
        if indices:
            affected.append(dict(original_trace_index=trace.get('_orig_trace_index'), vertices=indices))
    via['x'] += dx
    via['y'] += dy
    return affected
