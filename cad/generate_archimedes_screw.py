#!/usr/bin/env python3
"""Generate deterministic binary STL files for ArchimedesScrewLab.

Pure Python standard library only; all dimensions are millimetres.  The screw
is authored as a continuous radially star-shaped helical body around the print
Z axis.  The trough and tilt stand use exact prismatic profiles.  Bearing and
trough curved voids use compensated polygon radii so chord midpoints never
reduce the nominal clearance.
"""

import hashlib
import json
import math
import struct
from pathlib import Path

try:
    import helical_math as hm
except ModuleNotFoundError:  # allow direct module loading in the unittest harness
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import helical_math as hm

ROOT = Path(__file__).resolve().parent
TAU = math.tau if hasattr(math, 'tau') else math.pi * 2.0
EPS = 1.0e-11

# ---------------------------------------------------------------------------
# Canonical dimensions
# ---------------------------------------------------------------------------

PITCH_MM = hm.PITCH_MM
SCREW_OUTER_RADIUS_MM = hm.R_OUTER_MM
SCREW_HUB_RADIUS_MM = hm.R_HUB_MM
FLIGHT_AXIAL_THICKNESS_MM = hm.FLIGHT_AXIAL_THICKNESS_MM
FLIGHT_START_MM = 16.0
FLIGHT_LENGTH_MM = hm.FLIGHT_LENGTH_MM
FLIGHT_END_MM = FLIGHT_START_MM + FLIGHT_LENGTH_MM  # 128 mm
FLIGHT_END_BLEND_MM = 2.0
FLIGHT_TAPER_START_MM = 10.5
FLIGHT_FULL_START_MM = 34.5
FLIGHT_UNDERSIDE_WIDTH_DEG = 126.0
FLIGHT_UNDERSIDE_WIDTH_RAD = math.radians(FLIGHT_UNDERSIDE_WIDTH_DEG)
SCREW_TOTAL_HEIGHT_MM = 160.0
SHAFT_RADIUS_MM = SCREW_HUB_RADIUS_MM

# The scalloped coaxial thumb-crank knob uses a long printable conical runout.
KNOB_BLEND_START_MM = 136.0
KNOB_FULL_START_MM = 150.0
KNOB_END_MM = SCREW_TOTAL_HEIGHT_MM
KNOB_BASE_RADIUS_MM = 16.5
KNOB_SCALLOP_AMPLITUDE_MM = 1.0
KNOB_SCALLOPS = 12

# Trough and journal-bearing dimensions.
TROUGH_LENGTH_MM = 132.0
TROUGH_INNER_RADIUS_MM = hm.TROUGH_INNER_RADIUS_MM  # 16.6 mm
TROUGH_WALL_MM = 3.2
TROUGH_CENTER_Z_MM = TROUGH_INNER_RADIUS_MM + TROUGH_WALL_MM  # flat-bed bottom wall
TROUGH_TOP_LIP_MM = 4.0
TROUGH_OUTER_HALF_WIDTH_MM = TROUGH_INNER_RADIUS_MM + TROUGH_WALL_MM
TROUGH_OUTER_HEIGHT_MM = TROUGH_CENTER_Z_MM + TROUGH_TOP_LIP_MM
BEARING_THICKNESS_MM = 6.0
BEARING_REAR_START_MM = TROUGH_LENGTH_MM - BEARING_THICKNESS_MM
BEARING_BLOCK_HALF_WIDTH_MM = 23.0
BEARING_BLOCK_HEIGHT_MM = 29.0
BEARING_SADDLE_RADIUS_MM = SHAFT_RADIUS_MM + 0.50
BEARING_RADIAL_CLEARANCE_MM = BEARING_SADDLE_RADIUS_MM - SHAFT_RADIUS_MM
SCREW_TROUGH_RADIAL_CLEARANCE_MM = TROUGH_INNER_RADIUS_MM - SCREW_OUTER_RADIUS_MM
SCREW_ASSEMBLY_OFFSET_MM = 4.0  # screw coordinate s = trough x + this offset
ARC_SEGMENTS_PER_HALF_TURN = 96

if FLIGHT_TAPER_START_MM < SCREW_ASSEMBLY_OFFSET_MM + BEARING_THICKNESS_MM + hm.MIN_FDM_CLEARANCE_MM - EPS:
    raise ValueError('the helical leading taper must stay clear of the front journal')
if FLIGHT_FULL_START_MM <= FLIGHT_TAPER_START_MM:
    raise ValueError('the helical leading taper must end after it starts')

# Indexed tilt stand.  The notch floor positions are exact rigid-body centers:
# x = x0 + span*cos(beta), z = z0 + span*sin(beta), where span is the distance
# between the trough bearing-center planes along the screw axis.
STAND_BASE_LENGTH_MM = 150.0
STAND_BASE_WIDTH_MM = 64.0
STAND_BASE_THICKNESS_MM = 4.0
STAND_POST_DEPTH_MM = 50.0
STAND_POST_WIDTH_MM = 12.4
STAND_HIGH_POST_WIDTH_MM = 18.0
STAND_GROOVE_WIDTH_MM = BEARING_THICKNESS_MM + 0.8
STAND_GROOVE_DEPTH_MM = 5.0
STAND_POST_BOTTOM_Z_MM = 3.2
STAND_LOW_NOTCH_X_MM = 16.0
STAND_LOW_NOTCH_Z_MM = 24.0
STAND_BEARING_SPAN_MM = TROUGH_LENGTH_MM - BEARING_THICKNESS_MM  # 126 mm
STAND_INDEXED_ANGLES_DEG = (20.0, 45.0, 60.0)
STAND_HIGH_BRACE_BOTTOM_Z_MM = STAND_POST_BOTTOM_Z_MM
STAND_HIGH_BRACE_TOP_Z_MM = 20.0
STAND_HIGH_BRACE_PAD_MM = 2.0

# Meshing density.
SCREW_THETA_SEGMENTS = 192
SCREW_Z_STEP_MM = 0.5

