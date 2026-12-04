# Instructables student-authored planning worksheet

This is a student-authored planning worksheet, **not a finished contest essay**. Use it to plan original Instructables text in the student's own voice. Do not paste generated prose into an entry.

Current repository status: **CAD-render-only**. The CAD, math, tests, and browser simulation exist. A physical print is not claimed. Every photo, measurement, assembly note, and print-result statement must remain blank or be removed until it is true.

Contest target noted in the project brief: Instructables **Made with Math**, deadline **January 25, 2027**. Before entering, the student and parent or guardian must read the current official rules directly and confirm eligibility, deadlines, judging criteria, consent steps, safety requirements, and prize terms.

## Student prompt bullets

- In my own words, an Archimedes screw is interesting because ______.
- The screw surface reminds me of a ramp because ______.
- I know the outer helix tangent has axial component ______ and circumferential component ______.
- In this project the angle alpha is measured from ______.
- The exact equation I can explain at a whiteboard is ______.
- The critical tilt angle is `atan(2*pi*r_bead/pitch)` because ______.
- The two equivalent trapping tests are ______ and ______.
- At the nominal-bead critical angle of about 52.94 degrees, the pocket is marginal because ______.
- I know the 20 degree notch traps beads in the ideal model because ______.
- I know the 45 degree notch still transports beads and the 60 degree notch spills beads in the ideal model because ______.
- The geometric lift per revolution is `pitch*sin(beta)`; in my own words that means ______.
- Effective transported lift becomes zero at stall because ______.
- The ideal pocket control volume formula is ______.
- The difference between geometric control volume and real bead-fill volume is ______.
- One thing the animation shows clearly is ______.
- One thing the plot shows clearly is ______.
- One limitation of the rigid-pocket idealization is ______.
- One tradeoff of a large-pitch screw is ______.
- One tradeoff of a small-radius screw is ______.
- The shaft diameter I measured after printing was ______ mm.
- The journal saddle diameter I measured after printing was ______ mm.
- The trough inner width I measured after printing was ______ mm.
- The flight outer diameter I measured after printing was ______ mm.
- The tool I used to measure those dimensions was ______.
- The measured radial screw/trough clearance was ______ mm.
- I know this measurement is real because I measured it by ______.
- The notch angle I checked physically was ______ degrees, measured by ______.
- My first failed or surprising print was ______ because ______.
- I fixed or plan to fix that problem by ______.
- One safety rule I followed while printing and assembling was ______.
- One thing I would redesign next is ______.
- A visitor interaction I want judges to try is ______.
- The parent-consent requirements checked for this entry are ______.
- Every blank completed in the student's own words before submission: ______.

## Real photo placeholders

Use only real photographs taken of the actual printed mechanism and real test setup. Do not use stock photos. Do not use generated images. Do not imply a photo exists before it has been taken.

[INSERT REAL PRINTED ARCHIMEDES SCREW PHOTO 1]

Caption prompt: This photo shows the complete printed screw, trough, and stand because ______.

[INSERT REAL PRINTED ARCHIMEDES SCREW PHOTO 2]

Caption prompt: This close-up shows the shaft sitting in an open journal saddle because ______.

[INSERT REAL PRINTED ARCHIMEDES SCREW PHOTO 3]

Caption prompt: This photo shows beads at the 20 degree notch because ______.

[INSERT REAL PRINTED ARCHIMEDES SCREW PHOTO 4]

Caption prompt: This photo shows beads spilling at the 60 degree notch because ______.

## Build notes to write in the student's voice

- Printer model used: ______.
- Filament material and color used: ______.
- Layer height used: ______.
- Slicer changes from the suggested starting point: ______.
- Whether supports were actually needed: ______.
- First shaft/journal test-fit result: ______.
- First screw/trough clearance result: ______.
- First stand notch test result: ______.
- Assembly order that worked best: ______.
- Any sanding, reaming, or lubrication actually performed: ______.
- Whether the open journal saddles retained the shaft well enough: ______.
- Bead or marble diameter actually used: ______.
- What a judge can operate in the 30-second demo: ______.
- What changed between the simulation and the physical print: ______.

## Math explanation outline

1. Draw the screw axis, outer radius, pitch, and one complete helical turn.
2. Write the helical point as `(r cos(theta), r sin(theta), pitch theta/(2 pi))`.
3. Identify the axial component `pitch/(2 pi)` and circumferential component `r`.
4. Define alpha from the screw axis and write `tan(alpha) = 2 pi r/pitch`.
5. Write the bead-centre track radius as trough inner radius minus bead radius.
6. Derive `tan(beta_crit) = 2 pi r_bead/pitch` from the pocket-closure inequality.
7. Explain why the inequality is strict: equality is marginal, not positive trapping.
8. Write `pitch*sin(beta)` and calculate it at 20, 45, and 60 degrees.
9. Explain why effective transported lift is set to zero at and above stall in the ideal model.
10. Derive the half-trough pocket control volume and compare it with the measured bead volume only after real beads are measured.

## Honesty checklist

- [ ] I printed the parts before adding final photos or physical results.
- [ ] I measured real printed parts before quoting clearances, angles, friction, or error.
- [ ] I did not fabricate photos, measurements, test results, or quotes.
- [ ] I wrote the final explanation myself.
- [ ] A parent or guardian reviewed consent and safety requirements.
- [ ] I understand that this repository does not submit the entry.
- [ ] I removed or corrected every placeholder that does not describe a real completed build.
