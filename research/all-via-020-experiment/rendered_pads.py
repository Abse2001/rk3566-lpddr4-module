"""Extract actual rendered SMD pad bounds and logical nets for readback checks."""
import math


def read_rendered_pads(data):
    source = {x['source_component_id']: x['name'] for x in data if x['type'] == 'source_component'}
    components = {x['pcb_component_id']: source[x['source_component_id']] for x in data if x['type'] == 'pcb_component' and x['source_component_id'] in source}
    ports = {x['pcb_port_id']: x for x in data if x['type'] == 'pcb_port'}
    nets = {x['source_net_id']: x['name'] for x in data if x['type'] == 'source_net'}
    port_nets = {}
    for trace in data:
        if trace['type'] != 'source_trace' or not trace.get('connected_source_net_ids'):
            continue
        ns = {nets[n] for n in trace['connected_source_net_ids']}
        assert len(ns) == 1, trace
        net = next(iter(ns))
        for port in trace.get('connected_source_port_ids', []):
            assert port not in port_nets or port_nets[port] == net
            port_nets[port] = net
    pads = []
    for pad in data:
        if pad['type'] != 'pcb_smtpad':
            continue
        shape = pad['shape']
        assert shape in ['circle', 'rect', 'rotated_rect', 'pill', 'rotated_pill'], shape
        width = height = 2 * pad['radius'] if shape == 'circle' else 0
        if shape != 'circle':
            width, height = pad['width'], pad['height']
            angle = pad.get('ccw_rotation', 0) if shape.startswith('rotated_') else 0
            assert abs(angle / 90 - round(angle / 90)) < 1e-6, angle
            if round(angle) % 180 == 90:
                width, height = height, width
        port = ports.get(pad.get('pcb_port_id'), {})
        pads.append(dict(ref=components[pad['pcb_component_id']], names=pad.get('port_hints', []),
                         net=port_nets.get(port.get('source_port_id')), layer=pad['layer'],
                         shape='circle' if shape == 'circle' else 'rect', w=width, h=height,
                         x=pad['x'] + 16.5, y=pad['y'] - 24,
                         rendered_shape={k: pad[k] for k in ['shape', 'width', 'height', 'radius', 'ccw_rotation'] if k in pad}))
    return pads


def verify_pad_correspondence(expected, actual, tolerance=.000075):
    # Saved probe centres are rounded to 4 decimals: radial quantization <=71 nm.
    assert len(expected) == len(actual), (len(expected), len(actual))
    used = set()
    max_position = max_size = 0.
    for pad in expected:
        candidates = [(math.hypot(p['x']-pad['x'], p['y']-pad['y']), i, p) for i, p in enumerate(actual)
                      if i not in used and all(p[k] == pad[k] for k in ['ref', 'net', 'layer', 'shape'])]
        assert candidates, ('missing rendered pad', pad)
        distance, index, match = min(candidates, key=lambda x: x[0])
        size_error = max(abs(pad[k]-match[k]) for k in ['w', 'h'])
        assert distance <= tolerance and size_error <= tolerance, ('rendered pad differs', pad, match, distance, size_error)
        max_position = max(max_position, distance)
        max_size = max(max_size, size_error)
        used.add(index)
    return dict(pads=len(actual), max_position_error_mm=max_position, max_size_error_mm=max_size,
                tolerance_mm=tolerance, scope='Actual rendered SMD pad bounding boxes and nets; pill bounds are conservative rectangular DRC envelopes')
