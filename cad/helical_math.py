"""Exact helicoid lifting mathematics for ArchimedesScrewLab.

The module is deliberately dependency-free.  Dimensions are millimetres and
angles are degrees at the public API boundary unless a function name says
otherwise.

Angle and trapping convention
-----------------------------
A point on a helical ridge at radius r is parameterized as

    (x, y, z) = (r cos(theta), r sin(theta), pitch * theta / (2*pi)).

Its tangent has axial component pitch/(2*pi) and circumferential component r.
We define alpha as the outer-ridge tangent angle measured from the screw axis,
so

    tan(alpha) = 2*pi*r_outer/pitch.

The bead does not trace the outer ridge.  A nominal 9.6 mm bead resting in the
16.6 mm radius inspection trough has its centre on a track of radius about
16.6 - 4.8 = 11.8 mm.  At radius r the helix slope relative to the
circumferential direction is pitch/(2*pi*r).  Ideal pocket closure requires

    tan(beta) * pitch/(2*pi*r) < 1,

so the critical tilt measured from horizontal is

    beta_crit(r) = atan(2*pi*r/pitch).

Positive pocket trapping is the strict condition beta < beta_crit.  At or
above beta_crit the ideal pocket is no longer closed against downhill spill,
so effective transported lift is defined as zero even though the geometric
expression pitch*sin(beta) still has a value for a perfectly constrained point.
"""

import math

TAU = math.tau if hasattr(math, 'tau') else math.pi * 2.0

# Canonical dimensions used by the CAD generator and browser studio.
PITCH_MM = 56.0
R_OUTER_MM = 16.0
R_HUB_MM = 5.5
FLIGHT_AXIAL_THICKNESS_MM = 5.0
TURNS = 2.0
FLIGHT_LENGTH_MM = PITCH_MM * TURNS
RADIAL_TROUGH_CLEARANCE_MM = 0.60
TROUGH_INNER_RADIUS_MM = R_OUTER_MM + RADIAL_TROUGH_CLEARANCE_MM
BEAD_DIAMETER_MM = 9.6
BEAD_RADIUS_MM = BEAD_DIAMETER_MM * 0.5
BEAD_CENTER_TRACK_RADIUS_MM = TROUGH_INNER_RADIUS_MM - BEAD_RADIUS_MM
MIN_FDM_CLEARANCE_MM = 0.35
MIN_STRUCTURAL_WALL_MM = 2.40

EPSILON = 1.0e-12


def _validate_positive(value, name):
    if not math.isfinite(value) or value <= 0.0:
        raise ValueError(name + ' must be a positive finite number')


def _validate_beta(beta_deg):
    if not math.isfinite(beta_deg) or beta_deg < 0.0 or beta_deg >= 90.0:
        raise ValueError('tilt beta must be in the interval [0, 90) degrees')


def helix_angle_from_axis_rad(pitch_mm=PITCH_MM, r_outer_mm=R_OUTER_MM):
    """Return alpha, the outer-helix tangent angle measured from the axis."""
    _validate_positive(pitch_mm, 'pitch_mm')
    _validate_positive(r_outer_mm, 'r_outer_mm')
    return math.atan((TAU * r_outer_mm) / pitch_mm)


def helix_angle_from_axis_degrees(pitch_mm=PITCH_MM, r_outer_mm=R_OUTER_MM):
    return math.degrees(helix_angle_from_axis_rad(pitch_mm, r_outer_mm))


def critical_tilt_rad(pitch_mm=PITCH_MM, r_bead_mm=BEAD_CENTER_TRACK_RADIUS_MM):
    """Return the radius-dependent critical tilt atan(2*pi*r_bead/pitch)."""
    _validate_positive(pitch_mm, 'pitch_mm')
    _validate_positive(r_bead_mm, 'r_bead_mm')
    return math.atan((TAU * r_bead_mm) / pitch_mm)


def critical_tilt_degrees(pitch_mm=PITCH_MM, r_bead_mm=BEAD_CENTER_TRACK_RADIUS_MM):
    return math.degrees(critical_tilt_rad(pitch_mm, r_bead_mm))


def critical_stall_angle_rad(pitch_mm=PITCH_MM, r_bead_mm=BEAD_CENTER_TRACK_RADIUS_MM):
    """Alias naming the same critical angle by its stall interpretation."""
    return critical_tilt_rad(pitch_mm, r_bead_mm)


