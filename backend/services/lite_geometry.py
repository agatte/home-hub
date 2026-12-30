"""Geometry accepted by the owner's Lite editor, in integer millimetres."""

import re


def _turn(a, b, c):
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def _intersects(a, b, c, d):
    for axis in (0, 1):
        if (max(a[axis], b[axis]) < min(c[axis], d[axis])
                or max(c[axis], d[axis]) < min(a[axis], b[axis])):
            return False
    return _turn(a, b, c) * _turn(a, b, d) <= 0 and _turn(c, d, a) * _turn(c, d, b) <= 0


def valid_polygon(points):
    if type(points) is not list or not 3 <= len(points) <= 20:
        return False
    for point in points:
        if (type(point) is not list or len(point) != 2
                or not all(type(n) is int for n in point)
                or not -6000 <= point[0] <= 6000 or not 0 <= point[1] <= 6000):
            return False
    if len(set(map(tuple, points))) != len(points):
        return False
    edges = list(zip(points, points[1:] + points[:1]))
    if not sum(x * b - y * a for (x, y), (a, b) in edges):
        return False
    # With distinct vertices, doubling back also touches a non-adjacent edge.
    for i, (a, b) in enumerate(edges):
        for j in range(i + 2, len(edges)):
            if i == 0 and j == len(edges) - 1:
                continue
            if _intersects(a, b, *edges[j]):
                return False
    return True


def decode_polygon(value):
    if value == "":
        return []
    if not isinstance(value, str) or len(value) > 255:
        return None
    parts = value.removesuffix(";").split(";")
    if not all(re.fullmatch(r"-?[0-9]{1,6}:[0-9]{1,6}", part) for part in parts):
        return None
    points = [list(map(int, part.split(":"))) for part in parts]
    return points if valid_polygon(points) else None
