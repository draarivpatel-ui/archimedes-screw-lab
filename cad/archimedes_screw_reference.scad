// ArchimedesScrewLab OpenSCAD reference model.
// Parametric CAD reference only: canonical STLs in this repository are generated
// deterministically by generate_archimedes_screw.py.  Units are millimetres.
// No external libraries, includes, fonts, images, or network resources are used.

part = "assembly"; // "assembly", "screw", "trough", or "stand"
$fn = 96;

// Canonical helicoid dimensions.
pitch = 56.0;
r_outer = 16.0;
r_hub = 5.5;
flight_t = 5.0;
turns = 2.0;
flight_start = 16.0;
flight_length = pitch * turns;
flight_end = flight_start + flight_length;
flight_taper_start = 10.5;
flight_full_start = 34.5;
underside_fillet_width_deg = 126.0;
screw_height = 160.0;
knob_blend_start = 136.0;
knob_full_start = 150.0;
knob_base_radius = 16.5;
knob_scallop_amplitude = 1.0;
knob_scallops = 12;

// Exact critical-angle relations:
// alpha = atan(2*pi*r_outer/pitch), measured from the screw axis.
// The nominal bead centre tracks at trough_inner_radius - 4.8 mm, and
// beta_crit = atan(2*pi*r_bead/pitch) for that track radius.
bead_radius = 4.8;
r_bead = r_outer + 0.60 - bead_radius;
alpha_deg = atan(2 * PI * r_outer / pitch);
beta_crit_deg = atan(2 * PI * r_bead / pitch);
echo(alpha_from_axis_deg=alpha_deg, critical_beta_deg=beta_crit_deg, bead_track_radius_mm=r_bead);

// Trough dimensions.
trough_length = 132.0;
trough_inner_radius = r_outer + 0.60;
trough_wall = 3.2;
trough_center_z = trough_inner_radius + trough_wall;
trough_top_lip = 4.0;
trough_outer_half_width = trough_inner_radius + trough_wall;
trough_outer_height = trough_center_z + trough_top_lip;
bearing_thickness = 6.0;
bearing_half_width = 23.0;
bearing_height = 29.0;
bearing_radius = r_hub + 0.50;

// Stand dimensions.
stand_base_length = 150.0;
stand_base_width = 64.0;
stand_base_thickness = 4.0;
stand_post_depth = 50.0;
stand_post_width = 12.4;
stand_high_post_width = 18.0;
stand_groove_width = bearing_thickness + 0.8;
stand_groove_depth = 5.0;
stand_post_bottom = 3.2;
stand_low_x = 16.0;
stand_low_z = 24.0;
stand_span = trough_length - bearing_thickness;
stand_angles = [20, 45, 60];
function tilted_groove_width(angle) = bearing_thickness/cos(angle) + 0.8;

// Screw polyhedron meshing controls.  This mirrors the Python radially
// star-shaped reference surface closely enough for design inspection.
theta_segments = 192;
z_steps = 320;
z_step = screw_height / z_steps;

function clamp01(x) = min(1, max(0, x));
function smoothstep01(x) = let(xx=clamp01(x)) xx*xx*(3-2*xx);
function blade_axial_envelope(z) =
    (z <= flight_taper_start || z >= flight_end) ? 0 :
    min(clamp01((z-flight_taper_start)/(flight_full_start-flight_taper_start)), smoothstep01((flight_end-z)/2.0));
function z_ramp_plateau(z, start, full_start) =
    z <= start ? 0 : z >= full_start ? 1 : clamp01((z-start)/(full_start-start));
function wrap180(d) = d - 360*floor((d+180)/360);
function angular_profile(delta, half_width, edge_width) =
    delta < 0 ?
        (-delta >= half_width ? 0 :
         -delta <= half_width-edge_width ? 1 :
         smoothstep01((half_width+delta)/edge_width)) :
    delta <= half_width-edge_width ? 1 :
    delta >= half_width-edge_width + underside_fillet_width_deg ? 0 :
    1 - (delta-(half_width-edge_width))/underside_fillet_width_deg;

function screw_radius(theta, z) =
    let(zenv=blade_axial_envelope(z),
        phase=360*(z-flight_start)/pitch,
        half_width=180*flight_t/pitch,
        edge_width=half_width*0.24,
        prof=angular_profile(wrap180(theta-phase), half_width, edge_width),
        blade=r_hub+(r_outer-r_hub)*prof,
        helical=r_hub+(blade-r_hub)*zenv,
        kenv=z_ramp_plateau(z, knob_blend_start, knob_full_start),
        scalloped=knob_base_radius+knob_scallop_amplitude*cos(knob_scallops*theta),
        knob=r_hub+(scalloped-r_hub)*kenv)
    max(r_hub, helical, knob);

function screw_point(theta, z) =
    let(r=screw_radius(theta,z)) [r*cos(theta), r*sin(theta), z];
function vindex(zi, ti) = zi*theta_segments + ((ti+theta_segments)%theta_segments);

