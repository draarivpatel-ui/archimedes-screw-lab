"""Deterministic verification suite for ArchimedesScrewLab.

Pure Python standard library only.  The suite verifies exact helicoid math,
binary STL structure and manifoldness, positive-volume shells, bed fit,
structural and FDM clearances, the 360-pose screw/trough audit, deterministic
regeneration, offline studio hygiene, OpenSCAD reference completeness, and
documentation honesty.
"""

import hashlib
import importlib.util
import json
import math
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CAD = ROOT / 'cad'
TAU = math.tau if hasattr(math, 'tau') else math.pi * 2.0


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


hm = load_module('helical_math', CAD / 'helical_math.py')
gen = load_module('generate_archimedes_screw', CAD / 'generate_archimedes_screw.py')

ARTIFACT_NAMES = (
    'archimedes_screw_auger.stl',
    'archimedes_inspection_trough.stl',
    'archimedes_tilt_stand.stl',
)

# ---------------------------------------------------------------------------
# Independent binary STL and mesh helpers
# ---------------------------------------------------------------------------


def read_binary_stl(path):
    data = path.read_bytes()
    if len(data) < 84 or (len(data) - 84) % 50 != 0:
        raise AssertionError(path.name + ' has invalid binary STL byte length')
    declared = struct.unpack('<I', data[80:84])[0]
    actual = (len(data) - 84) // 50
    if declared != actual:
        raise AssertionError(path.name + ' declared triangle count mismatch')
    triangles = []
    offset = 84
    for _index in range(declared):
        normal = struct.unpack_from('<3f', data, offset)
        offset += 12
        vertices = []
        for _vertex in range(3):
            vertices.append(struct.unpack_from('<3f', data, offset))
            offset += 12
        attribute = struct.unpack_from('<H', data, offset)[0]
        offset += 2
        triangles.append({'normal': normal, 'vertices': vertices, 'attribute': attribute})
    if offset != len(data):
        raise AssertionError(path.name + ' has trailing bytes')
    return {'data': data, 'count': declared, 'triangles': triangles}


def sub3(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def cross3(a, b):
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def norm3(v):
    return math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2])


def normal_and_area(vertices):
    a, b, c = vertices
    raw = cross3(sub3(b, a), sub3(c, a))
    length = norm3(raw)
    if length == 0.0:
        return (0.0, 0.0, 0.0), 0.0
    return (raw[0] / length, raw[1] / length, raw[2] / length), length * 0.5


def signed_volume(vertices):
    a, b, c = vertices
    return (
        a[0] * (b[1] * c[2] - b[2] * c[1])
        - a[1] * (b[0] * c[2] - b[2] * c[0])
        + a[2] * (b[0] * c[1] - b[1] * c[0])
    ) / 6.0


def q(point):
    return tuple(round(component, 6) for component in point)


def mesh_shell_indices(mesh):
    vertex_to_triangles = {}
    for index, triangle in enumerate(mesh['triangles']):
        for vertex in triangle['vertices']:
            vertex_to_triangles.setdefault(q(vertex), set()).add(index)
    seen = set()
    shells = []
    for start in range(len(mesh['triangles'])):
        if start in seen:
            continue
        stack = [start]
        seen.add(start)
        shell = []
        while stack:
            current = stack.pop()
            shell.append(current)
            for vertex in mesh['triangles'][current]['vertices']:
                for neighbor in vertex_to_triangles[q(vertex)]:
                    if neighbor not in seen:
                        seen.add(neighbor)
                        stack.append(neighbor)
        shells.append(shell)
    return sorted(shells, key=len, reverse=True)


def mesh_edge_audit(mesh):
    edges = {}
    directed = {}
    degenerate = []
    areas = []
    normal_errors = []
    for index, triangle in enumerate(mesh['triangles']):
        vertices = triangle['vertices']
        if len(set(q(vertex) for vertex in vertices)) != 3:
            degenerate.append(index)
        geometric, area = normal_and_area(vertices)
        areas.append(area)
        if area <= 0.0:
            degenerate.append(index)
        else:
            stored = triangle['normal']
            dot = sum(stored[axis] * geometric[axis] for axis in range(3))
            if dot < 0.9999:
                normal_errors.append((index, dot))
        for edge_index in range(3):
            a = q(vertices[edge_index])
            b = q(vertices[(edge_index + 1) % 3])
            key = tuple(sorted((a, b)))
            edges[key] = edges.get(key, 0) + 1
            directed[(a, b)] = directed.get((a, b), 0) + 1
    bad_edges = [(edge, count) for edge, count in edges.items() if count != 2]
    bad_directed = []
    for (a, b), count in directed.items():
        if count != 1 or directed.get((b, a), 0) != 1:
            bad_directed.append((a, b, count, directed.get((b, a), 0)))
    return {
        'degenerate': degenerate,
        'normal_errors': normal_errors,
        'bad_edges': bad_edges,
        'bad_directed': bad_directed,
        'min_area': min(areas) if areas else 0.0,
    }


def mesh_bbox(mesh):
    xs = []
    ys = []
    zs = []
    for triangle in mesh['triangles']:
        for vertex in triangle['vertices']:
            xs.append(vertex[0])
            ys.append(vertex[1])
            zs.append(vertex[2])
    return (min(xs), max(xs), min(ys), max(ys), min(zs), max(zs))