PART_SPECS = {
    'screw': {
        'filename': 'archimedes_screw_auger.stl',
        'header': 'ArchimedesScrewLab helical auger screw hub shaft crank knob mm',
    },
    'trough': {
        'filename': 'archimedes_inspection_trough.stl',
        'header': 'ArchimedesScrewLab semicircular inspection trough journal bearings mm',
    },
    'stand': {
        'filename': 'archimedes_tilt_stand.stl',
        'header': 'ArchimedesScrewLab indexed 20 45 60 degree tilt stand mm',
    },
}

# ---------------------------------------------------------------------------
# Vector, polygon, and mesh utilities
# ---------------------------------------------------------------------------


def sub3(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def cross3(a, b):
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def normal_for(a, b, c):
    n = cross3(sub3(b, a), sub3(c, a))
    length = math.sqrt(n[0] * n[0] + n[1] * n[1] + n[2] * n[2])
    if length <= EPS:
        raise ValueError('zero-length triangle normal')
    return (n[0] / length, n[1] / length, n[2] / length)


def add_triangle(triangles, a, b, c):
    normal_for(a, b, c)
    triangles.append((a, b, c))


def signed_area2(points):
    total = 0.0
    for index, point in enumerate(points):
        following = points[(index + 1) % len(points)]
        total += point[0] * following[1] - following[0] * point[1]
    return total * 0.5


def normalize_loop(points):
    cleaned = []
    for point in points:
        if not cleaned or math.hypot(point[0] - cleaned[-1][0], point[1] - cleaned[-1][1]) > EPS:
            cleaned.append((float(point[0]), float(point[1])))
    while len(cleaned) > 1 and math.hypot(cleaned[0][0] - cleaned[-1][0], cleaned[0][1] - cleaned[-1][1]) <= EPS:
        cleaned.pop()
    if len(cleaned) < 3:
        raise ValueError('profile loop has fewer than three distinct vertices')
    if signed_area2(cleaned) < 0.0:
        cleaned.reverse()
    if signed_area2(cleaned) <= EPS:
        raise ValueError('profile loop has zero or negative area after normalization')
    return cleaned


def cross2(o, a, b):
    return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])


def point_in_triangle2(p, a, b, c):
    c1 = cross2(a, b, p)
    c2 = cross2(b, c, p)
    c3 = cross2(c, a, p)
    return c1 >= -EPS and c2 >= -EPS and c3 >= -EPS


def triangulate_simple_polygon(loop):
    """Deterministically ear-clip a simple CCW polygon.

    The generated profiles are modest (hundreds of vertices), non-intersecting,
    and contain no holes.  Area and index conservation are checked exactly in
    floating point with tight tolerances.
    """
    points = normalize_loop(loop)
    indices = list(range(len(points)))
    triangles = []

    def point(index):
        return points[index]

    guard = 0
    while len(indices) > 3:
        guard += 1
        if guard > len(points) * len(points):
            raise ValueError('ear clipping failed to converge')
        clipped = False
        for position in range(len(indices)):
            previous = indices[(position - 1) % len(indices)]
            current = indices[position]
            following = indices[(position + 1) % len(indices)]
            a = point(previous)
            b = point(current)
            c = point(following)
            if cross2(a, b, c) <= EPS:
                continue
            contains = False
            for other in indices:
                if other in (previous, current, following):
                    continue
                if point_in_triangle2(point(other), a, b, c):
                    contains = True
                    break
            if contains:
                continue
            triangles.append((previous, current, following))
            del indices[position]
            clipped = True
            break
        if not clipped:
            # Collinear vertices can prevent a local ear.  Remove exact collinear
            # vertices once, then retry; the profiles never require a second pass.
            removed = False
            for position in range(len(indices)):
                previous = indices[(position - 1) % len(indices)]
                current = indices[position]
                following = indices[(position + 1) % len(indices)]
                if abs(cross2(point(previous), point(current), point(following))) <= EPS:
                    del indices[position]
                    removed = True
                    break
            if not removed:
                raise ValueError('no valid ear found in simple polygon')
    if len(indices) == 3:
        triangles.append((indices[0], indices[1], indices[2]))

    expected_area = signed_area2(points)
    emitted_area = 0.0
    for tri in triangles:
        emitted_area += signed_area2([points[tri[0]], points[tri[1]], points[tri[2]]])
    if abs(emitted_area - expected_area) > max(1.0e-8, abs(expected_area) * 1.0e-10):
        raise ValueError('polygon triangulation area mismatch %.12f != %.12f' % (emitted_area, expected_area))
    return points, triangles


def mesh_volume(triangles):
    volume = 0.0
    for a, b, c in triangles:
        volume += (
            a[0] * (b[1] * c[2] - b[2] * c[1])
            - a[1] * (b[0] * c[2] - b[2] * c[0])
            + a[2] * (b[0] * c[1] - b[1] * c[0])
        ) / 6.0
    return volume


def reverse_mesh(triangles):
    return [(a, c, b) for a, b, c in triangles]


def orient_positive(triangles, label):
    volume = mesh_volume(triangles)
    if abs(volume) <= EPS:
        raise ValueError(label + ' has near-zero signed volume')
    if volume < 0.0:
        triangles = reverse_mesh(triangles)
        volume = -volume
    return triangles, volume


def quantized(point):
    return tuple(round(component, 9) for component in point)


def validate_closed_directed_mesh(triangles, label):
    edges = {}
    directed = {}
    degenerate = 0
    for triangle in triangles:
        if len(set(quantized(v) for v in triangle)) != 3:
            degenerate += 1
        for index in range(3):
            a = quantized(triangle[index])
            b = quantized(triangle[(index + 1) % 3])
            key = tuple(sorted((a, b)))
            edges[key] = edges.get(key, 0) + 1
            directed[(a, b)] = directed.get((a, b), 0) + 1
    bad_edges = [edge for edge, count in edges.items() if count != 2]
    bad_directed = []
    for (a, b), count in directed.items():
        if count != 1 or directed.get((b, a), 0) != 1:
            bad_directed.append((a, b, count, directed.get((b, a), 0)))
    if degenerate or bad_edges or bad_directed:
        raise AssertionError(
            '%s mesh validation failed: degenerate=%d bad_edges=%d bad_directed=%d'
            % (label, degenerate, len(bad_edges), len(bad_directed))
        )
    return {
        'undirected_edges': len(edges),
        'degenerate_triangles': degenerate,
    }