def critical_stall_angle_degrees(pitch_mm=PITCH_MM, r_bead_mm=BEAD_CENTER_TRACK_RADIUS_MM):
    """Alias naming the same critical angle by its stall interpretation."""
    return critical_tilt_degrees(pitch_mm, r_bead_mm)


def trapping_margin(beta_deg, pitch_mm=PITCH_MM, r_bead_mm=BEAD_CENTER_TRACK_RADIUS_MM):
    """Return 2*pi*r/pitch - tan(beta); positive means trapped."""
    _validate_beta(beta_deg)
    beta = math.radians(beta_deg)
    return (TAU * r_bead_mm) / pitch_mm - math.tan(beta)


def positive_pocket_trapping(beta_deg, pitch_mm=PITCH_MM, r_bead_mm=BEAD_CENTER_TRACK_RADIUS_MM):
    """True exactly when beta is below the critical helical stall angle."""
    return trapping_margin(beta_deg, pitch_mm, r_bead_mm) > 0.0


def vertical_lift_per_revolution_mm(beta_deg, pitch_mm=PITCH_MM):
    """Geometric elevation gain pitch*sin(beta) for one full revolution."""
    _validate_beta(beta_deg)
    _validate_positive(pitch_mm, 'pitch_mm')
    return pitch_mm * math.sin(math.radians(beta_deg))


def effective_vertical_lift_per_revolution_mm(
    beta_deg,
    pitch_mm=PITCH_MM,
    r_bead_mm=BEAD_CENTER_TRACK_RADIUS_MM,
):
    """Ideal transported lift; zero at/above the pocket-spilling stall angle."""
    if not positive_pocket_trapping(beta_deg, pitch_mm, r_bead_mm):
        return 0.0
    return vertical_lift_per_revolution_mm(beta_deg, pitch_mm)


def pocket_volume_per_turn_mm3(
    pitch_mm=PITCH_MM,
    r_outer_mm=R_OUTER_MM,
    r_hub_mm=R_HUB_MM,
    flight_axial_thickness_mm=FLIGHT_AXIAL_THICKNESS_MM,
    half_trough=True,
):
    """Exact ideal helical-channel control volume for one complete turn.

    In helical coordinates u = theta - 2*pi*z/pitch, a constant-thickness
    single-start flight occupies the same fraction of every annular
    cross-section independent of pitch.  The free full-bore volume per turn is

        pi*(r_outer^2 - r_hub^2) * (pitch - t_eq).

    The demonstrator has a semicircular open inspection trough, so its
    lower-half trapped control volume is exactly half that full-bore volume.
    """
    _validate_positive(pitch_mm, 'pitch_mm')
    _validate_positive(r_outer_mm, 'r_outer_mm')
    _validate_positive(r_hub_mm, 'r_hub_mm')
    _validate_positive(flight_axial_thickness_mm, 'flight_axial_thickness_mm')
    if r_hub_mm >= r_outer_mm:
        raise ValueError('r_hub_mm must be smaller than r_outer_mm')
    if flight_axial_thickness_mm >= pitch_mm:
        raise ValueError('flight thickness must be smaller than pitch')
    annulus_area = math.pi * (r_outer_mm * r_outer_mm - r_hub_mm * r_hub_mm)
    full_turn_volume = annulus_area * (pitch_mm - flight_axial_thickness_mm)
    return full_turn_volume * (0.5 if half_trough else 1.0)


def lifted_volume_per_revolution_mm3(
    beta_deg,
    pitch_mm=PITCH_MM,
    r_outer_mm=R_OUTER_MM,
    r_hub_mm=R_HUB_MM,
    flight_axial_thickness_mm=FLIGHT_AXIAL_THICKNESS_MM,
    r_bead_mm=BEAD_CENTER_TRACK_RADIUS_MM,
):
    """Ideal pocket volume transported per revolution, zero after stall."""
    if not positive_pocket_trapping(beta_deg, pitch_mm, r_bead_mm):
        return 0.0
    return pocket_volume_per_turn_mm3(
        pitch_mm,
        r_outer_mm,
        r_hub_mm,
        flight_axial_thickness_mm,
        half_trough=True,
    )


