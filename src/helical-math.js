/* ArchimedesScrewLab exact helicoid mathematics.
   Dependency-free classic browser script; exposes window.ArchimedesMath. */
(function () {
  'use strict';

  const TAU = Math.PI * 2;
  const pitchMm = 56.0;
  const rOuterMm = 16.0;
  const rHubMm = 5.5;
  const flightAxialThicknessMm = 5.0;
  const turns = 2.0;
  const troughInnerRadiusMm = rOuterMm + 0.60;
  const beadDiameterMm = 9.6;
  const beadRadiusMm = beadDiameterMm * 0.5;
  const beadCenterTrackRadiusMm = troughInnerRadiusMm - beadRadiusMm;

  function degToRad(degrees) {
    return degrees * Math.PI / 180;
  }

  function radToDeg(radians) {
    return radians * 180 / Math.PI;
  }

  function assertBeta(betaDeg) {
    if (!Number.isFinite(betaDeg) || betaDeg < 0 || betaDeg >= 90) {
      throw new RangeError('tilt beta must be in [0, 90) degrees');
    }
  }

  function alphaFromAxisDeg(pitch = pitchMm, rOuter = rOuterMm) {
    return radToDeg(Math.atan((TAU * rOuter) / pitch));
  }

  function criticalTiltDeg(pitch = pitchMm, rBead = beadCenterTrackRadiusMm) {
    return radToDeg(Math.atan((TAU * rBead) / pitch));
  }

  function trappingMargin(betaDeg, pitch = pitchMm, rBead = beadCenterTrackRadiusMm) {
    assertBeta(betaDeg);
    return (TAU * rBead) / pitch - Math.tan(degToRad(betaDeg));
  }

  function positivePocketTrapping(betaDeg, pitch = pitchMm, rBead = beadCenterTrackRadiusMm) {
    return trappingMargin(betaDeg, pitch, rBead) > 0;
  }

  function verticalLiftPerRevolutionMm(betaDeg, pitch = pitchMm) {
    assertBeta(betaDeg);
    return pitch * Math.sin(degToRad(betaDeg));
  }

  function effectiveVerticalLiftPerRevolutionMm(betaDeg, pitch = pitchMm, rBead = beadCenterTrackRadiusMm) {
    return positivePocketTrapping(betaDeg, pitch, rBead)
      ? verticalLiftPerRevolutionMm(betaDeg, pitch)
      : 0;
  }

  function pocketVolumePerTurnMm3(
    pitch = pitchMm,
    rOuter = rOuterMm,
    rHub = rHubMm,
    thickness = flightAxialThicknessMm,
    halfTrough = true
  ) {
    const annulus = Math.PI * (rOuter * rOuter - rHub * rHub);
    const full = annulus * (pitch - thickness);
    return halfTrough ? full * 0.5 : full;
  }

  function liftedVolumePerRevolutionMm3(betaDeg) {
    return positivePocketTrapping(betaDeg) ? pocketVolumePerTurnMm3() : 0;
  }

  function proof(betaDeg) {
    assertBeta(betaDeg);
    const critical = criticalTiltDeg();
    const ratio = (TAU * beadCenterTrackRadiusMm) / pitchMm;
    const tangentMargin = ratio - Math.tan(degToRad(betaDeg));
    const angleMargin = critical - betaDeg;
    const trapped = tangentMargin > 0 && angleMargin > 0;
    return {
      betaDeg,
      beadCenterTrackRadiusMm,
      alphaFromAxisAtOuterRadiusDeg: alphaFromAxisDeg(),
      criticalBetaDeg: critical,
      criticalMinusBetaDeg: angleMargin,
      angleMarginDeg: angleMargin,
      tanBeta: Math.tan(degToRad(betaDeg)),
      beadTrackCircumferenceOverPitch: ratio,
      tangentMargin,
      positivePocketTrapping: trapped,
      geometricLiftMm: verticalLiftPerRevolutionMm(betaDeg),
      effectiveLiftMm: trapped ? verticalLiftPerRevolutionMm(betaDeg) : 0,
      effectiveVolumeMm3: trapped ? pocketVolumePerTurnMm3() : 0,
    };
  }

  const critical = criticalTiltDeg();
  const alpha = alphaFromAxisDeg();

  window.ArchimedesMath = Object.freeze({
    TAU,
    pitchMm,
    rOuterMm,
    rHubMm,
    flightAxialThicknessMm,
    turns,
    troughInnerRadiusMm,
    beadDiameterMm,
    beadRadiusMm,
    beadCenterTrackRadiusMm,
    flightLengthMm: pitchMm * turns,
    criticalTiltDegValue: critical,
    criticalTiltAtFlightTipDegValue: criticalTiltDeg(pitchMm, rOuterMm),
    alphaFromAxisDegValue: alpha,
    alphaFromAxisDeg,
    criticalTiltDeg,
    trappingMargin,
    positivePocketTrapping,
    verticalLiftPerRevolutionMm,
    effectiveVerticalLiftPerRevolutionMm,
    pocketVolumePerTurnMm3,
    liftedVolumePerRevolutionMm3,
    proof,
  });
}());