screw_grid_points = [
    for (zi=[0:z_steps], ti=[0:theta_segments-1])
        screw_point(360*ti/theta_segments, zi*z_step)
];
bottom_center_index = (z_steps+1)*theta_segments;
top_center_index = bottom_center_index + 1;
screw_points = concat(screw_grid_points, [[0,0,0], [0,0,screw_height]]);
screw_faces_a = [
    for (zi=[0:z_steps-1], ti=[0:theta_segments-1])
        [vindex(zi,ti), vindex(zi,ti+1), vindex(zi+1,ti+1)]
];
screw_faces_b = [
    for (zi=[0:z_steps-1], ti=[0:theta_segments-1])
        [vindex(zi,ti), vindex(zi+1,ti+1), vindex(zi+1,ti)]
];
screw_bottom_faces = [
    for (ti=[0:theta_segments-1])
        [bottom_center_index, vindex(0,ti+1), vindex(0,ti)]
];
screw_top_faces = [
    for (ti=[0:theta_segments-1])
        [top_center_index, vindex(z_steps,ti), vindex(z_steps,ti+1)]
];
screw_faces = concat(screw_faces_a, screw_faces_b, screw_bottom_faces, screw_top_faces);

module screw_reference() {
    polyhedron(points=screw_points, faces=screw_faces, convexity=8);
}

// Compensated semicircular open U profile in [y,z] coordinates.  The polygon
// radius is enlarged so chord midpoints preserve nominal inner clearance.
arc_segments = 96;
arc_step = 180/arc_segments;
function poly_radius(r) = r/cos(arc_step/2);
function u_profile(center_z, inner_r, outer_half_w, outer_top) =
    let(rp=poly_radius(inner_r))
    concat(
        [[-outer_half_w,0], [outer_half_w,0], [outer_half_w,outer_top],
         [rp,outer_top], [rp,center_z]],
        [for (ai=[1:arc_segments])
            let(a=-arc_step*ai) [rp*cos(a), center_z+rp*sin(a)]],
        [[-rp,outer_top], [-outer_half_w,outer_top]]
    );

// Extrude a [y,z] profile along world X using an axis-permutation matrix.
module x_extruded_profile(profile, length) {
    multmatrix(m=[[0,0,1,0],[1,0,0,0],[0,1,0,0],[0,0,0,1]])
        linear_extrude(height=length, convexity=8)
            polygon(points=profile, convexity=8);
}

module trough_reference() {
    union() {
        x_extruded_profile(
            u_profile(trough_center_z, trough_inner_radius, trough_outer_half_width, trough_outer_height),
            trough_length
        );
        bearing_profile = u_profile(
            trough_center_z,
            bearing_radius,
            bearing_half_width,
            bearing_height
        );
        x_extruded_profile(bearing_profile, bearing_thickness);
        translate([trough_length-bearing_thickness,0,0])
            x_extruded_profile(bearing_profile, bearing_thickness);
    }
}

module notch_post(x_center, notch_z, post_width=stand_post_width, groove_width=stand_groove_width) {
    y0 = (stand_base_width-stand_post_depth)/2;
    z_top = notch_z + stand_groove_depth;
    difference() {
        translate([x_center-post_width/2, y0, stand_post_bottom])
            cube([post_width, stand_post_depth, z_top-stand_post_bottom]);
        translate([x_center-groove_width/2, y0-0.5, notch_z])
            cube([groove_width, stand_post_depth+1.0, stand_groove_depth+1.0]);
    }
}

// Extrude an [x,z] profile along world Y using an axis-permutation matrix.
module y_extruded_xz_profile(profile, depth, y0) {
    // local polygon x -> world x, local polygon y -> world z, local extrusion
    // z -> negative world Y.  The final translation places the positive-depth
    // interval at [y0, y0+depth] while preserving a right-handed transform.
    translate([0,y0+depth,0])
    multmatrix(m=[[1,0,0,0],[0,0,-1,0],[0,1,0,0],[0,0,0,1]])
        linear_extrude(height=depth, convexity=8)
            polygon(points=profile, convexity=8);
}

module indexed_high_posts() {
    for (angle = stand_angles) {
        notch_post(
            stand_low_x + stand_span*cos(angle),
            stand_low_z + stand_span*sin(angle),
            stand_high_post_width,
            tilted_groove_width(angle)
        );
    }
}

module high_post_brace() {
    xs = [for (angle = stand_angles) stand_low_x + stand_span*cos(angle)];
    x0 = min(xs) - stand_high_post_width/2 - 2.0;
    x1 = max(xs) + stand_high_post_width/2 + 2.0;
    y0 = (stand_base_width-stand_post_depth)/2;
    translate([x0, y0, stand_post_bottom])
        cube([x1-x0, stand_post_depth, 20.0-stand_post_bottom]);
}

module stand_reference() {
    union() {
        cube([stand_base_length, stand_base_width, stand_base_thickness]);
        notch_post(stand_low_x, stand_low_z);
        high_post_brace();
        indexed_high_posts();
    }
}

module assembly_reference() {
    // Untilted coaxial CAD assembly.  The print-oriented screw has its axis on
    // +Z; rotating +90 degrees about Y maps that axis onto the trough's +X axis.
    // screw_z = trough_x + 4 mm, matching dimensions.json.
    color([0.20,0.45,0.95]) {
        translate([-4.0,0,trough_center_z])
            rotate([0,90,0])
                screw_reference();
        trough_reference();
    }
    translate([0,82,0]) stand_reference();
}

if (part == "screw") {
    screw_reference();
} else if (part == "trough") {
    trough_reference();
} else if (part == "stand") {
    stand_reference();
} else {
    assembly_reference();
}
