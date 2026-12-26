"""Geometry shared by the precision tools and plan exporters."""
import math


def midpoint(a, b):
    return ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)


def distance_label(a, b):
    feet, inches = divmod(round(math.dist(a, b) * 12), 12)
    return f"{feet}′ {inches}″"


def dimension_lines(a, b, tick):
    length = math.dist(a, b)
    yield a, b
    if length:
        dx = (b[1] - a[1]) * tick / length
        dy = (a[0] - b[0]) * tick / length
        for x, y in (a, b):
            yield (x - dx, y - dy), (x + dx, y + dy)


def intersection(a, b, c, d):
    rx, ry = b[0] - a[0], b[1] - a[1]
    sx, sy = d[0] - c[0], d[1] - c[1]
    cross = rx * sy - ry * sx
    if abs(cross) <= 1e-10:
        return None
    qx, qy = c[0] - a[0], c[1] - a[1]
    t = (qx * sy - qy * sx) / cross
    u = (qx * ry - qy * rx) / cross
    if 0 <= t <= 1 and 0 <= u <= 1:
        return a[0] + t * rx, a[1] + t * ry
    return None


def nearby_snap(point, radius, anchors, edges):
    """Prefer intersections and endpoints over midpoints and centers on ties."""
    x, y = point
    nearby = []
    for a, b in edges:
        if (min(a[0], b[0]) - radius <= x <= max(a[0], b[0]) + radius
                and min(a[1], b[1]) - radius <= y <= max(a[1], b[1]) + radius):
            nearby.append((a, b))
    candidates = list(anchors)
    for i, (a, b) in enumerate(nearby):
        candidates.extend(((a, 'Endpoint'), (b, 'Endpoint'), (midpoint(a, b), 'Midpoint')))
        for c, d in nearby[:i]:
            crossing = intersection(a, b, c, d)
            if crossing is not None:
                candidates.append((crossing, 'Intersection'))
    priority = {'Intersection': 0, 'Endpoint': 1, 'Midpoint': 2, 'Center': 3, 'Edge': 4}
    best = min(candidates, key=lambda item: (math.dist(point, item[0]), priority[item[1]]),
               default=None)
    return best if best and math.dist(point, best[0]) <= radius else None