def vertex_connected_shells(triangles):
    vertex_to_triangles = {}
    for index, triangle in enumerate(triangles):
        for vertex in triangle:
            vertex_to_triangles.setdefault(quantized(vertex), set()).add(index)
    seen = set()
    shell_sizes = []
    for start in range(len(triangles)):
        if start in seen:
            continue
        stack = [start]
        seen.add(start)
        size = 0
        while stack:
            current = stack.pop()
            size += 1
            for vertex in triangles[current]:
                for neighbor in vertex_to_triangles[quantized(vertex)]:
                    if neighbor not in seen:
                        seen.add(neighbor)
                        stack.append(neighbor)
        shell_sizes.append(size)
    return sorted(shell_sizes, reverse=True)


def bounding_box(triangles):
    xs = []
    ys = []
    zs = []
    for triangle in triangles:
        for vertex in triangle:
            xs.append(vertex[0])
            ys.append(vertex[1])
            zs.append(vertex[2])
    return {
        'x_mm': [min(xs), max(xs)],
        'y_mm': [min(ys), max(ys)],
        'z_mm': [min(zs), max(zs)],
        'xy_size_mm': [max(xs) - min(xs), max(ys) - min(ys)],
        'z_height_mm': max(zs) - min(zs),
    }

# ---------------------------------------------------------------------------
# Prismatic mesh builders
# ---------------------------------------------------------------------------


def extrude_yz_profile(profile_yz, x0, x1, label):
    """Extrude a simple yz-plane profile along X."""
    points, tris = triangulate_simple_polygon(profile_yz)
    triangles = []

    def p3(point, x):
        return (x, point[0], point[1])

    for ia, ib, ic in tris:
        # Positive yz orientation has normal +X.
        add_triangle(triangles, p3(points[ia], x1), p3(points[ib], x1), p3(points[ic], x1))
        add_triangle(triangles, p3(points[ia], x0), p3(points[ic], x0), p3(points[ib], x0))

    count = len(points)
    for index in range(count):
        following = (index + 1) % count
        a0 = p3(points[index], x0)
        a1 = p3(points[following], x0)
        b0 = p3(points[index], x1)
        b1 = p3(points[following], x1)
        add_triangle(triangles, a0, a1, b1)
        add_triangle(triangles, a0, b1, b0)
    return orient_positive(triangles, label)[0]


def extrude_xz_profile(profile_xz, y0, y1, label):
    """Extrude a simple xz-plane profile along Y."""
    points, tris = triangulate_simple_polygon(profile_xz)
    triangles = []

    def p3(point, y):
        return (point[0], y, point[1])

    for ia, ib, ic in tris:
        # Positive xz orientation has normal -Y.
        add_triangle(triangles, p3(points[ia], y0), p3(points[ib], y0), p3(points[ic], y0))
        add_triangle(triangles, p3(points[ia], y1), p3(points[ic], y1), p3(points[ib], y1))

    count = len(points)
    for index in range(count):
        following = (index + 1) % count
        a0 = p3(points[index], y0)
        a1 = p3(points[following], y0)
        b0 = p3(points[index], y1)
        b1 = p3(points[following], y1)
        add_triangle(triangles, a0, b1, a1)
        add_triangle(triangles, a0, b0, b1)
    return orient_positive(triangles, label)[0]


def box_mesh(xmin, xmax, ymin, ymax, zmin, zmax, label):
    v = [
        (xmin, ymin, zmin), (xmax, ymin, zmin), (xmax, ymax, zmin), (xmin, ymax, zmin),
        (xmin, ymin, zmax), (xmax, ymin, zmax), (xmax, ymax, zmax), (xmin, ymax, zmax),
    ]
    faces = [
        (0, 1, 2), (0, 2, 3),
        (4, 6, 5), (4, 7, 6),
        (0, 4, 5), (0, 5, 1),
        (1, 5, 6), (1, 6, 2),
        (2, 6, 7), (2, 7, 3),
        (3, 7, 4), (3, 4, 0),
    ]
    triangles = []
    for ia, ib, ic in faces:
        add_triangle(triangles, v[ia], v[ib], v[ic])
    return orient_positive(triangles, label)[0]


def merge_axis_coordinates(values, tolerance=1.0e-9):
    merged = []
    for value in sorted(float(component) for component in values):
        if not merged or abs(value - merged[-1]) > tolerance:
            merged.append(value)
    return merged


def rectilinear_union_mesh(x_values, y_values, z_values, contains, label):
    """Build the exact exterior of a union of axis-aligned rectilinear solids."""
    xs = merge_axis_coordinates(x_values)
    ys = merge_axis_coordinates(y_values)
    zs = merge_axis_coordinates(z_values)
    if len(xs) < 2 or len(ys) < 2 or len(zs) < 2:
        raise ValueError(label + ' needs at least two planes on every axis')

    solid_cells = set()
    for ix in range(len(xs) - 1):
        x_center = (xs[ix] + xs[ix + 1]) * 0.5
        for iy in range(len(ys) - 1):
            y_center = (ys[iy] + ys[iy + 1]) * 0.5
            for iz in range(len(zs) - 1):
                z_center = (zs[iz] + zs[iz + 1]) * 0.5
                if contains(x_center, y_center, z_center):
                    solid_cells.add((ix, iy, iz))
    if not solid_cells:
        raise ValueError(label + ' contains no solid cells')

    triangles = []

    def emit_quad(points):
        add_triangle(triangles, points[0], points[1], points[2])
        add_triangle(triangles, points[0], points[2], points[3])

    for ix, iy, iz in sorted(solid_cells):
        x0 = xs[ix]
        x1 = xs[ix + 1]
        y0 = ys[iy]
        y1 = ys[iy + 1]
        z0 = zs[iz]
        z1 = zs[iz + 1]
        if (ix - 1, iy, iz) not in solid_cells:
            emit_quad([(x0, y0, z0), (x0, y0, z1), (x0, y1, z1), (x0, y1, z0)])
        if (ix + 1, iy, iz) not in solid_cells:
            emit_quad([(x1, y0, z0), (x1, y1, z0), (x1, y1, z1), (x1, y0, z1)])
        if (ix, iy - 1, iz) not in solid_cells:
            emit_quad([(x0, y0, z0), (x1, y0, z0), (x1, y0, z1), (x0, y0, z1)])
        if (ix, iy + 1, iz) not in solid_cells:
            emit_quad([(x0, y1, z0), (x0, y1, z1), (x1, y1, z1), (x1, y1, z0)])
        if (ix, iy, iz - 1) not in solid_cells:
            emit_quad([(x0, y0, z0), (x0, y1, z0), (x1, y1, z0), (x1, y0, z0)])
        if (ix, iy, iz + 1) not in solid_cells:
            emit_quad([(x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)])

    return orient_positive(triangles, label)[0]

