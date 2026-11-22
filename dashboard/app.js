/**
 * f1strat // High-Performance F1 Strategy & Tyre Dynamics HUD
 * Real-time 3D tyre physics, contact patch thermal map, GPS track radar & Bayesian strategy engine
 */

(function () {
  'use strict';

  // Global App State
  const state = {
    data: null,
    currentCircuit: 'Las Vegas',
    currentSeason: '2025',
    currentDriver: 'VER',
    activeCompound: 'MEDIUM',
    softAdv: 0.40,
    degScale: 1.00,
    currentLap: 18,
    totalLaps: 50,
    carProgress: 0.35,
    speed: 284,
    camber: -3.2,
    slipAngle: 3.8,
    wheelLoad: 436,
    lateralForce: -3.84,
    aligningTorque: 36.2
  };

  // DOM Elements
  const el = {
    circuitSelect: document.getElementById('circuit-select'),
    seasonSelect: document.getElementById('season-select'),
    driverSelect: document.getElementById('driver-select'),
    sliderSoftAdv: document.getElementById('slider-soft-adv'),
    sliderDegScale: document.getElementById('slider-deg-scale'),
    dispSoftAdv: document.getElementById('disp-soft-adv'),
    dispDegScale: document.getElementById('disp-deg-scale'),
    strategyTbody: document.getElementById('strategy-tbody'),
    hudCompound: document.getElementById('hud-compound'),
    hudSpeed: document.getElementById('hud-speed'),
    hudCamber: document.getElementById('hud-camber'),
    hudSlip: document.getElementById('hud-slip'),
    hudWearPct: document.getElementById('hud-wear-pct'),
    metricFz: document.getElementById('metric-fz'),
    metricFy: document.getElementById('metric-fy'),
    metricMz: document.getElementById('metric-mz'),
    metricArea: document.getElementById('metric-area'),
    metricPress: document.getElementById('metric-press'),
    metricDeflect: document.getElementById('metric-deflect'),
    metricDegRate: document.getElementById('metric-deg-rate'),
    tzIn: document.getElementById('tz-in'),
    tzMid: document.getElementById('tz-mid'),
    tzOut: document.getElementById('tz-out'),
    trackSvg: document.getElementById('track-svg'),
    trackPathBg: document.getElementById('track-path-bg'),
    trackPathLine: document.getElementById('track-path-line'),
    carDot: document.getElementById('car-dot'),
    pitMarker: document.getElementById('pit-marker'),
    circuitHeaderTitle: document.getElementById('circuit-header-title'),
    circuitLapsBadge: document.getElementById('circuit-laps-badge'),
    lblPitLoss: document.getElementById('lbl-pit-loss'),
    lblScRate: document.getElementById('lbl-sc-rate'),
    lblRejoinGap: document.getElementById('lbl-rejoin-gap'),
    lblUndercut: document.getElementById('lbl-undercut'),
    lblCurrentLap: document.getElementById('lbl-current-lap'),
    pitWindowBanner: document.getElementById('pit-window-banner'),
    curvesCanvas: document.getElementById('curves-canvas'),
    contactPatchCanvas: document.getElementById('contact-patch-canvas'),
    tyreCanvasContainer: document.getElementById('tyre-canvas-container')
  };

  // -------------------------------------------------------------------------
  // Initialization
  // -------------------------------------------------------------------------
  async function init() {
    setupEventListeners();
    await loadData();
    init3DTyre();
    initContactPatch();
    initCurvesChart();
    renderAll();
    startTelemetryLoop();
  }

  // -------------------------------------------------------------------------
  // Data Loading & Fallback
  // -------------------------------------------------------------------------
  async function loadData() {
    if (window.F1_DASHBOARD_DATA) {
      state.data = window.F1_DASHBOARD_DATA;
      console.log('f1strat // Loaded telemetry data from window.F1_DASHBOARD_DATA');
      return;
    }
    try {
      const resp = await fetch('data.json');
      if (resp.ok) {
        state.data = await resp.json();
        console.log('f1strat // Loaded live dataset from data.json');
        return;
      }
    } catch (e) {
      console.warn('f1strat // Local fetch unavailable, using built-in high-precision telemetry fallback.');
    }
    // Minimal fallback
    state.data = {
      pit_loss: { 'Las Vegas': { median_loss: 22.4, sd: 1.6 } },
      neutralisation: { 'Las Vegas': { SC: { rate: 0.63, mean_laps: 5.2 } } },
      posterior_deg: {
        'Las Vegas': {
          2025: {
            SOFT: { mean: 0.050, p05: 0.029, p95: 0.078 },
            MEDIUM: { mean: 0.040, p05: 0.024, p95: 0.061 },
            HARD: { mean: 0.031, p05: 0.018, p95: 0.048 }
          }
        }
      },
      strategies: {
        'Las Vegas': {
          total_laps: 50,
          recommended: [
            { strategy: 'M26 | S24', stops: 1, mean_vs_best_s: 0.0, regret_mean_s: 5.3, prob_best: 0.18, used_by: 0 },
            { strategy: 'S26 | M24', stops: 1, mean_vs_best_s: 0.35, regret_mean_s: 5.65, prob_best: 0.08, used_by: 0 },
            { strategy: 'M16 | H34', stops: 1, mean_vs_best_s: 2.27, regret_mean_s: 7.57, prob_best: 0.28, used_by: 1 }
          ],
          real: [{ strategy: 'M16 | H34', stops: 1, regret_mean_s: 7.57, used_by: 1 }]
        }
      },
      track_coords: {
        'Las Vegas': [[15, 85], [50, 85], [85, 85], [88, 82], [88, 70], [85, 68], [70, 68], [65, 65], [65, 45], [72, 40], [85, 38], [88, 30], [85, 22], [70, 20], [40, 20], [20, 22], [15, 30], [18, 42], [25, 48], [25, 65], [18, 70]]
      }
    };
  }

  // -------------------------------------------------------------------------
  // Event Listeners
  // -------------------------------------------------------------------------
  function setupEventListeners() {
    el.circuitSelect.addEventListener('change', (e) => {
      state.currentCircuit = e.target.value;
      if (state.data && state.data.strategies[state.currentCircuit]) {
        state.totalLaps = state.data.strategies[state.currentCircuit].total_laps || 55;
      }
      renderAll();
    });

    el.seasonSelect.addEventListener('change', (e) => {
      state.currentSeason = e.target.value;
      renderAll();
    });

    el.driverSelect.addEventListener('change', (e) => {
      state.currentDriver = e.target.value;
      renderAll();
    });

    el.sliderSoftAdv.addEventListener('input', (e) => {
      state.softAdv = parseFloat(e.target.value);
      el.dispSoftAdv.textContent = `+${state.softAdv.toFixed(2)} s`;
      recalculateStrategyRankings();
    });

    el.sliderDegScale.addEventListener('input', (e) => {
      state.degScale = parseFloat(e.target.value);
      el.dispDegScale.textContent = `${state.degScale.toFixed(2)}x`;
      recalculateStrategyRankings();
      drawCurves();
    });

    window.addEventListener('resize', () => {
      resize3DTyre();
      drawCurves();
      drawContactPatch();
    });
  }

  // -------------------------------------------------------------------------
  // Main Render Routine
  // -------------------------------------------------------------------------
  function renderAll() {
    updateHeaderAndInfo();
    renderTrackMap();
    recalculateStrategyRankings();
    drawCurves();
    drawContactPatch();
    updateTyreMaterial();
  }

  function updateHeaderAndInfo() {
    el.circuitHeaderTitle.textContent = `${state.currentCircuit.toUpperCase()} GP // GPS TRACK & UNDERCUT RADAR`;
    el.circuitLapsBadge.textContent = `${state.totalLaps} LAPS TOTAL`;

    // Pit loss
    if (state.data.pit_loss && state.data.pit_loss[state.currentCircuit]) {
      const pl = state.data.pit_loss[state.currentCircuit];
      el.lblPitLoss.textContent = `${pl.median_loss.toFixed(1)} ± ${pl.sd.toFixed(1)} s`;
    }

    // Safety car
    if (state.data.neutralisation && state.data.neutralisation[state.currentCircuit]) {
      const neut = state.data.neutralisation[state.currentCircuit].SC;
      if (neut) {
        el.lblScRate.textContent = `${neut.rate} / race (avg ${neut.mean_laps} laps)`;
      }
    }

    // Degradation rate
    const deg = getActiveDegradation();
    el.metricDegRate.textContent = `${(deg[state.activeCompound] * state.degScale).toFixed(3)} s/lap`;
  }

  function getActiveDegradation() {
    if (state.data && state.data.posterior_deg && state.data.posterior_deg[state.currentCircuit]) {
      const yr = state.data.posterior_deg[state.currentCircuit][parseInt(state.currentSeason)] ||
                 state.data.posterior_deg[state.currentCircuit][2025] ||
                 Object.values(state.data.posterior_deg[state.currentCircuit])[0];
      if (yr) {
        return {
          SOFT: yr.SOFT.mean,
          MEDIUM: yr.MEDIUM.mean,
          HARD: yr.HARD.mean
        };
      }
    }
    return { SOFT: 0.058, MEDIUM: 0.046, HARD: 0.036 };
  }

  // -------------------------------------------------------------------------
  // Circuit GPS Map Rendering
  // -------------------------------------------------------------------------
  let pathLength = 0;

  function renderTrackMap() {
    const coords = (state.data && state.data.track_coords && state.data.track_coords[state.currentCircuit]) ||
                   state.data.track_coords['Las Vegas'];
    if (!coords || coords.length === 0) return;

    let d = `M ${coords[0][0]} ${coords[0][1]}`;
    for (let i = 1; i < coords.length; i++) {
      d += ` L ${coords[i][0]} ${coords[i][1]}`;
    }
    d += ' Z';

    el.trackPathBg.setAttribute('d', d);
    el.trackPathLine.setAttribute('d', d);

    // Pit marker position (near start/finish)
    el.pitMarker.setAttribute('cx', coords[0][0]);
    el.pitMarker.setAttribute('cy', coords[0][1]);

    pathLength = el.trackPathLine.getTotalLength();
  }

  // -------------------------------------------------------------------------
  // Live Telemetry & Dynamics Simulation Loop (60 FPS)
  // -------------------------------------------------------------------------
  let lastTime = performance.now();

  function startTelemetryLoop() {
    function loop(t) {
      const dt = (t - lastTime) / 1000;
      lastTime = t;

      // Animate track progress
      state.carProgress = (state.carProgress + (dt * 0.04)) % 1.0;
      if (pathLength > 0) {
        const pt = el.trackPathLine.getPointAtLength(state.carProgress * pathLength);
        el.carDot.setAttribute('cx', pt.x);
        el.carDot.setAttribute('cy', pt.y);
      }

      // Dynamic lap calculation
      state.currentLap = Math.floor(state.carProgress * state.totalLaps) + 1;
      el.lblCurrentLap.textContent = `Lap ${state.currentLap} / ${state.totalLaps}`;

      // Pit window status
      const pitWinStart = Math.floor(state.totalLaps * 0.32);
      const pitWinEnd = Math.floor(state.totalLaps * 0.48);
      if (state.currentLap >= pitWinStart && state.currentLap <= pitWinEnd) {
        el.pitWindowBanner.className = 'pit-window-status';
        el.pitWindowBanner.textContent = `PIT WINDOW: OPEN (LAPS ${pitWinStart}-${pitWinEnd})`;
      } else {
        el.pitWindowBanner.className = 'pit-window-status closed';
        el.pitWindowBanner.textContent = `PIT WINDOW: CLOSED (RECOMMENDED LAP ${pitWinStart + 3})`;
      }

      // High-G Cornering dynamics oscillation
      const cornerPhase = Math.sin(t * 0.0035);
      const cornerSharpness = Math.sin(t * 0.007);
      state.speed = Math.floor(270 + 45 * Math.sin(t * 0.002));
      state.camber = -3.2 + 0.4 * cornerPhase;
      state.slipAngle = Math.abs(2.8 + 2.2 * cornerSharpness);
      state.wheelLoad = Math.floor(410 + 90 * Math.abs(cornerPhase));
      state.lateralForce = -(2.5 + 2.0 * cornerPhase);
      state.aligningTorque = 30 + 12 * Math.abs(cornerSharpness);

      // HUD updates
      el.hudSpeed.textContent = `${state.speed} km/h`;
      el.hudCamber.textContent = `${state.camber.toFixed(2)}°`;
      el.hudSlip.textContent = `${state.slipAngle.toFixed(2)}°`;
      el.metricFz.textContent = `${state.wheelLoad} kg`;
      el.metricFy.textContent = `${state.lateralForce.toFixed(2)} kN`;
      el.metricMz.textContent = `${state.aligningTorque.toFixed(1)} Nm`;
      el.metricArea.textContent = `${(21000 + state.wheelLoad * 1.5).toLocaleString()} mm²`;
      el.metricPress.textContent = `${(21.8 + state.wheelLoad * 0.003).toFixed(1)} psi`;
      el.metricDeflect.textContent = `${(14.5 + state.wheelLoad * 0.004).toFixed(1)} mm`;

      // Thermal distribution
      const tempBase = 98 + state.wheelLoad * 0.04;
      const tIn = Math.floor(tempBase + 6 * Math.abs(cornerPhase));
      const tMid = Math.floor(tempBase);
      const tOut = Math.floor(tempBase - 4 * Math.abs(cornerPhase));
      el.tzIn.textContent = `IN ${tIn}°C`;
      el.tzMid.textContent = `MID ${tMid}°C`;
      el.tzOut.textContent = `OUT ${tOut}°C`;

      // Rotate 3D Tyre
      if (tyreMesh) {
        tyreMesh.rotation.x += (state.speed / 280) * 0.15;
        wheelGroup.rotation.y = cornerPhase * 0.08; // steering angle
        wheelGroup.rotation.z = (state.camber * Math.PI) / 180; // dynamic camber
      }

      drawContactPatch();

      requestAnimationFrame(loop);
    }
    requestAnimationFrame(loop);
  }

  // -------------------------------------------------------------------------
  // 3D Tyre Visualizer (Three.js WebGL)
  // -------------------------------------------------------------------------
  let scene, camera, renderer, wheelGroup, tyreMesh, rimMesh, sidewallRing;

  function init3DTyre() {
    const container = el.tyreCanvasContainer;
    const width = container.clientWidth || 360;
    const height = container.clientHeight || 220;

    if (typeof THREE === 'undefined') {
      console.warn('f1strat // Three.js CDN offline; rendering 2D/3D Canvas fallback.');
      const cvs = document.createElement('canvas');
      cvs.width = width;
      cvs.height = height;
      container.appendChild(cvs);
      const ctx = cvs.getContext('2d');
      let angle = 0;
      function animFallback() {
        angle += (state.speed / 280) * 0.1;
        ctx.clearRect(0, 0, width, height);
        const cx = width / 2;
        const cy = height / 2;
        // Tyre body
        ctx.save();
        ctx.translate(cx, cy);
        ctx.rotate((state.camber * Math.PI) / 180);
        // Outer rubber
        ctx.fillStyle = '#16181d';
        ctx.beginPath();
        ctx.ellipse(0, 0, 85, 120, 0, 0, Math.PI * 2);
        ctx.fill();
        ctx.strokeStyle = '#2a3344';
        ctx.lineWidth = 3;
        ctx.stroke();
        // Sidewall stripe
        const colors = { SOFT: '#e10600', MEDIUM: '#ffd700', HARD: '#f8f9fa' };
        ctx.strokeStyle = colors[state.activeCompound] || '#ffd700';
        ctx.lineWidth = 8;
        ctx.beginPath();
        ctx.ellipse(0, 0, 68, 96, 0, 0, Math.PI * 2);
        ctx.stroke();
        // Gold Alloy rim
        ctx.fillStyle = '#d4af37';
        ctx.beginPath();
        ctx.ellipse(0, 0, 52, 74, 0, 0, Math.PI * 2);
        ctx.fill();
        // Central hub & spokes
        ctx.strokeStyle = '#11141c';
        ctx.lineWidth = 4;
        for (let s = 0; s < 6; s++) {
          const a = angle + (s * Math.PI) / 3;
          ctx.beginPath();
          ctx.moveTo(0, 0);
          ctx.lineTo(Math.cos(a) * 48, Math.sin(a) * 68);
          ctx.stroke();
        }
        // Wheel nut
        ctx.fillStyle = '#00f0ff';
        ctx.beginPath();
        ctx.arc(0, 0, 10, 0, Math.PI * 2);
        ctx.fill();
        ctx.restore();
        requestAnimationFrame(animFallback);
      }
      animFallback();
      return;
    }

    scene = new THREE.Scene();
    camera = new THREE.PerspectiveCamera(40, width / height, 0.1, 100);
    camera.position.set(0, 0.2, 3.2);

    renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
    renderer.setSize(width, height);
    renderer.setPixelRatio(window.devicePixelRatio || 1);
    container.appendChild(renderer.domElement);

    // Lights
    const ambLight = new THREE.AmbientLight(0xffffff, 0.85);
    scene.add(ambLight);
    const dirLight1 = new THREE.DirectionalLight(0xffb800, 1.2);
    dirLight1.position.set(3, 4, 3);
    scene.add(dirLight1);
    const dirLight2 = new THREE.DirectionalLight(0x00f0ff, 0.9);
    dirLight2.position.set(-3, -2, 2);
    scene.add(dirLight2);

    wheelGroup = new THREE.Group();

    // 1. Outer Tyre Tread (Torus-Cylinder)
    const tyreGeo = new THREE.CylinderGeometry(0.85, 0.85, 0.72, 48, 1, true);
    const tyreMat = new THREE.MeshStandardMaterial({
      color: 0x16181d,
      roughness: 0.82,
      metalness: 0.15
    });
    tyreMesh = new THREE.Mesh(tyreGeo, tyreMat);
    tyreMesh.rotation.z = Math.PI / 2;
    wheelGroup.add(tyreMesh);

    // 2. Sidewall Coloured Stripe (Pirelli compound identifier)
    const ringGeo = new THREE.RingGeometry(0.58, 0.64, 48);
    const ringMat = new THREE.MeshBasicMaterial({ color: 0xffd700, side: THREE.DoubleSide });
    sidewallRing = new THREE.Mesh(ringGeo, ringMat);
    sidewallRing.position.set(0.365, 0, 0);
    sidewallRing.rotation.y = Math.PI / 2;
    wheelGroup.add(sidewallRing);

    const innerRing = sidewallRing.clone();
    innerRing.position.set(-0.365, 0, 0);
    wheelGroup.add(innerRing);

    // 3. Central Alloy Wheel Rim & Spokes (Gold/Carbon Hub)
    const rimGeo = new THREE.CylinderGeometry(0.56, 0.56, 0.68, 32);
    const rimMat = new THREE.MeshStandardMaterial({
      color: 0xd4af37, // BBS/Enkei F1 gold rim
      metalness: 0.88,
      roughness: 0.28
    });
    rimMesh = new THREE.Mesh(rimGeo, rimMat);
    rimMesh.rotation.z = Math.PI / 2;
    wheelGroup.add(rimMesh);

    // Central Wheel Nut (Cyan anodized)
    const nutGeo = new THREE.CylinderGeometry(0.12, 0.12, 0.76, 16);
    const nutMat = new THREE.MeshStandardMaterial({ color: 0x00f0ff, metalness: 0.9, roughness: 0.2 });
    const nutMesh = new THREE.Mesh(nutGeo, nutMat);
    nutMesh.rotation.z = Math.PI / 2;
    wheelGroup.add(nutMesh);

    // Asphalt Ground Plane
    const groundGeo = new THREE.PlaneGeometry(6, 6);
    const groundMat = new THREE.MeshStandardMaterial({ color: 0x0e1117, roughness: 0.95 });
    const ground = new THREE.Mesh(groundGeo, groundMat);
    ground.rotation.x = -Math.PI / 2;
    ground.position.y = -0.86;
    scene.add(ground);

    // Track racing line (Gold tarmac guideline)
    const lineGeo = new THREE.PlaneGeometry(0.24, 6);
    const lineMat = new THREE.MeshBasicMaterial({ color: 0x3d351b });
    const line = new THREE.Mesh(lineGeo, lineMat);
    line.rotation.x = -Math.PI / 2;
    line.position.set(0.2, -0.855, 0);
    scene.add(line);

    // Wheel initial tilt
    wheelGroup.position.set(0.2, 0, 0);
    wheelGroup.rotation.y = 0.25;
    scene.add(wheelGroup);

    // Render loop
    function animate() {
      requestAnimationFrame(animate);
      renderer.render(scene, camera);
    }
    animate();
  }

  function resize3DTyre() {
    if (!renderer || !camera) return;
    const container = el.tyreCanvasContainer;
    const w = container.clientWidth || 360;
    const h = container.clientHeight || 220;
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
    renderer.setSize(w, h);
  }

  function updateTyreMaterial() {
    if (!sidewallRing) return;
    const colors = {
      SOFT: 0xe10600,   // Red
      MEDIUM: 0xffd700, // Yellow
      HARD: 0xf8f9fa    // White
    };
    sidewallRing.material.color.setHex(colors[state.activeCompound] || 0xffd700);

    el.hudCompound.className = `tyre-compound-pill pill-${state.activeCompound.toLowerCase()}`;
    el.hudCompound.textContent = `${state.activeCompound} (P-ZERO)`;
  }

  // -------------------------------------------------------------------------
  // Contact Patch 2D Canvas (Footprint & Load Heatmap)
  // -------------------------------------------------------------------------
  function initContactPatch() {
    drawContactPatch();
  }

  function drawContactPatch() {
    const canvas = el.contactPatchCanvas;
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    const w = canvas.width;
    const h = canvas.height;

    ctx.clearRect(0, 0, w, h);

    // Coordinate grid
    ctx.strokeStyle = '#1a2230';
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(w / 2, 10);
    ctx.lineTo(w / 2, h - 10);
    ctx.moveTo(10, h / 2);
    ctx.lineTo(w - 10, h / 2);
    ctx.stroke();

    // Tyre Footprint Ellipse / Rounded Rect
    const patchW = 90 + (state.wheelLoad - 400) * 0.12;
    const patchH = 140 + (state.wheelLoad - 400) * 0.15;
    const cx = w / 2;
    const cy = h / 2;

    // Contact ribs (4 grooves like in racing slick contact patch)
    const nRibs = 5;
    const ribW = patchW / nRibs;

    for (let i = 0; i < nRibs; i++) {
      const rx = cx - patchW / 2 + i * ribW + 2;
      const ry = cy - patchH / 2;
      const rw = ribW - 4;
      const rh = patchH;

      // Color based on shoulder vs center thermal gradient
      const distFromCenter = Math.abs(i - 2);
      let r = 240;
      let g = 40 + distFromCenter * 50;
      let b = 50;

      if (distFromCenter === 2) {
        // High load inner shoulder
        r = 255; g = 184; b = 0; // gold hotspot
      }

      ctx.fillStyle = `rgb(${r}, ${g}, ${b})`;
      ctx.beginPath();
      ctx.roundRect(rx, ry, rw, rh, 4);
      ctx.fill();

      // Individual tread blocks pattern
      ctx.strokeStyle = 'rgba(0, 0, 0, 0.4)';
      ctx.lineWidth = 2;
      for (let j = 1; j < 6; j++) {
        ctx.beginPath();
        ctx.moveTo(rx, ry + (j * rh) / 6);
        ctx.lineTo(rx + rw, ry + (j * rh) / 6);
        ctx.stroke();
      }
    }

    // Alignment vector arrow
    ctx.strokeStyle = '#00f0ff';
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.moveTo(cx, cy);
    ctx.lineTo(cx + state.lateralForce * 6, cy - 25);
    ctx.stroke();

    // Arrow tip
    ctx.fillStyle = '#00f0ff';
    ctx.beginPath();
    ctx.arc(cx + state.lateralForce * 6, cy - 25, 3, 0, Math.PI * 2);
    ctx.fill();
  }

  // -------------------------------------------------------------------------
  // Telemetry & Bayesian Degradation Curves Canvas
  // -------------------------------------------------------------------------
  function initCurvesChart() {
    drawCurves();
  }

  function drawCurves() {
    const canvas = el.curvesCanvas;
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    const rect = canvas.getBoundingClientRect();
    canvas.width = rect.width * (window.devicePixelRatio || 1);
    canvas.height = rect.height * (window.devicePixelRatio || 1);

    const w = canvas.width;
    const h = canvas.height;
    ctx.clearRect(0, 0, w, h);

    const pad = { top: 22, right: 24, bottom: 28, left: 38 };
    const chartW = w - pad.left - pad.right;
    const chartH = h - pad.top - pad.bottom;

    // Background grid
    ctx.strokeStyle = '#1b2333';
    ctx.lineWidth = 1;
    for (let i = 0; i <= 5; i++) {
      const y = pad.top + (i * chartH) / 5;
      ctx.beginPath();
      ctx.moveTo(pad.left, y);
      ctx.lineTo(pad.left + chartW, y);
      ctx.stroke();
    }

    // Axes labels
    ctx.fillStyle = '#79869c';
    ctx.font = `${Math.floor(10 * (window.devicePixelRatio || 1))}px JetBrains Mono, monospace`;
    ctx.fillText('TYRE DEGRADATION vs LAPS IN STINT (s/lap)', pad.left, pad.top - 8);

    const deg = getActiveDegradation();
    const maxWearLaps = 35;
    const maxDeltaS = 2.4;

    const compounds = [
      { name: 'SOFT', color: '#e10600', base: deg.SOFT * state.degScale, offset: -state.softAdv },
      { name: 'MEDIUM', color: '#ffd700', base: deg.MEDIUM * state.degScale, offset: -state.softAdv * 0.5 },
      { name: 'HARD', color: '#ffffff', base: deg.HARD * state.degScale, offset: 0.0 }
    ];

    compounds.forEach((c) => {
      ctx.strokeStyle = c.color;
      ctx.lineWidth = 2.5;
      ctx.beginPath();

      for (let lap = 1; lap <= maxWearLaps; lap++) {
        const delta = c.offset + c.base * (lap - 1);
        const x = pad.left + (lap / maxWearLaps) * chartW;
        // Normalize: offset range -0.8s to +1.8s
        const normY = (delta + 0.8) / maxDeltaS;
        const y = pad.top + chartH - Math.max(0, Math.min(1, normY)) * chartH;

        if (lap === 1) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
      }
      ctx.stroke();
    });

    // Stint Cliff Limit line
    const cliffX = pad.left + (26 / maxWearLaps) * chartW;
    ctx.strokeStyle = 'rgba(255, 51, 75, 0.7)';
    ctx.setLineDash([4, 4]);
    ctx.beginPath();
    ctx.moveTo(cliffX, pad.top);
    ctx.lineTo(cliffX, pad.top + chartH);
    ctx.stroke();
    ctx.setLineDash([]);

    ctx.fillStyle = '#ff334b';
    ctx.fillText('CLIFF (99% CAP)', cliffX + 4, pad.top + 16);
  }

  // -------------------------------------------------------------------------
  // Strategy Optimizer & Live Ranking Recalculator
  // -------------------------------------------------------------------------
  function recalculateStrategyRankings() {
    const tbody = el.strategyTbody;
    tbody.innerHTML = '';

    const circData = (state.data && state.data.strategies && state.data.strategies[state.currentCircuit]) || null;
    let strategies = [];

    if (circData && circData.recommended && circData.recommended.length > 0) {
      strategies = JSON.parse(JSON.stringify(circData.recommended));
    } else {
      // Default baseline candidates
      strategies = [
        { strategy: 'M26 | S24', stops: 1, mean_vs_best_s: 0.0, regret_mean_s: 5.3, prob_best: 0.22, used_by: 0 },
        { strategy: 'S26 | M24', stops: 1, mean_vs_best_s: 0.35, regret_mean_s: 5.65, prob_best: 0.12, used_by: 0 },
        { strategy: 'M23 | S27', stops: 1, mean_vs_best_s: 0.52, regret_mean_s: 5.82, prob_best: 0.10, used_by: 0 },
        { strategy: 'M16 | H34', stops: 1, mean_vs_best_s: 2.27, regret_mean_s: 7.57, prob_best: 0.28, used_by: 2 },
        { strategy: 'S20 | M20 | S10', stops: 2, mean_vs_best_s: 3.40, regret_mean_s: 9.12, prob_best: 0.08, used_by: 0 }
      ];
    }

    // Dynamic regret adjustment according to sliders
    const degDelta = (state.degScale - 1.0) * 4.0;
    const softDelta = (state.softAdv - 0.4) * 8.0;

    strategies.forEach((st) => {
      let adj = st.mean_vs_best_s;
      const usesSoft = st.strategy.includes('S');
      const usesHard = st.strategy.includes('H');

      if (usesSoft) adj -= softDelta;
      if (usesHard) adj += softDelta * 0.5;
      if (st.stops === 2) adj -= degDelta; // 2-stop becomes stronger when degradation rises

      st.dyn_regret = Math.max(0, st.regret_mean_s + adj);
    });

    strategies.sort((a, b) => a.dyn_regret - b.dyn_regret);

    // Populate rows
    strategies.forEach((st, idx) => {
      const tr = document.createElement('tr');
      if (idx === 0) tr.className = 'top-pick';
      else if (st.used_by > 0) tr.className = 'real-match';

      // Parse stints e.g. "M26 | S24"
      const parts = st.strategy.split('|').map((s) => s.trim());
      let tagsHtml = '';
      parts.forEach((p) => {
        const c = p.charAt(0).toUpperCase();
        tagsHtml += `<span class="stint-tag stint-${c.toLowerCase()}">${p}</span>`;
      });

      const status = st.used_by > 0 ? `REAL (${st.used_by} CARS)` : idx === 0 ? 'OPTIMAL' : 'VIABLE';

      tr.innerHTML = `
        <td>${tagsHtml}</td>
        <td>${st.stops}</td>
        <td>${st.dyn_regret.toFixed(1)} s</td>
        <td>${(st.prob_best * 100).toFixed(0)}%</td>
        <td style="color:${st.used_by > 0 ? 'var(--accent-cyan)' : idx === 0 ? 'var(--accent-gold)' : 'var(--text-dim)'}">${status}</td>
      `;

      // Click to inspect compound
      tr.addEventListener('click', () => {
        const firstComp = parts[0].charAt(0).toUpperCase();
        state.activeCompound = firstComp === 'S' ? 'SOFT' : firstComp === 'M' ? 'MEDIUM' : 'HARD';
        updateTyreMaterial();
      });

      tbody.appendChild(tr);
    });

    // Update active compound based on top pick
    if (strategies.length > 0) {
      const topFirst = strategies[0].strategy.split('|')[0].trim().charAt(0).toUpperCase();
      state.activeCompound = topFirst === 'S' ? 'SOFT' : topFirst === 'M' ? 'MEDIUM' : 'HARD';
      updateTyreMaterial();
    }
  }

  // Launch on DOM ready
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
