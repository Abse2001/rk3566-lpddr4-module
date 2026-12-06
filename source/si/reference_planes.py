"""Reference selection shared by stackup-aware geometry screening."""

def nearest_reference_layer(signal_layer, depths, available_layers):
    candidates = [layer for layer in available_layers if layer != signal_layer]
    if not candidates:
        raise ValueError('No reference plane available')
    return min(candidates, key=lambda layer: abs(depths[layer] - depths[signal_layer]))