# ---------------------------------------------------------------------------
# Screw radial helicoid mesh
# ---------------------------------------------------------------------------


def clamp01(value):
    return min(1.0, max(0.0, value))


def smoothstep01(value):
    x = clamp01(value)
    return x * x * (3.0 - 2.0 * x)


def blade_axial_envelope(z):
    if z <= FLIGHT_TAPER_START_MM or z >= FLIGHT_END_MM:
        return 0.0
    rise = clamp01((z - FLIGHT_TAPER_START_MM) / (FLIGHT_FULL_START_MM - FLIGHT_TAPER_START_MM))
    fall = smoothstep01((FLIGHT_END_MM - z) / FLIGHT_END_BLEND_MM)
    return min(rise, fall)


def z_ramp_plateau(z, start, full_start):
    if z <= start:
        return 0.0
    if z >= full_start:
        return 1.0
    # A linear ramp is intentional: it gives the knob underside a constant
    # printable cone angle instead of smoothstep's unsupported horizontal tangent.
    return clamp01((z - start) / (full_start - start))


def wrap_pi(angle):
    return (angle + math.pi) % TAU - math.pi


def angular_helical_profile(delta, half_width, edge_width):
    plateau = max(0.0, half_width - edge_width)
    if delta < 0.0:
        a = -delta
        if a >= half_width:
            return 0.0
        if a <= plateau:
            return 1.0
        return smoothstep01((half_width - a) / edge_width)
    if delta <= plateau:
        return 1.0
    fillet_end = plateau + FLIGHT_UNDERSIDE_WIDTH_RAD
    if delta >= fillet_end:
        return 0.0
    return 1.0 - (delta - plateau) / FLIGHT_UNDERSIDE_WIDTH_RAD


def screw_boundary_radius(theta, z):
    """Continuous radial boundary r(theta,z) of shaft + helical flight + knob."""
    radius = SHAFT_RADIUS_MM

    # Helical blade.  Its nominal angular full-width corresponds exactly to the
    # axial pitch thickness t: delta_theta = 2*pi*t/pitch.  The positive-delta
    # flank is a long trapezoidal underside fillet; the opposite flank stays narrow.
    z_envelope = blade_axial_envelope(z)
    if z_envelope > 0.0:
        phase = TAU * (z - FLIGHT_START_MM) / PITCH_MM
        half_width = math.pi * FLIGHT_AXIAL_THICKNESS_MM / PITCH_MM
        edge_width = half_width * 0.24
        profile = angular_helical_profile(wrap_pi(theta - phase), half_width, edge_width)
        if profile > 0.0:
            blade_radius = SCREW_HUB_RADIUS_MM + (SCREW_OUTER_RADIUS_MM - SCREW_HUB_RADIUS_MM) * profile
            radius = max(radius, SHAFT_RADIUS_MM + (blade_radius - SHAFT_RADIUS_MM) * z_envelope)

    # Coaxial scalloped thumb-crank knob.  The long z runout starts below the
    # rear journal plane and reaches full radius only outside the trough.
    knob_envelope = z_ramp_plateau(z, KNOB_BLEND_START_MM, KNOB_FULL_START_MM)
    if knob_envelope > 0.0:
        scalloped = KNOB_BASE_RADIUS_MM + KNOB_SCALLOP_AMPLITUDE_MM * math.cos(KNOB_SCALLOPS * theta)
        radius = max(radius, SHAFT_RADIUS_MM + (scalloped - SHAFT_RADIUS_MM) * knob_envelope)

    return radius


def generate_screw_mesh():
    z_values = []
    steps = int(round(SCREW_TOTAL_HEIGHT_MM / SCREW_Z_STEP_MM))
    for index in range(steps + 1):
        z_values.append(index * SCREW_Z_STEP_MM)
    if abs(z_values[-1] - SCREW_TOTAL_HEIGHT_MM) > EPS:
        z_values.append(SCREW_TOTAL_HEIGHT_MM)

    grid = []
    for z in z_values:
        row = []
        for column in range(SCREW_THETA_SEGMENTS):
            theta = TAU * column / SCREW_THETA_SEGMENTS
            radius = screw_boundary_radius(theta, z)
            row.append((radius * math.cos(theta), radius * math.sin(theta), z))
        grid.append(row)

    triangles = []
    rows = len(grid)
    columns = SCREW_THETA_SEGMENTS
    for row_index in range(rows - 1):
        for column in range(columns):
            following = (column + 1) % columns
            a = grid[row_index][column]
            b = grid[row_index][following]
            c = grid[row_index + 1][following]
            d = grid[row_index + 1][column]
            add_triangle(triangles, a, b, c)
            add_triangle(triangles, a, c, d)

    bottom_center = (0.0, 0.0, z_values[0])
    top_center = (0.0, 0.0, z_values[-1])
    for column in range(columns):
        following = (column + 1) % columns
        # Bottom outward normal is -Z; top outward normal is +Z.
        add_triangle(triangles, bottom_center, grid[0][following], grid[0][column])
        add_triangle(triangles, top_center, grid[-1][column], grid[-1][following])

    return orient_positive(triangles, 'helical screw')[0]

# ---------------------------------------------------------------------------
# Trough and bearing meshes
# ---------------------------------------------------------------------------


