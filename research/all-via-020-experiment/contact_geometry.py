"""Conservative convex via-to-pad overlap constraints (relative to pad centre)."""
import math

def contact_halfplanes(pad, radius, sides=16):
    """Inscribed approximation of pad expanded by the retained annulus radius.

    Returns nx, ny, bound for nx*dx+ny*dy <= bound. A rectangular
    pad needs rounded corners; expanding its bounding box admits disconnection.
    """
    rr = radius * math.cos(math.pi / sides)
    for i in range(sides):
        a = 2 * math.pi * i / sides
        nx, ny = math.cos(a), math.sin(a)
        if pad['shape'] == 'circle':
            bound = (radius + pad['w'] / 2) * math.cos(math.pi / sides)
        else:
            bound = abs(nx) * pad['w'] / 2 + abs(ny) * pad['h'] / 2 + rr
        yield nx, ny, bound