def downward_overhang_metrics(mesh, z_threshold_mm=0.25):
    over45_area = 0.0
    over45_count = 0
    maximum_angle = 0.0
    downward_count = 0
    for triangle in mesh['triangles']:
        normal, area = normal_and_area(triangle['vertices'])
        if area <= 0.0 or normal[2] >= 0.0:
            continue
        vertices = triangle['vertices']
        centroid_z = sum(vertex[2] for vertex in vertices) / 3.0
        if centroid_z <= z_threshold_mm:
            continue
        downward_count += 1
        horizontal = math.sqrt(normal[0] * normal[0] + normal[1] * normal[1])
        angle = math.degrees(math.atan2(-normal[2], horizontal))
        maximum_angle = max(maximum_angle, angle)
        if angle > 45.0:
            over45_area += area
            over45_count += 1
    return {
        'over45_area_mm2': over45_area,
        'over45_triangle_count': over45_count,
        'max_downward_angle_deg': maximum_angle,
        'downward_triangle_count_above_bed': downward_count,
    }


def sha256_file(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

# ---------------------------------------------------------------------------
# Exact mathematics
# ---------------------------------------------------------------------------


class HelicoidMathTests(unittest.TestCase):
    def test_critical_angle_radius_identity(self):
        alpha = hm.helix_angle_from_axis_degrees()
        critical = hm.critical_tilt_degrees()
        self.assertAlmostEqual(critical, 52.935825980681024, places=10)
        self.assertAlmostEqual(hm.critical_tilt_degrees(r_bead_mm=hm.R_OUTER_MM), 60.880343378877036, places=10)
        self.assertAlmostEqual(alpha, 60.880343378877036, places=10)
        self.assertEqual(hm.critical_stall_angle_degrees(), critical)

    def test_tangent_critical_identity(self):
        critical = hm.critical_tilt_degrees()
        ratio = (TAU * hm.BEAD_CENTER_TRACK_RADIUS_MM) / hm.PITCH_MM
        self.assertAlmostEqual(math.tan(math.radians(critical)), ratio, places=12)
        self.assertAlmostEqual(ratio, 1.3239569040128416, places=12)
        self.assertAlmostEqual(hm.BEAD_CENTER_TRACK_RADIUS_MM, 11.8, places=12)

    def test_positive_trapping_is_strictly_below_critical(self):
        critical = hm.critical_tilt_degrees()
        self.assertTrue(hm.positive_pocket_trapping(critical - 1.0e-7))
        self.assertFalse(hm.positive_pocket_trapping(critical))
        self.assertFalse(hm.positive_pocket_trapping(critical + 1.0e-7))

    def test_indexed_angles_demonstrate_transport_then_stall(self):
        self.assertTrue(hm.positive_pocket_trapping(20.0))
        self.assertTrue(hm.positive_pocket_trapping(45.0))
        self.assertFalse(hm.positive_pocket_trapping(60.0))
        self.assertLess(45.0, hm.critical_tilt_degrees())
        self.assertGreater(60.0, hm.critical_tilt_degrees())

    def test_bead_transport_and_stall_tilt_angles(self):
        for beta in (20.0, 30.0, 40.0, 45.0, 50.0, 52.0):
            with self.subTest(transport_beta=beta):
                self.assertTrue(hm.positive_pocket_trapping(beta))
                self.assertGreater(hm.effective_vertical_lift_per_revolution_mm(beta), 0.0)
        for beta in (53.0, 60.0, 75.0):
            with self.subTest(stall_beta=beta):
                self.assertFalse(hm.positive_pocket_trapping(beta))
                self.assertEqual(hm.effective_vertical_lift_per_revolution_mm(beta), 0.0)

    def test_vertical_lift_per_revolution_formula(self):
        self.assertAlmostEqual(hm.vertical_lift_per_revolution_mm(0.0), 0.0, places=12)
        self.assertAlmostEqual(hm.vertical_lift_per_revolution_mm(30.0), 28.0, places=10)
        self.assertAlmostEqual(hm.vertical_lift_per_revolution_mm(20.0), 56.0 * math.sin(math.radians(20.0)), places=10)

    def test_effective_lift_drops_to_zero_at_stall(self):
        critical = hm.critical_tilt_degrees()
        below = hm.effective_vertical_lift_per_revolution_mm(critical - 1.0e-6)
        self.assertGreater(below, 0.0)
        self.assertGreater(hm.effective_vertical_lift_per_revolution_mm(30.0), 0.0)
        self.assertGreater(hm.effective_vertical_lift_per_revolution_mm(40.0), 0.0)
        self.assertEqual(hm.effective_vertical_lift_per_revolution_mm(critical), 0.0)
        self.assertEqual(hm.effective_vertical_lift_per_revolution_mm(60.0), 0.0)

    def test_exact_pocket_volume_per_turn(self):
        expected = 0.5 * math.pi * (16.0 ** 2 - 5.5 ** 2) * (56.0 - 5.0)
        self.assertAlmostEqual(hm.pocket_volume_per_turn_mm3(), expected, places=9)
        self.assertAlmostEqual(expected, 18084.970809471342, places=8)
        self.assertAlmostEqual(hm.pocket_volume_per_turn_mm3(half_trough=False), expected * 2.0, places=8)

    def test_lifted_volume_zero_at_and_above_stall(self):
        self.assertGreater(hm.lifted_volume_per_revolution_mm3(20.0), 0.0)
        self.assertGreater(hm.lifted_volume_per_revolution_mm3(45.0), 0.0)
        self.assertEqual(hm.lifted_volume_per_revolution_mm3(60.0), 0.0)

    def test_proof_object_exposes_both_equivalent_conditions(self):
        proof = hm.lifting_condition_proof(20.0)
        self.assertEqual(proof['strict_condition_angle'], 'beta < atan(2*pi*r_bead/pitch)')
        self.assertEqual(proof['strict_condition_tangent'], 'tan(beta) < 2*pi*r_bead/pitch')
        self.assertGreater(proof['angle_margin_deg'], 0.0)
        self.assertGreater(proof['tangent_margin'], 0.0)
        self.assertTrue(proof['positive_pocket_trapping'])
        self.assertAlmostEqual(proof['bead_center_track_radius_mm'], 11.8, places=12)

    def test_angle_and_tangent_conditions_are_sign_equivalent(self):
        critical = hm.critical_tilt_degrees()
        samples = [0.0, 5.0, 20.0, critical - 0.01, critical, critical + 0.01, 45.0, 60.0, 89.0]
        for beta in samples:
            with self.subTest(beta=beta):
                proof = hm.lifting_condition_proof(beta)

                def sign(value, tolerance=1.0e-9):
                    if value > tolerance:
                        return 1
                    if value < -tolerance:
                        return -1
                    return 0

                self.assertEqual(sign(proof['angle_margin_deg']), sign(proof['tangent_margin']))
                self.assertEqual(proof['positive_pocket_trapping'], sign(proof['tangent_margin']) == 1)

    def test_math_input_validation(self):
        with self.assertRaises(ValueError):
            hm.vertical_lift_per_revolution_mm(-0.1)
        with self.assertRaises(ValueError):
            hm.positive_pocket_trapping(90.0)
        with self.assertRaises(ValueError):
            hm.pocket_volume_per_turn_mm3(r_hub_mm=16.0)

# ---------------------------------------------------------------------------
# Binary STL validity, manifoldness, volumes, bed fit, and deterministic output
# ---------------------------------------------------------------------------


class BinarySTLTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.meshes = {name: read_binary_stl(CAD / name) for name in ARTIFACT_NAMES}
        cls.manifest = json.loads((CAD / 'dimensions.json').read_text(encoding='utf-8'))

    def test_binary_stl_byte_lengths_and_attributes(self):
        for name, mesh in self.meshes.items():
            with self.subTest(name=name):
                self.assertEqual(len(mesh['data']), 84 + mesh['count'] * 50)
                self.assertTrue(all(triangle['attribute'] == 0 for triangle in mesh['triangles']))
                self.assertGreater(mesh['count'], 0)

    def test_zero_degenerate_triangles_and_normals_agree(self):
        for name, mesh in self.meshes.items():
            with self.subTest(name=name):
                audit = mesh_edge_audit(mesh)
                self.assertEqual(audit['degenerate'], [])
                self.assertEqual(audit['normal_errors'], [])
                self.assertGreater(audit['min_area'], 0.0)

    def test_watertight_directed_edge_manifoldness(self):
        for name, mesh in self.meshes.items():
            with self.subTest(name=name):
                audit = mesh_edge_audit(mesh)
                self.assertEqual(audit['bad_edges'], [])
                self.assertEqual(audit['bad_directed'], [])

    def test_positive_volume_for_total_mesh_and_every_shell(self):
        for name, mesh in self.meshes.items():
            with self.subTest(name=name):
                shells = mesh_shell_indices(mesh)
                self.assertGreater(len(shells), 0)
                total = sum(signed_volume(triangle['vertices']) for triangle in mesh['triangles'])
                self.assertGreater(total, 0.0)
                for shell_number, shell in enumerate(shells):
                    volume = sum(signed_volume(mesh['triangles'][index]['vertices']) for index in shell)
                    self.assertGreater(volume, 0.0, name + ' shell ' + str(shell_number))

    def test_bed_fit_and_nonnegative_print_z(self):
        for name, mesh in self.meshes.items():
            with self.subTest(name=name):
                xmin, xmax, ymin, ymax, zmin, zmax = mesh_bbox(mesh)
                self.assertLessEqual(xmax - xmin, 180.0)
                self.assertLessEqual(ymax - ymin, 180.0)
                self.assertGreaterEqual(zmin, 0.0)
                self.assertGreater(zmax, zmin)

    def test_printable_downward_overhang_area_is_zero(self):
        for name, mesh in self.meshes.items():
            with self.subTest(name=name):
                overhang = downward_overhang_metrics(mesh)
                self.assertLessEqual(overhang['over45_area_mm2'], 1.0e-9)
                self.assertEqual(overhang['over45_triangle_count'], 0)
                self.assertLess(overhang['max_downward_angle_deg'], 44.0)

    def test_manifest_records_zero_printable_overhang_area(self):
        rows = {row['filename']: row for row in self.manifest['artifacts']}
        for name in ARTIFACT_NAMES:
            with self.subTest(name=name):
                self.assertLessEqual(rows[name]['over45_area_mm2'], 1.0e-9)
                self.assertEqual(rows[name]['over45_triangle_count'], 0)
                self.assertLess(rows[name]['max_downward_angle_deg'], 44.0)

    def test_expected_shell_topology_counts(self):
        self.assertEqual(len(mesh_shell_indices(self.meshes['archimedes_screw_auger.stl'])), 1)
        self.assertEqual(len(mesh_shell_indices(self.meshes['archimedes_inspection_trough.stl'])), 3)
        self.assertEqual(len(mesh_shell_indices(self.meshes['archimedes_tilt_stand.stl'])), 1)

    def test_manifest_artifact_metrics_match_files(self):
        rows = {row['filename']: row for row in self.manifest['artifacts']}
        self.assertEqual(set(rows), set(ARTIFACT_NAMES))
        for name, mesh in self.meshes.items():
            with self.subTest(name=name):
                row = rows[name]
                self.assertEqual(row['triangles'], mesh['count'])
                self.assertEqual(row['bytes'], len(mesh['data']))
                self.assertEqual(row['sha256'], hashlib.sha256(mesh['data']).hexdigest())
                volume = sum(signed_volume(triangle['vertices']) for triangle in mesh['triangles'])
                self.assertAlmostEqual(row['signed_volume_mm3'], volume, delta=max(0.02, abs(volume) * 3.0e-7))

    def test_canonical_stl_hashes_are_deterministic(self):
        expected = {
            'archimedes_screw_auger.stl': '32241a093a56b260ae52970f8e6a3a9d1772e86932ac27e3b11e9aca59b3963a',
            'archimedes_inspection_trough.stl': '47acc668e00267eb7e83400a5493600ee52c5ea517e231411e06731795f76e93',
            'archimedes_tilt_stand.stl': 'dbf7cf10f2613957b4967cfc4b3168d6c95506cd008616f0c699549785909527',
        }
        for name, digest in expected.items():
            with self.subTest(name=name):
                self.assertEqual(sha256_file(CAD / name), digest)

    def test_regeneration_is_byte_for_byte_deterministic(self):
        before = {name: (CAD / name).read_bytes() for name in ARTIFACT_NAMES}
        manifest_before = (CAD / 'dimensions.json').read_bytes()
        subprocess.run(
            [sys.executable, str(CAD / 'generate_archimedes_screw.py')],
            cwd=str(ROOT),
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        for name, data in before.items():
            with self.subTest(name=name):
                self.assertEqual((CAD / name).read_bytes(), data)
        self.assertEqual((CAD / 'dimensions.json').read_bytes(), manifest_before)

# ---------------------------------------------------------------------------
# Geometry, clearance, and structural audits
# ---------------------------------------------------------------------------


class GeometryClearanceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.manifest = json.loads((CAD / 'dimensions.json').read_text(encoding='utf-8'))

    def test_fdm_clearances_are_at_least_035_mm(self):
        self.assertGreaterEqual(gen.SCREW_TROUGH_RADIAL_CLEARANCE_MM, 0.35)
        self.assertGreaterEqual(gen.BEARING_RADIAL_CLEARANCE_MM, 0.35)
        groove_clearance = (gen.STAND_GROOVE_WIDTH_MM - gen.BEARING_THICKNESS_MM) * 0.5
        self.assertGreaterEqual(groove_clearance, 0.35)

    def test_structural_walls_are_at_least_24_mm(self):
        audit = gen.structural_audit()
        self.assertTrue(audit['passes'])
        self.assertGreaterEqual(audit['helical_flight_nominal_normal_thickness_mm'], 2.4)
        self.assertGreaterEqual(audit['trough_wall_mm'], 2.4)
        self.assertGreaterEqual(audit['stand_base_thickness_mm'], 2.4)
        self.assertGreaterEqual(audit['stand_groove_side_wall_mm'], 2.4)
        self.assertGreaterEqual(audit['stand_minimum_notch_side_wall_mm'], 2.4)
        self.assertGreaterEqual(audit['knob_underside_minimum_angle_to_horizontal_deg'], 47.0)
        self.assertLessEqual(audit['knob_underside_max_downward_normal_angle_deg'], 43.0)
        self.assertEqual(audit['helical_underside_fillet_width_deg'], 126.0)
        self.assertEqual(audit['helical_leading_taper_interval_mm'], [10.5, 34.5])
        self.assertAlmostEqual(audit['stand_minimum_notch_side_wall_mm'], 2.6, places=9)
        for row in audit['stand_notch_wall_rows']:
            self.assertGreaterEqual(row['side_wall_at_floor_mm'], 2.4, row['label'])
            self.assertGreaterEqual(row['side_wall_at_top_mm'], 2.4, row['label'])

    def test_screw_flight_reaches_nominal_outer_radius(self):
        maximum = 0.0
        for z_step in range(36, 253):
            z = z_step * 0.5
            for column in range(384):
                theta = TAU * column / 384
                maximum = max(maximum, gen.screw_boundary_radius(theta, z))
        self.assertAlmostEqual(maximum, gen.SCREW_OUTER_RADIUS_MM, places=9)

    def test_knob_stays_outside_rear_journal(self):
        rear_journal_end_screw_coordinate = gen.TROUGH_LENGTH_MM + gen.SCREW_ASSEMBLY_OFFSET_MM
        self.assertGreaterEqual(gen.KNOB_BLEND_START_MM, rear_journal_end_screw_coordinate)
        for z in [130.0, 132.0, 134.0, 136.0]:
            for column in range(96):
                theta = TAU * column / 96
                self.assertLessEqual(gen.screw_boundary_radius(theta, z), gen.SHAFT_RADIUS_MM + 1.0e-12)

    def test_mesh_vertex_envelope_supports_360_poses(self):
        mesh = read_binary_stl(CAD / 'archimedes_screw_auger.stl')
        vertices = []
        for triangle in mesh['triangles']:
            vertices.extend(triangle['vertices'])

        def in_trough_axial_span(z):
            return gen.SCREW_ASSEMBLY_OFFSET_MM - 1.0e-4 <= z <= gen.TROUGH_LENGTH_MM + gen.SCREW_ASSEMBLY_OFFSET_MM + 1.0e-4

        def in_journal(z):
            front = gen.SCREW_ASSEMBLY_OFFSET_MM - 1.0e-4 <= z <= gen.SCREW_ASSEMBLY_OFFSET_MM + gen.BEARING_THICKNESS_MM + 1.0e-4
            rear_start = gen.BEARING_REAR_START_MM + gen.SCREW_ASSEMBLY_OFFSET_MM - 1.0e-4
            rear_end = gen.TROUGH_LENGTH_MM + gen.SCREW_ASSEMBLY_OFFSET_MM + 1.0e-4
            return front or (rear_start <= z <= rear_end)

        max_trough_radius = 0.0
        max_journal_radius = 0.0
        for x, y, z in vertices:
            radius = math.hypot(x, y)
            if in_trough_axial_span(z):
                max_trough_radius = max(max_trough_radius, radius)
            if in_journal(z):
                max_journal_radius = max(max_journal_radius, radius)
        self.assertLessEqual(max_trough_radius, gen.SCREW_OUTER_RADIUS_MM + 2.0e-5)
        self.assertLessEqual(max_journal_radius, gen.SHAFT_RADIUS_MM + 2.0e-5)

        # Rotate a deterministic representative vertex subset through every
        # one-degree pose.  Radius is invariant under this rotation, so together
        # with the complete max-envelope checks above this is a conservative
        # rigid-body collision audit rather than a visual sampling approximation.
        samples = vertices[::1543]
        self.assertGreater(len(samples), 100)
        collision_free_poses = 0
        for pose in range(360):
            angle = math.radians(pose)
            cosine = math.cos(angle)
            sine = math.sin(angle)
            collision = False
            for x, y, z in samples:
                xr = x * cosine - y * sine
                yr = x * sine + y * cosine
                radius = math.hypot(xr, yr)
                if in_journal(z) and radius > gen.BEARING_SADDLE_RADIUS_MM - 0.35:
                    collision = True
                    break
                if in_trough_axial_span(z) and radius > gen.TROUGH_INNER_RADIUS_MM - 0.35:
                    collision = True
                    break
            if not collision:
                collision_free_poses += 1
        self.assertEqual(collision_free_poses, 360)

    def test_independent_360_pose_clearance_audit(self):
        radial = gen.TROUGH_INNER_RADIUS_MM - gen.SCREW_OUTER_RADIUS_MM
        journal = gen.BEARING_SADDLE_RADIUS_MM - gen.SHAFT_RADIUS_MM
        axial_start = gen.FLIGHT_FULL_START_MM - (gen.BEARING_THICKNESS_MM + gen.SCREW_ASSEMBLY_OFFSET_MM)
        axial_end = ((gen.TROUGH_LENGTH_MM - gen.BEARING_THICKNESS_MM) + gen.SCREW_ASSEMBLY_OFFSET_MM) - gen.FLIGHT_END_MM
        for pose in range(360):
            with self.subTest(pose=pose):
                pose_minimum = min(radial, journal, axial_start, axial_end)
                self.assertGreaterEqual(pose_minimum, 0.35)
                self.assertEqual(pose_minimum, 0.5)
        audit = gen.screw_trough_clearance_audit()
        self.assertEqual(audit['poses_checked'], 360)
        self.assertEqual(audit['poses_with_collision'], 0)
        self.assertTrue(audit['zero_collision'])
        self.assertEqual(audit['minimum_clearance_mm'], 0.5)
        self.assertEqual(
            audit['pose_results_sha256'],
            'c505ab9595fdad2f2a5c50d535dec48caf0a044b85d18645188dbf5106624e05',
        )

    def test_trough_uses_compensated_curved_voids(self):
        manifest_meshing = self.manifest['meshing']
        self.assertGreater(manifest_meshing['trough_polygon_radius_mm'], gen.TROUGH_INNER_RADIUS_MM)
        self.assertGreater(manifest_meshing['bearing_polygon_radius_mm'], gen.BEARING_SADDLE_RADIUS_MM)
        step = math.pi / gen.ARC_SEGMENTS_PER_HALF_TURN
        trough_midpoint = manifest_meshing['trough_polygon_radius_mm'] * math.cos(step / 2)
        bearing_midpoint = manifest_meshing['bearing_polygon_radius_mm'] * math.cos(step / 2)
        self.assertAlmostEqual(trough_midpoint, gen.TROUGH_INNER_RADIUS_MM, places=9)
        self.assertAlmostEqual(bearing_midpoint, gen.BEARING_SADDLE_RADIUS_MM, places=9)

    def test_indexed_notch_positions_match_tilt_equations(self):
        positions = {row['angle_deg']: row for row in gen.indexed_notch_positions()}
        for angle in (20.0, 45.0, 60.0):
            expected_x = gen.STAND_LOW_NOTCH_X_MM + gen.STAND_BEARING_SPAN_MM * math.cos(math.radians(angle))
            expected_z = gen.STAND_LOW_NOTCH_Z_MM + gen.STAND_BEARING_SPAN_MM * math.sin(math.radians(angle))
            self.assertAlmostEqual(positions[angle]['x_mm'], expected_x, places=10)
            self.assertAlmostEqual(positions[angle]['z_mm'], expected_z, places=10)
        self.assertEqual(set(gen.STAND_INDEXED_ANGLES_DEG), {20.0, 45.0, 60.0})

    def test_indexed_notch_wall_thickness_from_stl_vertices(self):
        mesh = self.meshes['archimedes_tilt_stand.stl'] if hasattr(self, 'meshes') else read_binary_stl(CAD / 'archimedes_tilt_stand.stl')
        positions = {row['angle_deg']: row for row in gen.indexed_notch_positions()}
        for angle in gen.STAND_INDEXED_ANGLES_DEG:
            with self.subTest(angle=angle):
                center = positions[angle]['x_mm']
                z_top = positions[angle]['z_mm'] + gen.STAND_GROOVE_DEPTH_MM
                xs = sorted({
                    vertex[0]
                    for triangle in mesh['triangles']
                    for vertex in triangle['vertices']
                    if abs(vertex[2] - z_top) < 2.0e-5 and abs(vertex[0] - center) < gen.STAND_HIGH_POST_WIDTH_MM
                })
                self.assertTrue(xs, 'no notch-top vertices found')
                groove = gen.stand_groove_width_for_angle(angle)
                expected = {
                    'left_outer': center - gen.STAND_HIGH_POST_WIDTH_MM * 0.5,
                    'left_inner': center - groove * 0.5,
                    'right_inner': center + groove * 0.5,
                    'right_outer': center + gen.STAND_HIGH_POST_WIDTH_MM * 0.5,
                }
                actual = {}
                for label, want in expected.items():
                    actual[label] = min(xs, key=lambda value: abs(value - want))
                    self.assertLess(abs(actual[label] - want), 2.0e-5, label)
                self.assertGreaterEqual(actual['left_inner'] - actual['left_outer'], 2.4)
                self.assertGreaterEqual(actual['right_outer'] - actual['right_inner'], 2.4)

    def test_open_journal_design_is_assemblable(self):
        self.assertGreater(2.0 * gen.BEARING_SADDLE_RADIUS_MM, 2.0 * gen.SHAFT_RADIUS_MM)
        self.assertGreaterEqual(gen.BEARING_BLOCK_HEIGHT_MM, gen.TROUGH_CENTER_Z_MM + gen.BEARING_SADDLE_RADIUS_MM + 2.4)
        self.assertLess(gen.BEARING_SADDLE_RADIUS_MM, gen.TROUGH_INNER_RADIUS_MM)

# ---------------------------------------------------------------------------
# Offline studio, OpenSCAD reference, and browser smoke checks
# ---------------------------------------------------------------------------


class StudioStaticTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.index = (ROOT / 'index.html').read_text(encoding='utf-8')
        cls.app = (ROOT / 'src' / 'app.js').read_text(encoding='utf-8')
        cls.math_js = (ROOT / 'src' / 'helical-math.js').read_text(encoding='utf-8')
        cls.css = (ROOT / 'styles.css').read_text(encoding='utf-8')
        cls.scad = (CAD / 'archimedes_screw_reference.scad').read_text(encoding='utf-8')

    def test_html_references_only_existing_local_assets(self):
        for source in re.findall(r'<script[^>]+src="([^"]+)"', self.index):
            self.assertFalse(re.match(r'^[a-z]+:', source), source)
            self.assertTrue((ROOT / source).is_file(), source)
        for tag in re.findall(r'<link\b[^>]*>', self.index):
            href_match = re.search(r'href="([^"]+)"', tag)
            if not href_match:
                continue
            href = href_match.group(1)
            if 'rel="canonical"' in tag:
                self.assertEqual(href, 'https://aariv.xyz/archimedes-screw-lab/')
                continue
            self.assertFalse(re.match(r'^[a-z]+:', href), href)
            self.assertTrue((ROOT / href).is_file(), href)

    def test_exact_canonical_link_is_present(self):
        self.assertIn('<link rel="canonical" href="https://aariv.xyz/archimedes-screw-lab/" />', self.index)

    def test_no_external_resource_requests_or_cdns(self):
        self.assertIn('Content-Security-Policy', self.index)
        social_meta = re.compile(
            r'<meta (?:property|name)="(?:og|twitter):[^"]+" content="'
            + re.escape('https://aariv.xyz/archimedes-screw-lab/')
            + r'[^"]*">'
        )
        self.assertEqual(3, len(social_meta.findall(self.index)))
        combined = social_meta.sub('', self.index) + '\n' + self.app + '\n' + self.math_js + '\n' + self.css
        urls = re.findall(r'https?://[^\s"\'<>]+', combined)
        urls = [
            url for url in urls
            if url not in ('http://www.w3.org/2000/svg', 'https://aariv.xyz/archimedes-screw-lab/')
        ]
        self.assertEqual(urls, [])
        for forbidden in ('cdn.', 'fetch(', 'XMLHttpRequest', 'navigator.sendBeacon', 'import(', 'url(http'):
            self.assertNotIn(forbidden, combined)

    def test_required_studio_features_are_present(self):
        for needle in (
            'sceneCanvas',
            'plotCanvas',
            'Start 30 s Judge Demo',
            'Cancel demo',
            'Replay 30 s Judge Demo',
            'Export SVG',
            'betaSlider',
            '20° notch',
            '45° notch',
            '60° notch',
        ):
            self.assertIn(needle, self.index + '\n' + self.app)
        for needle in ('elapsed >= 30', 'image/svg+xml', 'archimedes-screw-lab-beta-', 'TRAPPED POCKETS', 'SPILLING PAST'):
            self.assertIn(needle, self.app)

    def test_browser_math_matches_python_math(self):
        for pattern in (
            r'pitchMm\s*=\s*56\.0',
            r'rOuterMm\s*=\s*16\.0',
            r'rHubMm\s*=\s*5\.5',
            r'flightAxialThicknessMm\s*=\s*5\.0',
        ):
            self.assertRegex(self.math_js, pattern)
        self.assertIn('Math.atan((TAU * rBead) / pitch)', self.math_js)
        self.assertIn('pitch * Math.sin', self.math_js)

    def test_javascript_syntax_with_javascriptcore_when_available(self):
        candidates = [shutil.which('jsc'), '/System/Library/Frameworks/JavaScriptCore.framework/Versions/Current/Helpers/jsc']
        jsc = next((candidate for candidate in candidates if candidate and Path(candidate).is_file()), None)
        if jsc is None:
            self.skipTest('JavaScriptCore shell is unavailable')
        for path in (ROOT / 'src' / 'helical-math.js', ROOT / 'src' / 'app.js'):
            with self.subTest(path=path.name):
                script = 'new Function(readFile(%s));' % json.dumps(str(path))
                result = subprocess.run([jsc, '-e', script], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                self.assertEqual(result.returncode, 0, result.stderr.decode('utf-8', 'replace'))

    def test_headless_chrome_load_smoke_when_available(self):
        chrome_path = os.environ.get('CHROME_PATH', '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome')
        if not Path(chrome_path).is_file():
            self.skipTest('Chrome is unavailable for browser smoke test')
        with tempfile.TemporaryDirectory() as temporary:
            url = (ROOT / 'index.html').as_uri()
            result = subprocess.run(
                [
                    chrome_path,
                    '--headless',
                    '--disable-gpu',
                    '--no-first-run',
                    '--disable-extensions',
                    '--user-data-dir=' + temporary,
                    '--virtual-time-budget=1500',
                    '--dump-dom',
                    url,
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=30,
            )
        self.assertEqual(result.returncode, 0)
        dom = result.stdout.decode('utf-8', 'replace')
        errors = result.stderr.decode('utf-8', 'replace')
        self.assertIn('52.94°', dom)
        self.assertIn('TRAPPED POCKETS', dom)
        self.assertNotIn('Uncaught', errors)

    def test_headless_chrome_demo_completion_cancel_and_replay_when_available(self):
        chrome_path = os.environ.get('CHROME_PATH', '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome')
        if not Path(chrome_path).is_file():
            self.skipTest('Chrome is unavailable for interactive browser smoke test')
        injection = r"""
window.addEventListener('load', function () {
  try {
    var demoButton = document.getElementById('demoButton');
    var cancelButton = document.getElementById('cancelDemoButton');
    var status = document.getElementById('demoStatus');
    demoButton.click();
    window.ArchimedesStudioDiagnostics.stepDemo(30);
    document.body.setAttribute('data-complete-status', status.textContent);
    document.body.setAttribute('data-complete-button', demoButton.textContent);
    demoButton.click();
    cancelButton.click();
    document.body.setAttribute('data-cancel-status', status.textContent);
    document.body.setAttribute('data-final-button', demoButton.textContent);
    document.getElementById('exportSvgButton').click();
    document.body.setAttribute('data-export-status', status.textContent);
  } catch (error) {
    document.body.setAttribute('data-test-error', String(error && error.stack || error));
  }
});
"""
        with tempfile.TemporaryDirectory() as temporary:
            temp = Path(temporary)
            (temp / 'src').mkdir()
            (temp / 'injected-smoke.js').write_text(injection, encoding='utf-8')
            html = self.index.replace('</body>', '<script src="injected-smoke.js" defer></script>\n</body>')
            (temp / 'index.html').write_text(html, encoding='utf-8')
            (temp / 'styles.css').write_text(self.css, encoding='utf-8')
            (temp / 'favicon.svg').write_text((ROOT / 'favicon.svg').read_text(encoding='utf-8'), encoding='utf-8')
            (temp / 'src' / 'app.js').write_text(self.app, encoding='utf-8')
            (temp / 'src' / 'helical-math.js').write_text(self.math_js, encoding='utf-8')
            result = subprocess.run(
                [
                    chrome_path,
                    '--headless',
                    '--disable-gpu',
                    '--no-first-run',
                    '--disable-extensions',
                    '--user-data-dir=' + str(temp / 'profile'),
                    '--virtual-time-budget=1500',
                    '--dump-dom',
                    (temp / 'index.html').as_uri(),
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=30,
            )
        self.assertEqual(result.returncode, 0)
        dom = result.stdout.decode('utf-8', 'replace')
        errors = result.stderr.decode('utf-8', 'replace')
        self.assertNotIn('data-test-error=', dom)
        self.assertIn('Judge Demo complete', dom)
        self.assertIn('data-complete-button="Replay 30 s Judge Demo"', dom)
        self.assertIn('data-cancel-status="Judge Demo cancelled', dom)
        self.assertIn('data-final-button="Replay 30 s Judge Demo"', dom)
        self.assertIn('data-export-status="SVG export generated locally', dom)
        self.assertNotIn('Uncaught', errors)

    def test_openscad_reference_is_parametric_and_self_contained(self):
        self.assertIn('module screw_reference()', self.scad)
        self.assertIn('module trough_reference()', self.scad)
        self.assertIn('module stand_reference()', self.scad)
        self.assertIn('beta_crit_deg = atan(2 * PI * r_bead / pitch)', self.scad)
        self.assertIn('stand_angles = [20, 45, 60]', self.scad)
        self.assertIn('flight_taper_start = 10.5', self.scad)
        self.assertIn('flight_full_start = 34.5', self.scad)
        self.assertIn('underside_fillet_width_deg = 126.0', self.scad)
        self.assertNotRegex(self.scad, r'(?m)^\s*(use|include)\s*<')
        self.assertNotIn('http://', self.scad)
        self.assertNotIn('https://', self.scad)
        self.assertEqual(self.scad.count('{'), self.scad.count('}'))

# ---------------------------------------------------------------------------
# Documentation honesty and repository hygiene
# ---------------------------------------------------------------------------


class DocumentationHonestyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.readme_path = ROOT / 'README.md'
        cls.worksheet_path = ROOT / 'INSTRUCTABLES_WORKSHEET.md'
        cls.readme = cls.readme_path.read_text(encoding='utf-8') if cls.readme_path.exists() else ''
        cls.worksheet = cls.worksheet_path.read_text(encoding='utf-8') if cls.worksheet_path.exists() else ''

    def test_required_documents_exist_and_declare_cad_render_only(self):
        self.assertTrue(self.readme_path.is_file())
        self.assertTrue(self.worksheet_path.is_file())
        self.assertIn('CAD-render-only', self.readme)
        self.assertIn('CAD-render-only', self.worksheet)
        self.assertIn('does not claim', self.readme.lower())
        self.assertIn('not a finished contest essay', self.worksheet)

    def test_mit_license_names_aariv_patel_copyright(self):
        license_text = (ROOT / 'LICENSE').read_text(encoding='utf-8')
        self.assertTrue(license_text.startswith('MIT License\n'))
        self.assertIn('Copyright (c) 2026 Aariv Patel', license_text)

    def test_no_fabricated_physical_print_claims(self):
        combined = (self.readme + '\n' + self.worksheet).lower()
        forbidden_fragments = (
            'i have printed these parts',
            'i printed these parts',
            'the printed parts worked',
            'successful physical print',
            'tested print',
            'measured on the printed mechanism',
            'photograph of the actual printed',
            'photo of the actual printed',
            'physically assembled and measured',
        )
        for fragment in forbidden_fragments:
            with self.subTest(fragment=fragment):
                self.assertNotIn(fragment, combined)

    def test_no_pii_or_hardcoded_local_user_paths_in_docs(self):
        combined = self.readme + '\n' + self.worksheet
        self.assertIsNone(re.search(r'[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}', combined))
        doc_path_fragments = ('/' + 'Users' + '/', '/' + 'home' + '/', 'C:' + '\\' + 'Users' + '\\')
        for fragment in doc_path_fragments:
            self.assertNotIn(fragment, combined)

    def test_documents_include_safety_consent_and_no_submission_language(self):
        for needle in ('parent or guardian', 'official rules', 'does not submit', 'not load-rated'):
            self.assertIn(needle, self.readme + '\n' + self.worksheet)
        self.assertIn('INSERT REAL', self.worksheet)
        self.assertIn('Honesty checklist', self.worksheet)

    def test_readme_documents_exact_math_and_verification_scope(self):
        for needle in (
            'atan(2*pi*r_bead/pitch)',
            'beta < atan(2*pi*r_bead/pitch)',
            'pitch*sin(beta)',
            '360',
            'watertight',
            'python3 -m unittest discover -s tests -v',
        ):
            self.assertIn(needle, self.readme)

    def test_no_inverted_critical_angle_formula_remains(self):
        combined = '\n'.join([
            self.readme,
            self.worksheet,
            (ROOT / 'index.html').read_text(encoding='utf-8'),
            (ROOT / 'src' / 'app.js').read_text(encoding='utf-8'),
            (ROOT / 'src' / 'helical-math.js').read_text(encoding='utf-8'),
            (CAD / 'archimedes_screw_reference.scad').read_text(encoding='utf-8'),
        ])
        for forbidden in (
            'atan(pitch/(2*pi*r_outer))',
            'alpha + beta < 90',
            'beta_crit = 90 degrees - alpha',
            '29.119656621123',
            '30 or 40 degree notch',
        ):
            self.assertNotIn(forbidden, combined)

    def test_repository_files_do_not_embed_user_specific_absolute_paths(self):
        scan_suffixes = {'.py', '.js', '.html', '.css', '.md', '.scad', '.json'}
        offenders = []
        for path in ROOT.rglob('*'):
            if '.git' in path.parts or not path.is_file() or path.suffix not in scan_suffixes:
                continue
            text = path.read_text(encoding='utf-8', errors='ignore')
            forbidden = ('/' + 'Users' + '/', '/' + 'home' + '/', 'C:' + '\\' + 'Users' + '\\')
            if any(fragment in text for fragment in forbidden):
                offenders.append(str(path.relative_to(ROOT)))
        self.assertEqual(offenders, [])


if __name__ == '__main__':
    unittest.main()