def compensated_semicircle_points(center_z, ideal_radius, segments):
    step = math.pi / segments
    polygon_radius = ideal_radius / math.cos(step * 0.5)
    points = []
    for index in range(1, segments + 1):
        angle = -math.pi * index / segments
        points.append((polygon_radius * math.cos(angle), center_z + polygon_radius * math.sin(angle)))
    return polygon_radius, points


def open_half_round_profile(center_z, ideal_inner_radius, wall, outer_top, label):
    """Simple U-shaped yz profile with compensated lower semicircular void."""
    outer_half_width = ideal_inner_radius + wall
    step = math.pi / ARC_SEGMENTS_PER_HALF_TURN
    polygon_radius = ideal_inner_radius / math.cos(step * 0.5)
    _ignored, arc_points = compensated_semicircle_points(
        center_z, ideal_inner_radius, ARC_SEGMENTS_PER_HALF_TURN
    )
    right_endpoint = (polygon_radius, center_z)
    profile = [
        (-outer_half_width, 0.0),
        (outer_half_width, 0.0),
        (outer_half_width, outer_top),
        (polygon_radius, outer_top),
        right_endpoint,
    ]
    profile.extend(arc_points)
    profile.extend([
        (-polygon_radius, outer_top),
        (-outer_half_width, outer_top),
    ])
    area = signed_area2(normalize_loop(profile))
    if area <= 0.0:
        raise AssertionError(label + ' profile orientation normalization failed')
    return profile, polygon_radius


def generate_trough_mesh():
    trough_profile, trough_polygon_radius = open_half_round_profile(
        TROUGH_CENTER_Z_MM,
        TROUGH_INNER_RADIUS_MM,
        TROUGH_WALL_MM,
        TROUGH_OUTER_HEIGHT_MM,
        'inspection trough',
    )
    channel = extrude_yz_profile(trough_profile, 0.0, TROUGH_LENGTH_MM, 'inspection trough channel')

    # Front and rear open journal saddles.  They are open at the top so the
    # assembled screw can be lowered into place despite the larger flight OD.
    bearing_profile, bearing_polygon_radius = open_half_round_profile(
        TROUGH_CENTER_Z_MM,
        BEARING_SADDLE_RADIUS_MM,
        BEARING_BLOCK_HALF_WIDTH_MM - BEARING_SADDLE_RADIUS_MM,
        BEARING_BLOCK_HEIGHT_MM,
        'journal bearing saddle',
    )
    front = extrude_yz_profile(bearing_profile, 0.0, BEARING_THICKNESS_MM, 'front journal bearing')
    rear = extrude_yz_profile(
        bearing_profile,
        BEARING_REAR_START_MM,
        TROUGH_LENGTH_MM,
        'rear journal bearing',
    )
    return channel + front + rear, {
        'trough_polygon_radius_mm': trough_polygon_radius,
        'bearing_polygon_radius_mm': bearing_polygon_radius,
        'shell_labels': ['channel', 'front journal saddle', 'rear journal saddle'],
    }

# ---------------------------------------------------------------------------
# Indexed tilt-stand meshes
# ---------------------------------------------------------------------------


def stand_groove_width_for_angle(angle_deg):
    """Horizontal groove width needed by a tilted 6 mm bearing plate plus clearance."""
    return BEARING_THICKNESS_MM / math.cos(math.radians(angle_deg)) + 0.8


def notch_post_profile(
    x_center,
    notch_floor_z,
    bottom_z=STAND_POST_BOTTOM_Z_MM,
    post_width=STAND_POST_WIDTH_MM,
    groove_width=STAND_GROOVE_WIDTH_MM,
):
    half_width = post_width * 0.5
    half_groove = groove_width * 0.5
    if post_width - groove_width < 2.0 * hm.MIN_STRUCTURAL_WALL_MM:
        raise ValueError('notch post side walls would be thinner than the structural minimum')
    z_top = notch_floor_z + STAND_GROOVE_DEPTH_MM
    x0 = x_center - half_width
    x1 = x_center + half_width
    xl = x_center - half_groove
    xr = x_center + half_groove
    return [
        (x0, bottom_z),
        (x1, bottom_z),
        (x1, z_top),
        (xr, z_top),
        (xr, notch_floor_z),
        (xl, notch_floor_z),
        (xl, z_top),
        (x0, z_top),
    ]


def stand_notch_wall_audit():
    """Return per-notch vertical side-wall thicknesses for the rectangular posts."""
    rows = []
    for row in indexed_notch_positions():
        angle = row['angle_deg']
        is_low_reference = angle == 0.0
        post_width = STAND_POST_WIDTH_MM if is_low_reference else STAND_HIGH_POST_WIDTH_MM
        groove_width = stand_groove_width_for_angle(angle)
        side_wall = (post_width - groove_width) * 0.5
        rows.append({
            'angle_deg': angle,
            'label': row['label'],
            'post_width_mm': post_width,
            'groove_width_mm': groove_width,
            'left_wall_mm': side_wall,
            'right_wall_mm': side_wall,
            'side_wall_at_floor_mm': side_wall,
            'side_wall_at_top_mm': side_wall,
            'minimum_side_wall_mm': side_wall,
        })
    return rows


def high_notch_positions():
    return [row for row in indexed_notch_positions() if row['angle_deg'] in STAND_INDEXED_ANGLES_DEG]


def high_brace_x_bounds():
    half_width = STAND_HIGH_POST_WIDTH_MM * 0.5
    centers = [row['x_mm'] for row in high_notch_positions()]
    return (
        min(centers) - half_width - STAND_HIGH_BRACE_PAD_MM,
        max(centers) + half_width + STAND_HIGH_BRACE_PAD_MM,
    )


def indexed_notch_positions():
    positions = [{
        'label': 'low fixed reference notch',
        'angle_deg': 0.0,
        'x_mm': STAND_LOW_NOTCH_X_MM,
        'z_mm': STAND_LOW_NOTCH_Z_MM,
    }]
    for angle in STAND_INDEXED_ANGLES_DEG:
        radians = math.radians(angle)
        positions.append({
            'label': '%g degree indexed high notch' % angle,
            'angle_deg': angle,
            'x_mm': STAND_LOW_NOTCH_X_MM + STAND_BEARING_SPAN_MM * math.cos(radians),
            'z_mm': STAND_LOW_NOTCH_Z_MM + STAND_BEARING_SPAN_MM * math.sin(radians),
        })
    return positions


