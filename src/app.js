/* ArchimedesScrewLab offline canvas studio.
   Classic dependency-free browser script; no network or external assets. */
(function () {
  'use strict';

  const M = window.ArchimedesMath;
  if (!M) {
    return;
  }

  const LOGICAL_SCENE = { width: 1120, height: 620 };
  const LOGICAL_PLOT = { width: 1120, height: 520 };
  const TROUGH_LENGTH_MM = 132;
  const SCREW_X_MIN = -4;
  const SCREW_X_MAX = 156;
  const FLIGHT_X0 = 12;
  const FLIGHT_X1 = 124;
  const TROUGH_INNER_RADIUS_MM = 16.6;
  const BEAD_RADIUS_MM = 4.8;
  const CRITICAL = M.criticalTiltDegValue;

  const els = {
    scene: document.getElementById('sceneCanvas'),
    plot: document.getElementById('plotCanvas'),
    betaSlider: document.getElementById('betaSlider'),
    betaOutput: document.getElementById('betaOutput'),
    speedSlider: document.getElementById('speedSlider'),
    speedOutput: document.getElementById('speedOutput'),
    playPauseButton: document.getElementById('playPauseButton'),
    resetButton: document.getElementById('resetButton'),
    demoButton: document.getElementById('demoButton'),
    cancelDemoButton: document.getElementById('cancelDemoButton'),
    exportSvgButton: document.getElementById('exportSvgButton'),
    plotExportButton: document.getElementById('plotExportButton'),
    demoProgress: document.getElementById('demoProgress'),
    demoStatus: document.getElementById('demoStatus'),
    trapBanner: document.getElementById('trapBanner'),
    criticalBadge: document.getElementById('criticalBadge'),
    betaReadout: document.getElementById('betaReadout'),
    criticalReadout: document.getElementById('criticalReadout'),
    marginReadout: document.getElementById('marginReadout'),
    liftReadout: document.getElementById('liftReadout'),
    effectiveLiftReadout: document.getElementById('effectiveLiftReadout'),
    volumeReadout: document.getElementById('volumeReadout'),
    liftedReadout: document.getElementById('liftedReadout'),
    spilledReadout: document.getElementById('spilledReadout'),
    presetButtons: Array.prototype.slice.call(document.querySelectorAll('.preset')),
  };

  if (!els.scene || !els.plot) {
    return;
  }

  const sceneCtx = els.scene.getContext('2d');
  const plotCtx = els.plot.getContext('2d');

  const state = {
    beta: 20,
    speed: 0.24,
    playing: true,
    rotation: 0,
    beads: [],
    nextBeadId: 1,
    spawnTimer: 0,
    lifted: 0,
    spilled: 0,
    lastTimestamp: null,
    demo: {
      active: false,
      elapsed: 0,
      phase: -1,
      completed: false,
    },
  };

  function clamp(value, low, high) {
    return Math.min(high, Math.max(low, value));
  }

  function fmt(value, digits) {
    return Number(value).toFixed(digits === undefined ? 2 : digits);
  }

  function noise(id, salt) {
    const x = Math.sin(id * 127.1 + salt * 311.7) * 43758.5453123;
    return x - Math.floor(x);
  }

  function fitCanvas(canvas, logical) {
    const cssWidth = canvas.clientWidth || logical.width;
    const ratioX = cssWidth / logical.width;
    const cssHeight = cssWidth * logical.height / logical.width;
    const dpr = window.devicePixelRatio || 1;
    const backingWidth = Math.max(1, Math.round(cssWidth * dpr));
    const backingHeight = Math.max(1, Math.round(cssHeight * dpr));
    if (canvas.width !== backingWidth || canvas.height !== backingHeight) {
      canvas.width = backingWidth;
      canvas.height = backingHeight;
      canvas.style.height = cssHeight + 'px';
    }
    const ctx = canvas.getContext('2d');
    ctx.setTransform(backingWidth / logical.width, 0, 0, backingHeight / logical.height, 0, 0);
    return ctx;
  }

  function fitCanvases() {
    fitCanvas(els.scene, LOGICAL_SCENE);
    fitCanvas(els.plot, LOGICAL_PLOT);
  }

  function sceneLayout() {
    const beta = state.beta * Math.PI / 180;
    const span = SCREW_X_MAX - SCREW_X_MIN;
    const horizontal = span * Math.cos(beta) + 56;
    const vertical = span * Math.sin(beta) + 78;
    const scale = clamp(
      Math.min((LOGICAL_SCENE.width - 170) / horizontal, (LOGICAL_SCENE.height - 145) / vertical),
      2.05,
      4.7
    );
    return {
      scale,
      originX: 88,
      originY: LOGICAL_SCENE.height - 92,
      ux: Math.cos(beta),
      uy: -Math.sin(beta),
      nx: Math.sin(beta),
      ny: Math.cos(beta),
    };
  }

  function axisPoint(layout, x, offset) {
    return {
      x: layout.originX + layout.ux * x * layout.scale + layout.nx * offset * layout.scale,
      y: layout.originY + layout.uy * x * layout.scale + layout.ny * offset * layout.scale,
    };
  }

  function line(ctx, a, b, color, width, cap) {
    ctx.save();
    ctx.strokeStyle = color;
    ctx.lineWidth = width;
    ctx.lineCap = cap || 'round';
    ctx.beginPath();
    ctx.moveTo(a.x, a.y);
    ctx.lineTo(b.x, b.y);
    ctx.stroke();
    ctx.restore();
  }

  function pathLine(ctx, points, color, width, dash) {
    if (!points.length) {
      return;
    }
    ctx.save();
    ctx.strokeStyle = color;
    ctx.lineWidth = width;
    ctx.lineJoin = 'round';
    ctx.lineCap = 'round';
    if (dash) {
      ctx.setLineDash(dash);
    }
    ctx.beginPath();
    ctx.moveTo(points[0].x, points[0].y);
    for (let index = 1; index < points.length; index += 1) {
      ctx.lineTo(points[index].x, points[index].y);
    }
    ctx.stroke();
    ctx.restore();
  }

  function drawText(ctx, text, x, y, color, size, align, weight) {
    ctx.save();
    ctx.fillStyle = color;
    ctx.font = (weight || 600) + ' ' + size + 'px ui-sans-serif, system-ui, -apple-system, Segoe UI, sans-serif';
    ctx.textAlign = align || 'left';
    ctx.textBaseline = 'middle';
    ctx.fillText(text, x, y);
    ctx.restore();
  }

  function drawSceneBackground(ctx) {
    const gradient = ctx.createLinearGradient(0, 0, 0, LOGICAL_SCENE.height);
    gradient.addColorStop(0, '#06111f');
    gradient.addColorStop(1, '#020617');
    ctx.fillStyle = gradient;
    ctx.fillRect(0, 0, LOGICAL_SCENE.width, LOGICAL_SCENE.height);

    ctx.save();
    ctx.strokeStyle = 'rgba(148, 163, 184, 0.075)';
    ctx.lineWidth = 1;
    for (let x = 40; x < LOGICAL_SCENE.width; x += 48) {
      ctx.beginPath();
      ctx.moveTo(x, 0);
      ctx.lineTo(x, LOGICAL_SCENE.height);
      ctx.stroke();
    }
    for (let y = 32; y < LOGICAL_SCENE.height; y += 48) {
      ctx.beginPath();
      ctx.moveTo(0, y);
      ctx.lineTo(LOGICAL_SCENE.width, y);
      ctx.stroke();
    }
    ctx.restore();
  }

  function drawEndPlate(ctx, layout, xCenter, widthMm, label) {
    const bottom = axisPoint(layout, xCenter - widthMm / 2, -20.5);
    const top = axisPoint(layout, xCenter + widthMm / 2, 20.5);
    ctx.save();
    ctx.strokeStyle = 'rgba(251, 191, 36, 0.42)';
    ctx.lineWidth = Math.max(2, widthMm * layout.scale * 0.42);
    ctx.lineCap = 'butt';
    ctx.beginPath();
    ctx.moveTo(bottom.x, bottom.y);
    ctx.lineTo(top.x, top.y);
    ctx.stroke();
    ctx.restore();
    if (label) {
      const p = axisPoint(layout, xCenter, -27);
      drawText(ctx, label, p.x, p.y, 'rgba(251, 191, 36, 0.82)', 12, 'center', 800);
    }
  }

  function drawTrough(ctx, layout) {
    const a = axisPoint(layout, 0, 0);
    const b = axisPoint(layout, TROUGH_LENGTH_MM, 0);
    line(ctx, a, b, 'rgba(251, 191, 36, 0.10)', TROUGH_INNER_RADIUS_MM * 2 * layout.scale, 'round');
    line(ctx, a, b, 'rgba(251, 191, 36, 0.18)', (TROUGH_INNER_RADIUS_MM * 2 + 5.8) * layout.scale, 'round');

    const offsets = [-TROUGH_INNER_RADIUS_MM, TROUGH_INNER_RADIUS_MM];
    offsets.forEach(function (offset) {
      line(
        ctx,
        axisPoint(layout, 0, offset),
        axisPoint(layout, TROUGH_LENGTH_MM, offset),
        'rgba(251, 191, 36, 0.66)',
        Math.max(2, 0.75 * layout.scale),
        'round'
      );
    });

    drawEndPlate(ctx, layout, 3, 6, 'front journal');
    drawEndPlate(ctx, layout, 129, 6, 'rear journal');

    const low = axisPoint(layout, 0, -23);
    drawText(ctx, 'open half-round inspection trough', low.x, low.y, 'rgba(251, 191, 36, 0.84)', 13, 'left', 800);
  }

  function helicalOffset(x, phase) {
    const s = x - FLIGHT_X0;
    return 15.2 * Math.sin((Math.PI * 2 * s / M.pitchMm) - state.rotation + phase);
  }

  function drawScrew(ctx, layout) {
    const shaftA = axisPoint(layout, SCREW_X_MIN, 0);
    const shaftB = axisPoint(layout, SCREW_X_MAX, 0);
    line(ctx, shaftA, shaftB, 'rgba(96, 165, 250, 0.72)', 11 * layout.scale * 0.58, 'round');
    line(ctx, shaftA, shaftB, 'rgba(191, 219, 254, 0.36)', 2.2, 'round');

    // Two projected helical ridge curves; their sinusoidal motion is the exact
    // orthographic side projection of a rotating circular helix.
    [-0.72, 0.72].forEach(function (lateralBias, curveIndex) {
      const points = [];
      const samples = 180;
      for (let index = 0; index <= samples; index += 1) {
        const x = FLIGHT_X0 + (FLIGHT_X1 - FLIGHT_X0) * index / samples;
        const offset = helicalOffset(x, curveIndex * Math.PI) + lateralBias;
        points.push(axisPoint(layout, x, offset));
      }
      pathLine(ctx, points, curveIndex === 0 ? 'rgba(103, 232, 249, 0.92)' : 'rgba(59, 130, 246, 0.72)', Math.max(3, layout.scale * 1.05));
    });

    // Cross-ties make the screw rotation visible without pretending to be a CAD render.
    for (let index = 0; index <= 28; index += 1) {
      const x = FLIGHT_X0 + (FLIGHT_X1 - FLIGHT_X0) * index / 28;
      const offset = helicalOffset(x, 0);
      line(ctx, axisPoint(layout, x, 0), axisPoint(layout, x, offset), 'rgba(103, 232, 249, 0.20)', Math.max(1, layout.scale * 0.32), 'butt');
    }

    const knobA = axisPoint(layout, 132, 0);
    const knobB = axisPoint(layout, 156, 0);
    line(ctx, knobA, knobB, 'rgba(96, 165, 250, 0.92)', 17.5 * layout.scale * 0.72, 'round');
    const knobLabel = axisPoint(layout, 148, -25);
    drawText(ctx, 'scalloped crank knob', knobLabel.x, knobLabel.y, 'rgba(191, 219, 254, 0.82)', 13, 'center', 800);
  }

  function drawHeightGauge(ctx, layout) {
    const lift = M.verticalLiftPerRevolutionMm(state.beta);
    const x = 54;
    const y0 = LOGICAL_SCENE.height - 82;
    const y1 = y0 - lift * layout.scale;
    ctx.save();
    ctx.strokeStyle = 'rgba(110, 231, 183, 0.65)';
    ctx.fillStyle = 'rgba(110, 231, 183, 0.88)';
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.moveTo(x, y0);
    ctx.lineTo(x, y1);
    ctx.stroke();
    ctx.beginPath();
    ctx.moveTo(x, y1);
    ctx.lineTo(x - 5, y1 + 10);
    ctx.lineTo(x + 5, y1 + 10);
    ctx.closePath();
    ctx.fill();
    ctx.restore();
    drawText(ctx, 'pitch·sin(β) per rev', x + 12, y0 - 12, 'rgba(110, 231, 183, 0.8)', 12, 'left', 800);
    drawText(ctx, fmt(lift, 2) + ' mm', x + 12, y0 - 32, 'rgba(226, 232, 240, 0.9)', 13, 'left', 900);
  }

  function drawBeads(ctx, layout, trapped, nearCritical) {
    state.beads.forEach(function (bead) {
      const p = axisPoint(layout, bead.x, bead.offset);
      const radius = BEAD_RADIUS_MM * layout.scale;
      const gradient = ctx.createRadialGradient(p.x - radius * 0.35, p.y - radius * 0.42, radius * 0.1, p.x, p.y, radius);
      if (trapped) {
        gradient.addColorStop(0, '#ffffff');
        gradient.addColorStop(0.38, '#dbeafe');
        gradient.addColorStop(1, '#38bdf8');
      } else if (nearCritical) {
        gradient.addColorStop(0, '#fff7ed');
        gradient.addColorStop(0.45, '#fde68a');
        gradient.addColorStop(1, '#f97316');
      } else {
        gradient.addColorStop(0, '#fff1f2');
        gradient.addColorStop(0.45, '#fda4af');
        gradient.addColorStop(1, '#e11d48');
      }
      ctx.save();
      ctx.shadowColor = trapped ? 'rgba(56, 189, 248, 0.48)' : 'rgba(251, 113, 133, 0.42)';
      ctx.shadowBlur = 14;
      ctx.fillStyle = gradient;
      ctx.beginPath();
      ctx.arc(p.x, p.y, radius, 0, Math.PI * 2);
      ctx.fill();
      ctx.shadowBlur = 0;
      ctx.strokeStyle = 'rgba(255,255,255,0.72)';
      ctx.lineWidth = 1.4;
      ctx.stroke();
      ctx.restore();
    });
  }

  function drawOverlay(ctx, layout, trapped, margin) {
    drawText(ctx, 'βcrit − β = ' + fmt(CRITICAL - state.beta, 2) + '°', 32, 36, 'rgba(226,232,240,0.9)', 18, 'left', 900);
    drawText(ctx, 'tan(β) margin = ' + fmt(margin, 4), 32, 62, margin > 0 ? 'rgba(110,231,183,0.9)' : 'rgba(251,113,133,0.9)', 14, 'left', 800);

    const directionA = axisPoint(layout, 42, -24);
    const directionB = axisPoint(layout, 74, -24);
    line(ctx, directionA, directionB, trapped ? 'rgba(110,231,183,0.72)' : 'rgba(251,113,133,0.68)', 3, 'round');
    ctx.save();
    ctx.fillStyle = trapped ? 'rgba(110,231,183,0.88)' : 'rgba(251,113,133,0.88)';
    ctx.beginPath();
    ctx.moveTo(directionB.x, directionB.y);
    ctx.lineTo(directionB.x - 10 * layout.ux - 5 * layout.nx, directionB.y - 10 * layout.uy - 5 * layout.ny);
    ctx.lineTo(directionB.x - 10 * layout.ux + 5 * layout.nx, directionB.y - 10 * layout.uy + 5 * layout.ny);
    ctx.closePath();
    ctx.fill();
    ctx.restore();
    drawText(ctx, trapped ? 'ideal pocket transport' : 'downhill spill direction', directionA.x, directionA.y - 18, 'rgba(203,213,225,0.78)', 12, 'left', 800);
  }

  function drawScene() {
    const ctx = fitCanvas(els.scene, LOGICAL_SCENE);
    const layout = sceneLayout();
    const margin = M.trappingMargin(state.beta);
    const trapped = margin > 0;
    const nearCritical = Math.abs(margin) < 0.012;

    drawSceneBackground(ctx);
    drawHeightGauge(ctx, layout);
    drawTrough(ctx, layout);
    drawScrew(ctx, layout);
    drawBeads(ctx, layout, trapped, nearCritical);
    drawOverlay(ctx, layout, trapped, margin);
  }

  function plotLayout() {
    return {
      left: 82,
      right: LOGICAL_PLOT.width - 88,
      top: 54,
      bottom: LOGICAL_PLOT.height - 70,
      betaMax: 60,
      liftMax: 55,
      volumeMaxMl: 20,
    };
  }

  function plotX(layout, beta) {
    return layout.left + (layout.right - layout.left) * beta / layout.betaMax;
  }

  function plotYLift(layout, value) {
    return layout.bottom - (layout.bottom - layout.top) * value / layout.liftMax;
  }

  function plotYVolume(layout, valueMl) {
    return layout.bottom - (layout.bottom - layout.top) * valueMl / layout.volumeMaxMl;
  }

  function drawPlotCurve(ctx, layout, color, width, values, dash) {
    const points = values.map(function (entry) {
      return { x: plotX(layout, entry.beta), y: entry.y };
    });
    pathLine(ctx, points, color, width, dash);
  }

  function drawPlot() {
    const ctx = fitCanvas(els.plot, LOGICAL_PLOT);
    const layout = plotLayout();
    ctx.fillStyle = '#020617';
    ctx.fillRect(0, 0, LOGICAL_PLOT.width, LOGICAL_PLOT.height);

    ctx.save();
    ctx.strokeStyle = 'rgba(148,163,184,0.16)';
    ctx.lineWidth = 1;
    ctx.fillStyle = 'rgba(148,163,184,0.82)';
    ctx.font = '12px ui-sans-serif, system-ui, sans-serif';
    ctx.textAlign = 'center';
    for (let beta = 0; beta <= 60; beta += 10) {
      const x = plotX(layout, beta);
      ctx.beginPath();
      ctx.moveTo(x, layout.top);
      ctx.lineTo(x, layout.bottom);
      ctx.stroke();
      ctx.fillText(String(beta) + '°', x, layout.bottom + 24);
    }
    ctx.textAlign = 'right';
    for (let lift = 0; lift <= layout.liftMax; lift += 10) {
      const y = plotYLift(layout, lift);
      ctx.beginPath();
      ctx.moveTo(layout.left, y);
      ctx.lineTo(layout.right, y);
      ctx.stroke();
      ctx.fillText(String(lift), layout.left - 12, y + 4);
    }
    ctx.textAlign = 'left';
    ctx.fillStyle = 'rgba(251,191,36,0.78)';
    for (let volume = 0; volume <= layout.volumeMaxMl; volume += 5) {
      const y = plotYVolume(layout, volume);
      ctx.fillText(volume + ' mL', layout.right + 12, y + 4);
    }
    ctx.restore();

    // Geometric pitch*sin(beta), solid while trapped and dotted after stall.
    const before = [];
    const after = [];
    for (let step = 0; step <= 480; step += 1) {
      const beta = step * 60 / 480;
      const entry = { beta, y: plotYLift(layout, M.verticalLiftPerRevolutionMm(beta)) };
      if (beta <= CRITICAL) {
        before.push(entry);
      } else {
        after.push(entry);
      }
    }
    drawPlotCurve(ctx, layout, 'rgba(96,165,250,0.95)', 3.2, before);
    drawPlotCurve(ctx, layout, 'rgba(96,165,250,0.52)', 2.3, after, [7, 7]);

    // Exact ideal volume step: constant below beta_crit, zero at/after beta_crit.
    const volumeMm3 = M.pocketVolumePerTurnMm3();
    const volumeMl = volumeMm3 / 1000;
    const vxCritical = plotX(layout, CRITICAL);
    const vyVolume = plotYVolume(layout, volumeMl);
    ctx.save();
    ctx.strokeStyle = 'rgba(251,191,36,0.96)';
    ctx.lineWidth = 4;
    ctx.lineCap = 'round';
    ctx.beginPath();
    ctx.moveTo(plotX(layout, 0), vyVolume);
    ctx.lineTo(vxCritical, vyVolume);
    ctx.lineTo(vxCritical, plotYVolume(layout, 0));
    ctx.lineTo(plotX(layout, 60), plotYVolume(layout, 0));
    ctx.stroke();
    ctx.restore();

    // Critical angle and indexed notch markers.
    ctx.save();
    ctx.strokeStyle = 'rgba(251,113,133,0.78)';
    ctx.lineWidth = 2;
    ctx.setLineDash([5, 5]);
    ctx.beginPath();
    ctx.moveTo(vxCritical, layout.top);
    ctx.lineTo(vxCritical, layout.bottom);
    ctx.stroke();
    ctx.setLineDash([]);
    ctx.fillStyle = 'rgba(251,113,133,0.92)';
    ctx.font = '800 13px ui-sans-serif, system-ui, sans-serif';
    ctx.textAlign = 'left';
    ctx.fillText('βcrit ' + fmt(CRITICAL, 2) + '°', vxCritical + 8, layout.top + 16);
    [20, 45, 60].forEach(function (beta) {
      const x = plotX(layout, beta);
      ctx.fillStyle = beta < CRITICAL ? 'rgba(110,231,183,0.95)' : 'rgba(251,113,133,0.95)';
      ctx.beginPath();
      ctx.arc(x, layout.bottom + 41, 5, 0, Math.PI * 2);
      ctx.fill();
      ctx.fillStyle = 'rgba(226,232,240,0.86)';
      ctx.textAlign = 'center';
      ctx.fillText(String(beta) + '° notch', x, layout.bottom + 58);
    });
    ctx.restore();

    // Current beta crosshair.
    const currentX = plotX(layout, state.beta);
    const currentLift = M.verticalLiftPerRevolutionMm(state.beta);
    ctx.save();
    ctx.strokeStyle = 'rgba(226,232,240,0.76)';
    ctx.lineWidth = 1.7;
    ctx.beginPath();
    ctx.moveTo(currentX, layout.top);
    ctx.lineTo(currentX, layout.bottom);
    ctx.stroke();
    ctx.fillStyle = '#ffffff';
    ctx.beginPath();
    ctx.arc(currentX, plotYLift(layout, currentLift), 6, 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();

    drawText(ctx, 'inclination β (degrees)', (layout.left + layout.right) / 2, 18, 'rgba(203,213,225,0.82)', 12, 'center', 800);
    drawText(ctx, 'geometric lift (mm)', layout.left, 18, 'rgba(147,197,253,0.86)', 12, 'left', 800);
    drawText(ctx, 'pocket volume (mL)', layout.right, 18, 'rgba(251,191,36,0.86)', 12, 'right', 800);
    drawText(ctx, 'effective lift volume: ' + fmt(volumeMl, 2) + ' mL/rev while trapped', layout.left + 10, layout.top - 18, 'rgba(251,191,36,0.9)', 14, 'left', 900);
  }

  function updateReadouts() {
    const proof = M.proof(state.beta);
    const trapped = proof.positivePocketTrapping;
    els.criticalBadge.textContent = fmt(CRITICAL, 2) + '°';
    els.betaReadout.textContent = fmt(state.beta, 1) + '°';
    els.criticalReadout.textContent = fmt(CRITICAL, 2) + '°';
    els.marginReadout.textContent = fmt(proof.tangentMargin, 4);
    els.marginReadout.style.color = trapped ? '#6ee7b7' : '#fb7185';
    els.liftReadout.textContent = fmt(proof.geometricLiftMm, 2) + ' mm';
    els.effectiveLiftReadout.textContent = fmt(proof.effectiveLiftMm, 2) + ' mm';
    els.volumeReadout.textContent = fmt(M.pocketVolumePerTurnMm3() / 1000, 2) + ' mL';
    els.liftedReadout.textContent = String(state.lifted);
    els.spilledReadout.textContent = String(state.spilled);
    els.betaOutput.textContent = fmt(state.beta, 1) + '°';
    els.speedOutput.textContent = fmt(state.speed, 2) + ' rev/s';
    els.criticalReadout.title = 'atan(2*pi*r_bead/pitch)';
    els.trapBanner.classList.remove('trapped', 'spilling', 'stalled');
    if (trapped) {
      els.trapBanner.classList.add('trapped');
      els.trapBanner.textContent = 'TRAPPED POCKETS';
    } else if (Math.abs(proof.tangentMargin) < 0.012) {
      els.trapBanner.classList.add('stalled');
      els.trapBanner.textContent = 'MARGINAL STALL';
    } else {
      els.trapBanner.classList.add('spilling');
      els.trapBanner.textContent = 'SPILLING PAST βcrit';
    }
    els.presetButtons.forEach(function (button) {
      button.classList.toggle('active', Math.abs(Number(button.dataset.beta) - state.beta) < 0.05);
    });
  }

  function addBead(x) {
    const id = state.nextBeadId;
    state.nextBeadId += 1;
    state.beads.push({
      id,
      x,
      offset: (noise(id, 2) - 0.5) * 3,
      phase: noise(id, 4) * Math.PI * 2,
      age: 0,
    });
  }

  function resetBeads() {
    state.beads = [];
    state.nextBeadId = 1;
    state.spawnTimer = 0.8;
    state.lifted = 0;
    state.spilled = 0;
    for (let index = 0; index < 8; index += 1) {
      addBead(4 + index * 14);
    }
  }

  function updateBeads(dt) {
    const trapped = M.positivePocketTrapping(state.beta);
    const transportSpeed = M.pitchMm * state.speed;
    const exceed = Math.max(0, state.beta - CRITICAL);
    const spillSpeed = trapped ? 0 : (7 + exceed * 0.85) * (0.55 + state.speed);
    const survivors = [];

    state.beads.forEach(function (bead) {
      bead.age += dt;
      if (trapped) {
        bead.x += transportSpeed * dt;
        const target = 6.2 * Math.sin(state.rotation + bead.phase);
        bead.offset += (target - bead.offset) * clamp(dt * 7, 0, 1);
      } else if (Math.abs(state.beta - CRITICAL) < 0.08) {
        bead.x += Math.sin(state.rotation * 0.5 + bead.phase) * 0.22 * dt;
        bead.offset += (1.5 - bead.offset) * clamp(dt * 1.6, 0, 1);
      } else {
        bead.x -= spillSpeed * dt * (0.78 + noise(bead.id, 8) * 0.45);
        bead.offset += (11.8 - bead.offset) * clamp(dt * 2.2, 0, 1);
      }

      if (bead.x > 155) {
        state.lifted += 1;
        return;
      }
      if (bead.x < -9) {
        state.spilled += 1;
        return;
      }
      if (bead.x > -8 && bead.x < 158) {
        survivors.push(bead);
      }
    });
    state.beads = survivors;

    state.spawnTimer -= dt;
    if (state.spawnTimer <= 0 && state.beads.length < 13) {
      addBead(-2.5);
      state.spawnTimer = trapped ? 1.45 : 1.05;
    }
  }

  function updateSimulation(dt) {
    state.rotation = (state.rotation + Math.PI * 2 * state.speed * dt) % (Math.PI * 2);
    updateBeads(dt);
  }

  function setBeta(value, fromUser) {
    state.beta = clamp(Number(value), 0, 60);
    els.betaSlider.value = String(state.beta);
    if (fromUser && state.demo.active) {
      cancelDemo('Demo cancelled because the inclination control was changed.');
    }
    updateReadouts();
  }

  function setPlaying(playing) {
    state.playing = playing;
    els.playPauseButton.textContent = playing ? 'Pause' : 'Play';
  }

  function setDemoControls(active) {
    els.betaSlider.disabled = active;
    els.speedSlider.disabled = active;
    els.presetButtons.forEach(function (button) { button.disabled = active; });
    els.demoButton.disabled = active;
    els.cancelDemoButton.classList.toggle('hidden', !active);
  }

  function startDemo() {
    resetBeads();
    setPlaying(true);
    state.demo.active = true;
    state.demo.elapsed = 0;
    state.demo.phase = -1;
    // Keep demoCompleted sticky after the first natural completion so canceling
    // a replay still returns the control to its replay-affirming label.
    els.demoProgress.style.width = '0%';
    els.demoButton.textContent = 'Demo running…';
    setDemoControls(true);
    els.demoStatus.textContent = 'Judge Demo running: phase 1/3, 20° trapped-pocket bead transport.';
  }

  function finishDemo() {
    state.demo.active = false;
    state.demo.completed = true;
    setDemoControls(false);
    els.demoProgress.style.width = '100%';
    els.demoButton.textContent = 'Replay 30 s Judge Demo';
    els.demoStatus.textContent = 'Judge Demo complete: bead transport at 20° and 45°, then spill past the ' + fmt(CRITICAL, 2) + '° nominal-bead critical tilt at 60° were shown. Replay is available.';
  }

  function cancelDemo(message) {
    if (!state.demo.active) {
      return;
    }
    state.demo.active = false;
    setDemoControls(false);
    els.demoProgress.style.width = '0%';
    els.demoButton.textContent = state.demo.completed ? 'Replay 30 s Judge Demo' : 'Start 30 s Judge Demo';
    els.demoStatus.textContent = message || 'Judge Demo cancelled; interactive control restored.';
  }

  function updateDemo(dt) {
    if (!state.demo.active) {
      return;
    }
    state.demo.elapsed += dt;
    const elapsed = state.demo.elapsed;
    const phase = elapsed < 10 ? 0 : elapsed < 20 ? 1 : 2;
    const targetBeta = phase === 0 ? 20 : phase === 1 ? 45 : 60;
    if (phase !== state.demo.phase) {
      state.demo.phase = phase;
      setBeta(targetBeta, false);
      const messages = [
        'Judge Demo phase 1/3: 20° is below βcrit, so beads remain in trapped helical pockets.',
        'Judge Demo phase 2/3: 45° is still below βcrit = ' + fmt(CRITICAL, 2) + '°, so bead transport continues.',
        'Judge Demo phase 3/3: 60° is beyond nominal-bead stall; beads spill downhill while the plot marks zero effective volume.',
      ];
      els.demoStatus.textContent = messages[phase];
    }
    els.demoProgress.style.width = clamp(elapsed / 30 * 100, 0, 100).toFixed(1) + '%';
    if (elapsed >= 30) {
      finishDemo();
    }
  }

  function animationFrame(timestamp) {
    if (state.lastTimestamp === null) {
      state.lastTimestamp = timestamp;
    }
    const dt = clamp((timestamp - state.lastTimestamp) / 1000, 0, 0.08);
    state.lastTimestamp = timestamp;
    updateDemo(dt);
    if (state.playing) {
      updateSimulation(dt);
    }
    updateReadouts();
    drawScene();
    drawPlot();
    window.requestAnimationFrame(animationFrame);
  }

  function escapeXml(value) {
    return String(value)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  function svgProjection() {
    const beta = state.beta * Math.PI / 180;
    return {
      x0: 108,
      y0: 500,
      scale: 4.1,
      ux: Math.cos(beta),
      uy: -Math.sin(beta),
      nx: Math.sin(beta),
      ny: Math.cos(beta),
    };
  }

  function svgPoint(projection, x, offset) {
    return {
      x: projection.x0 + projection.ux * x * projection.scale + projection.nx * offset * projection.scale,
      y: projection.y0 + projection.uy * x * projection.scale + projection.ny * offset * projection.scale,
    };
  }

  function exportSvg() {
    const proof = M.proof(state.beta);
    const projection = svgProjection();
    const a = svgPoint(projection, 0, 0);
    const b = svgPoint(projection, TROUGH_LENGTH_MM, 0);
    const ridge = [];
    for (let index = 0; index <= 160; index += 1) {
      const x = FLIGHT_X0 + (FLIGHT_X1 - FLIGHT_X0) * index / 160;
      const offset = 15.2 * Math.sin((Math.PI * 2 * (x - FLIGHT_X0) / M.pitchMm) - state.rotation);
      const p = svgPoint(projection, x, offset);
      ridge.push((index === 0 ? 'M' : 'L') + fmt(p.x, 2) + ' ' + fmt(p.y, 2));
    }
    const beadMarkup = state.beads.map(function (bead) {
      const p = svgPoint(projection, bead.x, bead.offset);
      const color = proof.positivePocketTrapping ? '#38bdf8' : '#fb7185';
      return '<circle cx="' + fmt(p.x, 2) + '" cy="' + fmt(p.y, 2) + '" r="' + fmt(BEAD_RADIUS_MM * projection.scale, 2) + '" fill="' + color + '" stroke="#fff" stroke-width="2"/>';
    }).join('\n      ');
    const betaText = escapeXml(fmt(state.beta, 1));
    const svg = '<?xml version="1.0" encoding="UTF-8"?>\n'
      + '<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="760" viewBox="0 0 1200 760">\n'
      + '  <title>ArchimedesScrewLab SVG export</title>\n'
      + '  <desc>Offline idealized helical pocket trapping export. CAD-render-only; no physical print claim.</desc>\n'
      + '  <rect width="1200" height="760" fill="#07101d"/>\n'
      + '  <text x="54" y="70" fill="#e5eefc" font-family="system-ui,sans-serif" font-size="34" font-weight="800">ArchimedesScrewLab</text>\n'
      + '  <text x="54" y="105" fill="#94a3b8" font-family="system-ui,sans-serif" font-size="17">β = ' + betaText + '° · βcrit = ' + fmt(CRITICAL, 2) + '° · tan margin = ' + fmt(proof.tangentMargin, 4) + '</text>\n'
      + '  <text x="54" y="136" fill="' + (proof.positivePocketTrapping ? '#6ee7b7' : '#fb7185') + '" font-family="system-ui,sans-serif" font-size="20" font-weight="800">'
      + (proof.positivePocketTrapping ? 'TRAPPED POCKET TRANSPORT' : 'SPILLING: EFFECTIVE LIFT VOLUME IS ZERO') + '</text>\n'
      + '  <g opacity="0.96">\n'
      + '    <line x1="' + fmt(a.x, 2) + '" y1="' + fmt(a.y, 2) + '" x2="' + fmt(b.x, 2) + '" y2="' + fmt(b.y, 2) + '" stroke="#fbbf24" stroke-opacity="0.20" stroke-width="' + fmt(TROUGH_INNER_RADIUS_MM * 2 * projection.scale, 2) + '" stroke-linecap="round"/>\n'
      + '    <line x1="' + fmt(a.x, 2) + '" y1="' + fmt(a.y, 2) + '" x2="' + fmt(b.x, 2) + '" y2="' + fmt(b.y, 2) + '" stroke="#fbbf24" stroke-width="3" stroke-linecap="round"/>\n'
      + '    <path d="' + ridge.join(' ') + '" fill="none" stroke="#67e8f9" stroke-width="6" stroke-linecap="round"/>\n'
      + '    ' + beadMarkup + '\n'
      + '  </g>\n'
      + '  <g font-family="system-ui,sans-serif" font-size="18" fill="#cbd5e1">\n'
      + '    <text x="54" y="642">βcrit − β = ' + fmt(proof.criticalMinusBetaDeg, 2) + '°</text>\n'
      + '    <text x="54" y="674">geometric lift/rev = pitch·sin(β) = ' + fmt(proof.geometricLiftMm, 2) + ' mm</text>\n'
      + '    <text x="54" y="706">pocket control volume/turn = ' + fmt(M.pocketVolumePerTurnMm3() / 1000, 2) + ' mL while trapped</text>\n'
      + '    <text x="760" y="706" fill="#94a3b8">CAD-render-only · no physical print claim</text>\n'
      + '  </g>\n'
      + '</svg>\n';
    const blob = new Blob([svg], { type: 'image/svg+xml;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement('a');
    anchor.href = url;
    anchor.download = 'archimedes-screw-lab-beta-' + fmt(state.beta, 1).replace('.', 'p') + '.svg';
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
    window.setTimeout(function () { URL.revokeObjectURL(url); }, 250);
    els.demoStatus.textContent = 'SVG export generated locally in the browser; nothing was uploaded.';
  }

  els.betaSlider.addEventListener('input', function () { setBeta(els.betaSlider.value, true); });
  els.speedSlider.addEventListener('input', function () {
    state.speed = Number(els.speedSlider.value);
    updateReadouts();
  });
  els.presetButtons.forEach(function (button) {
    button.addEventListener('click', function () { setBeta(button.dataset.beta, true); });
  });
  els.playPauseButton.addEventListener('click', function () { setPlaying(!state.playing); });
  els.resetButton.addEventListener('click', function () {
    resetBeads();
    els.demoStatus.textContent = 'Bead stream reset locally.';
  });
  els.demoButton.addEventListener('click', startDemo);
  els.cancelDemoButton.addEventListener('click', function () { cancelDemo('Judge Demo cancelled before completion; interactive control restored.'); });
  els.exportSvgButton.addEventListener('click', exportSvg);
  els.plotExportButton.addEventListener('click', exportSvg);
  window.addEventListener('resize', fitCanvases);

  // Small deterministic diagnostics interface used by the local unittest
  // harness.  It is read-only except for explicitly starting/cancelling the
  // same demo exposed in the visible controls; it performs no network access.
  window.ArchimedesStudioDiagnostics = Object.freeze({
    startDemo,
    cancelDemo,
    stepDemo: function (seconds) {
      updateDemo(clamp(Number(seconds) || 0, 0, 30));
      updateReadouts();
      drawScene();
      drawPlot();
    },
    summary: function () {
      return {
        beta: state.beta,
        trapped: M.positivePocketTrapping(state.beta),
        lifted: state.lifted,
        spilled: state.spilled,
        demoActive: state.demo.active,
        demoElapsed: state.demo.elapsed,
        demoCompleted: state.demo.completed,
      };
    },
  });

  fitCanvases();
  resetBeads();
  setBeta(20, false);
  updateReadouts();
  window.requestAnimationFrame(animationFrame);
}());