def lifting_condition_proof(beta_deg, pitch_mm=PITCH_MM, r_bead_mm=BEAD_CENTER_TRACK_RADIUS_MM):
    """Return a deterministic, machine-checkable proof object for one tilt.

    The returned margins expose both equivalent forms of the lifting condition:
    beta < atan(2*pi*r_bead/pitch) and tan(beta) < 2*pi*r_bead/pitch.
    """
    _validate_beta(beta_deg)
    critical_deg = critical_tilt_degrees(pitch_mm, r_bead_mm)
    alpha_outer_deg = helix_angle_from_axis_degrees(pitch_mm, R_OUTER_MM)
    beta = math.radians(beta_deg)
    ratio = (TAU * r_bead_mm) / pitch_mm
    angle_margin = critical_deg - beta_deg
    tangent_margin = ratio - math.tan(beta)
    trapped = tangent_margin > 0.0 and angle_margin > 0.0
    geometric_lift = vertical_lift_per_revolution_mm(beta_deg, pitch_mm)
    return {
        'beta_deg': beta_deg,
        'bead_center_track_radius_mm': r_bead_mm,
        'alpha_from_axis_at_outer_radius_deg': alpha_outer_deg,
        'critical_beta_deg': critical_deg,
        'critical_minus_beta_deg': angle_margin,
        'angle_margin_deg': angle_margin,
        'tan_beta': math.tan(beta),
        'bead_track_circumference_over_pitch': ratio,
        'tangent_margin': tangent_margin,
        'positive_pocket_trapping': trapped,
        'strict_condition_angle': 'beta < atan(2*pi*r_bead/pitch)',
        'strict_condition_tangent': 'tan(beta) < 2*pi*r_bead/pitch',
        'geometric_vertical_lift_per_revolution_mm': geometric_lift,
        'effective_vertical_lift_per_revolution_mm': geometric_lift if trapped else 0.0,
    }


def canonical_model_summary():
    """Return canonical exact-model constants and derived values."""
    critical_bead_deg = critical_tilt_degrees()
    critical_outer_deg = critical_tilt_degrees(r_bead_mm=R_OUTER_MM)
    alpha_deg = helix_angle_from_axis_degrees()
    return {
        'pitch_mm': PITCH_MM,
        'r_outer_mm': R_OUTER_MM,
        'r_hub_mm': R_HUB_MM,
        'flight_axial_thickness_mm': FLIGHT_AXIAL_THICKNESS_MM,
        'turns': TURNS,
        'flight_length_mm': FLIGHT_LENGTH_MM,
        'alpha_from_axis_deg': alpha_deg,
        'nominal_bead_diameter_mm': BEAD_DIAMETER_MM,
        'nominal_bead_radius_mm': BEAD_RADIUS_MM,
        'trough_inner_radius_mm': TROUGH_INNER_RADIUS_MM,
        'bead_center_track_radius_mm': BEAD_CENTER_TRACK_RADIUS_MM,
        'critical_beta_deg': critical_bead_deg,
        'critical_beta_at_flight_tip_deg': critical_outer_deg,
        'critical_tangent_ratio': (TAU * BEAD_CENTER_TRACK_RADIUS_MM) / PITCH_MM,
        'critical_tangent_ratio_at_flight_tip': (TAU * R_OUTER_MM) / PITCH_MM,
        'half_trough_pocket_volume_per_turn_mm3': pocket_volume_per_turn_mm3(half_trough=True),
        'full_bore_pocket_volume_per_turn_mm3': pocket_volume_per_turn_mm3(half_trough=False),
        'min_fdm_clearance_mm': MIN_FDM_CLEARANCE_MM,
        'min_structural_wall_mm': MIN_STRUCTURAL_WALL_MM,
    }


def audit_exact_identities():
    """Validate the exact radius-dependent critical-angle identities numerically."""
    summary = canonical_model_summary()
    tangent_error = abs(
        math.tan(math.radians(summary['critical_beta_deg']))
        - summary['critical_tangent_ratio']
    )
    outer_tangent_error = abs(
        math.tan(math.radians(summary['critical_beta_at_flight_tip_deg']))
        - summary['critical_tangent_ratio_at_flight_tip']
    )
    track_radius_error = abs(
        summary['bead_center_track_radius_mm']
        - (summary['trough_inner_radius_mm'] - summary['nominal_bead_radius_mm'])
    )
    monotonic_error = summary['critical_beta_at_flight_tip_deg'] - summary['critical_beta_deg']
    if (
        tangent_error > 1.0e-10
        or outer_tangent_error > 1.0e-10
        or track_radius_error > EPSILON
        or monotonic_error <= 0.0
    ):
        raise AssertionError('critical helicoid identity audit failed')
    return {
        'tangent_error': tangent_error,
        'outer_tangent_error': outer_tangent_error,
        'track_radius_error_mm': track_radius_error,
        'flight_tip_minus_nominal_bead_critical_deg': monotonic_error,
    }