def generate_stand_mesh():
    y0 = (STAND_BASE_WIDTH_MM - STAND_POST_DEPTH_MM) * 0.5
    y1 = y0 + STAND_POST_DEPTH_MM
    positions = indexed_notch_positions()
    high_positions = high_notch_positions()
    brace_x0, brace_x1 = high_brace_x_bounds()
    if brace_x0 < 0.0 or brace_x1 > STAND_BASE_LENGTH_MM:
        raise AssertionError('indexed high-post brace does not fit on the stand base')
    lowest_high_notch = min(row['z_mm'] for row in high_positions)
    if STAND_HIGH_BRACE_TOP_Z_MM >= lowest_high_notch:
        raise AssertionError('indexed high-post brace intrudes into a notch volume')

    sorted_high = sorted(high_positions, key=lambda row: row['x_mm'])
    for left, right in zip(sorted_high, sorted_high[1:]):
        clear_gap = right['x_mm'] - left['x_mm'] - STAND_HIGH_POST_WIDTH_MM
        if clear_gap <= 0.0:
            raise AssertionError('indexed high-notch posts overlap one another')

    post_specs = []
    for row in positions:
        is_low_reference = row['angle_deg'] == 0.0
        post_width = STAND_POST_WIDTH_MM if is_low_reference else STAND_HIGH_POST_WIDTH_MM
        groove_width = stand_groove_width_for_angle(row['angle_deg'])
        half_width = post_width * 0.5
        half_groove = groove_width * 0.5
        post_specs.append({
            'x_center': row['x_mm'],
            'floor_z': row['z_mm'],
            'top_z': row['z_mm'] + STAND_GROOVE_DEPTH_MM,
            'x0': row['x_mm'] - half_width,
            'x1': row['x_mm'] + half_width,
            'groove_x0': row['x_mm'] - half_groove,
            'groove_x1': row['x_mm'] + half_groove,
        })

    def contains(x, y, z):
        if 0.0 <= x <= STAND_BASE_LENGTH_MM and 0.0 <= y <= STAND_BASE_WIDTH_MM and 0.0 <= z <= STAND_BASE_THICKNESS_MM:
            return True
        if brace_x0 <= x <= brace_x1 and y0 <= y <= y1 and STAND_HIGH_BRACE_BOTTOM_Z_MM <= z <= STAND_HIGH_BRACE_TOP_Z_MM:
            return True
        if not (y0 <= y <= y1):
            return False
        for post in post_specs:
            if not (post['x0'] <= x <= post['x1'] and STAND_POST_BOTTOM_Z_MM <= z <= post['top_z']):
                continue
            in_notch = (
                post['groove_x0'] <= x <= post['groove_x1']
                and post['floor_z'] <= z <= post['top_z']
            )
            if not in_notch:
                return True
        return False

    x_values = [0.0, STAND_BASE_LENGTH_MM, brace_x0, brace_x1]
    z_values = [
        0.0,
        STAND_BASE_THICKNESS_MM,
        STAND_POST_BOTTOM_Z_MM,
        STAND_HIGH_BRACE_BOTTOM_Z_MM,
        STAND_HIGH_BRACE_TOP_Z_MM,
    ]
    for post in post_specs:
        x_values.extend((post['x0'], post['groove_x0'], post['groove_x1'], post['x1']))
        z_values.extend((post['floor_z'], post['top_z']))
    y_values = [0.0, STAND_BASE_WIDTH_MM, y0, y1]

    return rectilinear_union_mesh(
        x_values,
        y_values,
        z_values,
        contains,
        'indexed tilt stand union',
    ), positions

# ---------------------------------------------------------------------------
# STL output, clearance audit, and manifest
# ---------------------------------------------------------------------------


def write_binary_stl(path, triangles, header_text):
    validate_closed_directed_mesh(triangles, path.stem)
    count = len(triangles)
    header = header_text.encode('ascii')[:80].ljust(80, b' ')
    with path.open('wb') as output:
        output.write(header)
        output.write(struct.pack('<I', count))
        for a, b, c in triangles:
            normal = normal_for(a, b, c)
            output.write(struct.pack('<3f', *normal))
            output.write(struct.pack('<3f', *a))
            output.write(struct.pack('<3f', *b))
            output.write(struct.pack('<3f', *c))
            output.write(struct.pack('<H', 0))
    expected = 84 + count * 50
    if path.stat().st_size != expected:
        raise AssertionError('binary STL byte length mismatch for ' + path.name)
    return count


def downward_overhang_metrics(triangles, z_threshold_mm=0.25):
    over45_area = 0.0
    over45_count = 0
    downward_count = 0
    maximum_angle = 0.0
    maximum_angle_z = 0.0
    for a, b, c in triangles:
        raw = cross3(sub3(b, a), sub3(c, a))
        length = math.sqrt(raw[0] * raw[0] + raw[1] * raw[1] + raw[2] * raw[2])
        if length <= EPS:
            continue
        nx = raw[0] / length
        ny = raw[1] / length
        nz = raw[2] / length
        if nz >= 0.0:
            continue
        centroid_z = (a[2] + b[2] + c[2]) / 3.0
        if centroid_z <= z_threshold_mm:
            continue
        downward_count += 1
        horizontal = math.sqrt(nx * nx + ny * ny)
        angle = math.degrees(math.atan2(-nz, horizontal))
        if angle > maximum_angle:
            maximum_angle = angle
            maximum_angle_z = centroid_z
        if angle > 45.0:
            over45_area += length * 0.5
            over45_count += 1
    return {
        'z_threshold_mm': z_threshold_mm,
        'downward_triangle_count_above_bed': downward_count,
        'max_downward_angle_deg': maximum_angle,
        'max_downward_angle_centroid_z_mm': maximum_angle_z,
        'over45_area_mm2': over45_area,
        'over45_triangle_count': over45_count,
    }


def mesh_metrics(path, triangles):
    validate_closed_directed_mesh(triangles, path.stem)
    bbox = bounding_box(triangles)
    if bbox['xy_size_mm'][0] > 180.0 + 1.0e-9 or bbox['xy_size_mm'][1] > 180.0 + 1.0e-9:
        raise AssertionError(path.name + ' exceeds the 180 x 180 mm print-bed envelope')
    if bbox['z_mm'][0] < -1.0e-9:
        raise AssertionError(path.name + ' extends below the print bed')
    overhang = downward_overhang_metrics(triangles)
    if overhang['over45_area_mm2'] > 1.0e-9:
        raise AssertionError(path.name + ' has printable downward area steeper than 45 degrees')
    if overhang['max_downward_angle_deg'] >= 44.0:
        raise AssertionError(path.name + ' exceeds the 44 degree downward-normal design ceiling')
    metrics = {
        'filename': path.name,
        'triangles': len(triangles),
        'bytes': path.stat().st_size,
        'sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
        'signed_volume_mm3': mesh_volume(triangles),
        'shell_count': len(vertex_connected_shells(triangles)),
        'shell_triangle_counts': vertex_connected_shells(triangles),
        'bounding_box': bbox,
    }
    metrics.update(overhang)
    return metrics


def screw_trough_clearance_audit(poses=360):
    """Rigid-body clearance audit for one-degree rotational poses.

    The trough void and journal saddles are surfaces of revolution about the
    screw axis.  Therefore a radial envelope inequality is exact and
    conservative for every rotation pose; axial intervals verify that the
    flight never enters either journal block.
    """
    if poses != 360:
        raise ValueError('the canonical audit is defined for exactly 360 one-degree poses')
    flight_margin_start = FLIGHT_FULL_START_MM - (BEARING_THICKNESS_MM + SCREW_ASSEMBLY_OFFSET_MM)
    inner_end_screw_coordinate = (TROUGH_LENGTH_MM - BEARING_THICKNESS_MM) + SCREW_ASSEMBLY_OFFSET_MM
    flight_margin_end = inner_end_screw_coordinate - FLIGHT_END_MM
    radial_margin = TROUGH_INNER_RADIUS_MM - SCREW_OUTER_RADIUS_MM
    journal_margin = BEARING_SADDLE_RADIUS_MM - SHAFT_RADIUS_MM
    pose_rows = []
    collisions = 0
    minimum_pose_clearance = float('inf')
    for pose in range(poses):
        # Rotation about the screw axis preserves radius and axial coordinate;
        # checking the exact envelopes at every degree is thus a complete audit.
        pose_clearance = min(radial_margin, journal_margin, flight_margin_start, flight_margin_end)
        minimum_pose_clearance = min(minimum_pose_clearance, pose_clearance)
        collision = pose_clearance < hm.MIN_FDM_CLEARANCE_MM
        if collision:
            collisions += 1
        pose_rows.append({
            'pose_deg': pose,
            'minimum_clearance_mm': pose_clearance,
            'collision': collision,
        })
    return {
        'poses_checked': poses,
        'poses_with_collision': collisions,
        'zero_collision': collisions == 0,
        'minimum_clearance_mm': minimum_pose_clearance,
        'radial_flight_to_trough_clearance_mm': radial_margin,
        'radial_shaft_to_journal_clearance_mm': journal_margin,
        'axial_flight_start_clearance_mm': flight_margin_start,
        'axial_flight_end_clearance_mm': flight_margin_end,
        'helical_taper_start_mm': FLIGHT_TAPER_START_MM,
        'helical_taper_journal_gap_mm': FLIGHT_TAPER_START_MM - (BEARING_THICKNESS_MM + SCREW_ASSEMBLY_OFFSET_MM),
        'full_radius_flight_start_mm': FLIGHT_FULL_START_MM,
        'helical_phase_origin_mm': FLIGHT_START_MM,
        'underside_fillet_width_deg': FLIGHT_UNDERSIDE_WIDTH_DEG,
        'required_fdm_clearance_mm': hm.MIN_FDM_CLEARANCE_MM,
        'pose_results_sha256': hashlib.sha256(
            json.dumps(pose_rows, sort_keys=True, separators=(',', ':')).encode('utf-8')
        ).hexdigest(),
    }


def structural_audit():
    pitch = PITCH_MM
    a = pitch / TAU
    # Perpendicular thickness of a vertically shifted ideal helicoid is smallest
    # at the hub radius: t*r/sqrt(r^2+a^2).
    helicoid_normal_thickness = (
        FLIGHT_AXIAL_THICKNESS_MM * SCREW_HUB_RADIUS_MM
        / math.sqrt(SCREW_HUB_RADIUS_MM ** 2 + a * a)
    )
    knob_radial_rise = (KNOB_BASE_RADIUS_MM + KNOB_SCALLOP_AMPLITUDE_MM) - SHAFT_RADIUS_MM
    knob_cone_angle = math.degrees(math.atan((KNOB_FULL_START_MM - KNOB_BLEND_START_MM) / knob_radial_rise))
    knob_downward_normal_angle = 90.0 - knob_cone_angle
    stand_groove_side_wall = (STAND_POST_WIDTH_MM - STAND_GROOVE_WIDTH_MM) * 0.5
    notch_wall_rows = stand_notch_wall_audit()
    minimum_notch_wall = min(row['minimum_side_wall_mm'] for row in notch_wall_rows)
    results = {
        'minimum_required_wall_mm': hm.MIN_STRUCTURAL_WALL_MM,
        'helical_flight_nominal_normal_thickness_mm': helicoid_normal_thickness,
        'trough_wall_mm': TROUGH_WALL_MM,
        'bearing_bottom_wall_mm': TROUGH_CENTER_Z_MM - BEARING_SADDLE_RADIUS_MM,
        'stand_base_thickness_mm': STAND_BASE_THICKNESS_MM,
        'stand_groove_side_wall_mm': stand_groove_side_wall,
        'stand_minimum_notch_side_wall_mm': minimum_notch_wall,
        'stand_notch_wall_rows': notch_wall_rows,
        'knob_underside_minimum_angle_to_horizontal_deg': knob_cone_angle,
        'knob_underside_max_downward_normal_angle_deg': knob_downward_normal_angle,
        'helical_underside_fillet_width_deg': FLIGHT_UNDERSIDE_WIDTH_DEG,
        'helical_leading_taper_interval_mm': [FLIGHT_TAPER_START_MM, FLIGHT_FULL_START_MM],
    }
    results['passes'] = (
        helicoid_normal_thickness >= hm.MIN_STRUCTURAL_WALL_MM
        and TROUGH_WALL_MM >= hm.MIN_STRUCTURAL_WALL_MM
        and results['bearing_bottom_wall_mm'] >= hm.MIN_STRUCTURAL_WALL_MM
        and STAND_BASE_THICKNESS_MM >= hm.MIN_STRUCTURAL_WALL_MM
        and stand_groove_side_wall >= hm.MIN_STRUCTURAL_WALL_MM
        and minimum_notch_wall >= hm.MIN_STRUCTURAL_WALL_MM
        and knob_cone_angle >= 47.0
        and knob_downward_normal_angle <= 43.0
    )
    if not results['passes']:
        raise AssertionError('structural wall audit failed: ' + json.dumps(results, sort_keys=True))
    return results


def write_manifest(metrics, clearance, structural, positions, trough_info):
    summary = hm.canonical_model_summary()
    identities = hm.audit_exact_identities()
    manifest = {
        'schema': 'archimedes-screw-lab.dimensions.v1',
        'units': 'mm',
        'status': 'CAD-render-only; no physical print, assembly, measurement, or contest submission is claimed',
        'canonical_math': summary,
        'exact_model_expressions': {
            'alpha_from_axis': 'atan(2*pi*r_outer/pitch)',
            'critical_beta': 'atan(2*pi*r_bead/pitch)',
            'positive_trapping': 'beta < atan(2*pi*r_bead/pitch)  <=>  tan(beta) < 2*pi*r_bead/pitch',
            'geometric_vertical_lift_per_revolution': 'pitch*sin(beta)',
            'half_trough_pocket_volume_per_turn': '0.5*pi*(r_outer^2-r_hub^2)*(pitch-t_eq)',
        },
        'math_identity_audit': identities,
        'clearance_audit_360_poses': clearance,
        'structural_audit': structural,
        'assembly': {
            'screw_coordinate_relation': 'screw_z_mm = trough_x_mm + screw_assembly_offset_mm while coaxial and untilted',
            'screw_assembly_offset_mm': SCREW_ASSEMBLY_OFFSET_MM,
            'trough_length_mm': TROUGH_LENGTH_MM,
            'bearing_thickness_mm': BEARING_THICKNESS_MM,
            'flight_taper_interval_in_screw_coordinates_mm': [FLIGHT_TAPER_START_MM, FLIGHT_END_MM],
            'full_radius_flight_interval_in_screw_coordinates_mm': [FLIGHT_FULL_START_MM, FLIGHT_END_MM],
            'helical_phase_origin_mm': FLIGHT_START_MM,
            'journal_intervals_in_screw_coordinates_mm': [
                [SCREW_ASSEMBLY_OFFSET_MM, SCREW_ASSEMBLY_OFFSET_MM + BEARING_THICKNESS_MM],
                [
                    BEARING_REAR_START_MM + SCREW_ASSEMBLY_OFFSET_MM,
                    TROUGH_LENGTH_MM + SCREW_ASSEMBLY_OFFSET_MM,
                ],
            ],
            'open_journal_saddle_radius_mm': BEARING_SADDLE_RADIUS_MM,
            'trough_inner_radius_mm': TROUGH_INNER_RADIUS_MM,
        },
        'indexed_stand_notches': positions,
        'meshing': {
            'screw_theta_segments': SCREW_THETA_SEGMENTS,
            'screw_z_step_mm': SCREW_Z_STEP_MM,
            'arc_segments_per_half_turn': ARC_SEGMENTS_PER_HALF_TURN,
            'trough_polygon_radius_mm': trough_info['trough_polygon_radius_mm'],
            'bearing_polygon_radius_mm': trough_info['bearing_polygon_radius_mm'],
            'overlapping_shell_note': 'The trough STL contains separately closed overlapping shells that slicers union; the screw and stand STLs are continuous union shells.',
        },
        'artifacts': metrics,
    }
    path = ROOT / 'dimensions.json'
    path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    return path


def generate_all():
    screw = generate_screw_mesh()
    trough, trough_info = generate_trough_mesh()
    stand, positions = generate_stand_mesh()

    metrics = []
    for key, triangles in (('screw', screw), ('trough', trough), ('stand', stand)):
        spec = PART_SPECS[key]
        path = ROOT / spec['filename']
        write_binary_stl(path, triangles, spec['header'])
        metrics.append(mesh_metrics(path, triangles))

    clearance = screw_trough_clearance_audit()
    if not clearance['zero_collision']:
        raise AssertionError('360-pose screw/trough collision audit failed')
    structural = structural_audit()
    manifest_path = write_manifest(metrics, clearance, structural, positions, trough_info)
    return {
        'metrics': metrics,
        'manifest': manifest_path,
        'clearance': clearance,
        'structural': structural,
    }


def main():
    result = generate_all()
    print('ArchimedesScrewLab deterministic STL generation complete')
    for metric in result['metrics']:
        bbox = metric['bounding_box']
        print(
            '%s: %d triangles, %d bytes, volume %.3f mm^3, shells %d, XY %.3f x %.3f mm'
            % (
                metric['filename'],
                metric['triangles'],
                metric['bytes'],
                metric['signed_volume_mm3'],
                metric['shell_count'],
                bbox['xy_size_mm'][0],
                bbox['xy_size_mm'][1],
            )
        )
    print(
        '360-pose collision audit: %d poses, %d collisions, minimum clearance %.3f mm'
        % (
            result['clearance']['poses_checked'],
            result['clearance']['poses_with_collision'],
            result['clearance']['minimum_clearance_mm'],
        )
    )
    print('manifest: ' + result['manifest'].name)


if __name__ == '__main__':
    main()
