/**
 * f1strat // High-Precision Telemetry HUD & Bayesian Strategy Engine
 * Professional Motorsport Engineering Cockpit (Three.js WebGL + 2D FEA Heatmaps)
 */

(function () {
  'use strict';

  // Master State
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
    lapDistance: 6201, // meters
    carProgress: 0.28,
    speed: 284,
    camber: -3.2,
    slipAngle: 3.8,
    wheelLoad: 436,
    lateralForce: -3.84,
    aligningTorque: 36.2,
    telemetryHistory: []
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
  // Data Loading
  // -------------------------------------------------------------------------
  async function loadData() {
    if (window.F1_DASHBOARD_DATA) {
      state.data = window.F1_DASHBOARD_DATA;
      return;
    }
    try {
      const resp = await fetch('data.json');
      if (resp.ok) state.data = await resp.json();
    } catch (e) {
      console.warn('Using built-in telemetry fallback.');
    }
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
      drawCurves();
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

    if (state.data && state.data.pit_loss && state.data.pit_loss[state.currentCircuit]) {
      const pl = state.data.pit_loss[state.currentCircuit];
      el.lblPitLoss.textContent = `${pl.median_loss.toFixed(1)} ± ${pl.sd.toFixed(1)} s`;
    }

    if (state.data && state.data.neutralisation && state.data.neutralisation[state.currentCircuit]) {
      const neut = state.data.neutralisation[state.currentCircuit].SC;
      if (neut) el.lblScRate.textContent = `${neut.rate} / race (avg ${neut.mean_laps} laps)`;
    }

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
  // Circuit GPS Map Rendering (Clean thin line with speed styling)
  // -------------------------------------------------------------------------
  let pathLength = 0;

  function renderTrackMap() {
    const coords = (state.data && state.data.track_coords && state.data.track_coords[state.currentCircuit]) ||
                   [[15, 85], [50, 85], [85, 85], [88, 82], [88, 70], [85, 68], [70, 68], [65, 65], [65, 45], [72, 40], [85, 38], [88, 30], [85, 22], [70, 20], [40, 20], [20, 22], [15, 30], [18, 42], [25, 48], [25, 65], [18, 70]];

    let d = `M ${coords[0][0]} ${coords[0][1]}`;
    for (let i = 1; i < coords.length; i++) {
      d += ` L ${coords[i][0]} ${coords[i][1]}`;
    }
    d += ' Z';

    el.trackPathBg.setAttribute('d', d);
    el.trackPathBg.setAttribute('stroke', '#1a2436');
    el.trackPathBg.setAttribute('stroke-width', '4');

    el.trackPathLine.setAttribute('d', d);
    el.trackPathLine.setAttribute('stroke', '#00f0ff');
    el.trackPathLine.setAttribute('stroke-width', '1.8');

    pathLength = el.trackPathLine.getTotalLength();
  }

  // -------------------------------------------------------------------------
  // Telemetry Loop (60 FPS)
  // -------------------------------------------------------------------------
  let lastTime = performance.now();

  function startTelemetryLoop() {
    function loop(t) {
      const dt = (t - lastTime) / 1000;
      lastTime = t;

      state.carProgress = (state.carProgress + (dt * 0.025)) % 1.0;
      if (pathLength > 0) {
        const pt = el.trackPathLine.getPointAtLength(state.carProgress * pathLength);
        el.carDot.setAttribute('cx', pt.x);
        el.carDot.setAttribute('cy', pt.y);
      }

      state.currentLap = Math.floor(state.carProgress * state.totalLaps) + 1;
      el.lblCurrentLap.textContent = `Lap ${state.currentLap} / ${state.totalLaps}`;

      // Pit window status
      const pitWinStart = Math.floor(state.totalLaps * 0.32);
      const pitWinEnd = Math.floor(state.totalLaps * 0.48);
      if (state.currentLap >= pitWinStart && state.currentLap <= pitWinEnd) {
        el.pitWindowBanner.className = 'window-banner open';
        el.pitWindowBanner.textContent = `PIT WINDOW: OPEN (LAPS ${pitWinStart}-${pitWinEnd})`;
      } else {
        el.pitWindowBanner.className = 'window-banner closed';
        el.pitWindowBanner.textContent = `PIT WINDOW: CLOSED (TARGET LAP ${pitWinStart + 3})`;
      }

      // Cornering dynamics
      const cornerPhase = Math.sin(t * 0.003);
      const cornerSharpness = Math.sin(t * 0.006);

      state.speed = Math.floor(250 + 65 * Math.sin(t * 0.0018));
      state.camber = -3.4 + 0.5 * cornerPhase;
      state.slipAngle = Math.abs(2.2 + 2.5 * cornerSharpness);
      state.wheelLoad = Math.floor(390 + 95 * Math.abs(cornerPhase));
      state.lateralForce = -(2.1 + 2.2 * cornerPhase);
      state.aligningTorque = 28 + 14 * Math.abs(cornerSharpness);

      // Save for live graph
      state.telemetryHistory.push({
        time: t,
        speed: state.speed,
        load: state.wheelLoad,
        latG: -state.lateralForce * 0.95
      });
      if (state.telemetryHistory.length > 120) state.telemetryHistory.shift();

      // Update text HUD
      el.hudSpeed.textContent = `${state.speed} km/h`;
      el.hudCamber.textContent = `${state.camber.toFixed(2)}°`;
      el.hudSlip.textContent = `${state.slipAngle.toFixed(2)}°`;
      el.metricFz.textContent = `${state.wheelLoad} kg`;
      el.metricFy.textContent = `${state.lateralForce.toFixed(2)} kN`;
      el.metricMz.textContent = `${state.aligningTorque.toFixed(1)} Nm`;
      el.metricArea.textContent = `${(21000 + state.wheelLoad * 1.6).toLocaleString()} mm²`;
      el.metricPress.textContent = `${(21.6 + state.wheelLoad * 0.003).toFixed(1)} psi`;
      el.metricDeflect.textContent = `${(14.2 + state.wheelLoad * 0.005).toFixed(1)} mm`;

      // Thermal zones
      const tempBase = 96 + state.wheelLoad * 0.045;
      const tIn = Math.floor(tempBase + 7 * Math.abs(cornerPhase));
      const tMid = Math.floor(tempBase);
      const tOut = Math.floor(tempBase - 5 * Math.abs(cornerPhase));
      el.tzIn.textContent = `IN ${tIn}°C`;
      el.tzMid.textContent = `MID ${tMid}°C`;
      el.tzOut.textContent = `OUT ${tOut}°C`;

      // 3D Wheel Animation
      if (tyreMesh && wheelPivot) {
        tyreMesh.rotation.x += (state.speed / 280) * 0.12;
        rimGroup.rotation.x += (state.speed / 280) * 0.12;
        discMesh.rotation.x += (state.speed / 280) * 0.12;

        wheelPivot.rotation.y = cornerPhase * 0.07; // Steering
        wheelPivot.rotation.z = (state.camber * Math.PI) / 180; // Camber
      }

      drawContactPatch();
      drawCurves();

      requestAnimationFrame(loop);
    }
    requestAnimationFrame(loop);
  }

  // -------------------------------------------------------------------------
  // 3D Tyre Visualizer: Photorealistic Curved Carcass & BBS Rim
  // -------------------------------------------------------------------------
  let scene, camera, renderer, wheelPivot, tyreMesh, rimGroup, sidewallStripe, discMesh;

  function init3DTyre() {
    const container = el.tyreCanvasContainer;
    const width = container.clientWidth || 360;
    const height = container.clientHeight || 220;

    if (typeof THREE === 'undefined') {
      console.warn('Three.js offline.');
      return;
    }

    scene = new THREE.Scene();
    scene.fog = new THREE.FogExp2(0x080a0f, 0.08);

    camera = new THREE.PerspectiveCamera(36, width / height, 0.1, 50);
    // Authentic 3/4 front isometric perspective view
    camera.position.set(2.4, 1.3, 2.5);
    camera.lookAt(0, -0.05, 0);

    renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
    renderer.setSize(width, height);
    renderer.setPixelRatio(window.devicePixelRatio || 1);
    renderer.shadowMap.enabled = true;
    container.innerHTML = '';
    container.appendChild(renderer.domElement);

    // Studio Lighting
    const ambLight = new THREE.AmbientLight(0xffffff, 0.7);
    scene.add(ambLight);

    const keyLight = new THREE.DirectionalLight(0xfff4e0, 1.4);
    keyLight.position.set(4, 5, 3);
    keyLight.castShadow = true;
    scene.add(keyLight);

    const rimLight = new THREE.DirectionalLight(0x00f0ff, 1.0);
    rimLight.position.set(-4, -1, 3);
    scene.add(rimLight);

    const goldFill = new THREE.DirectionalLight(0xe5a93c, 0.8);
    goldFill.position.set(1, -3, 2);
    scene.add(goldFill);

    wheelPivot = new THREE.Group();
    scene.add(wheelPivot);

    // 1. Realistic Curved F1 Tyre Profile using LatheGeometry
    const points = [];
    // Cross-section contour of an authentic curved racing slick
    points.push(new THREE.Vector2(0.55, -0.34)); // rim bead inner
    points.push(new THREE.Vector2(0.68, -0.36)); // sidewall bulge
    points.push(new THREE.Vector2(0.82, -0.34)); // shoulder curve
    points.push(new THREE.Vector2(0.88, -0.28)); // shoulder round
    points.push(new THREE.Vector2(0.89, -0.15)); // tread
    points.push(new THREE.Vector2(0.895, 0.0));  // crown center
    points.push(new THREE.Vector2(0.89, 0.15));  // tread
    points.push(new THREE.Vector2(0.88, 0.28));  // shoulder round
    points.push(new THREE.Vector2(0.82, 0.34));  // outer shoulder
    points.push(new THREE.Vector2(0.68, 0.36));  // outer sidewall
    points.push(new THREE.Vector2(0.55, 0.34));  // outer bead

    const latheGeo = new THREE.LatheGeometry(points, 48);
    const tyreMat = new THREE.MeshStandardMaterial({
      color: 0x14161b,
      roughness: 0.65,
      metalness: 0.15
    });
    tyreMesh = new THREE.Mesh(latheGeo, tyreMat);
    tyreMesh.rotation.z = Math.PI / 2;
    wheelPivot.add(tyreMesh);

    // 2. Coloured Pirelli Sidewall Stripe
    const stripeGeo = new THREE.TorusGeometry(0.70, 0.022, 16, 64);
    const stripeMat = new THREE.MeshBasicMaterial({ color: 0xffb800 });
    sidewallStripe = new THREE.Mesh(stripeGeo, stripeMat);
    sidewallStripe.position.set(0.355, 0, 0);
    sidewallStripe.rotation.y = Math.PI / 2;
    wheelPivot.add(sidewallStripe);

    // 3. BBS 10-Spoke Forged Gold Rim & Hub
    rimGroup = new THREE.Group();
    wheelPivot.add(rimGroup);

    // Rim Outer Lip (Gold)
    const rimLipGeo = new THREE.CylinderGeometry(0.54, 0.54, 0.65, 36, 1, true);
    const rimMat = new THREE.MeshStandardMaterial({
      color: 0xc89d46, // Metallic Racing Gold
      metalness: 0.85,
      roughness: 0.3
    });
    const rimLip = new THREE.Mesh(rimLipGeo, rimMat);
    rimLip.rotation.z = Math.PI / 2;
    rimGroup.add(rimLip);

    // Central Wheel Hub (Titanium)
    const hubGeo = new THREE.CylinderGeometry(0.18, 0.18, 0.68, 24);
    const hubMat = new THREE.MeshStandardMaterial({ color: 0x222630, metalness: 0.9, roughness: 0.2 });
    const hubMesh = new THREE.Mesh(hubGeo, hubMat);
    hubMesh.rotation.z = Math.PI / 2;
    rimGroup.add(hubMesh);

    // Anodized Locking Nut (Cyan)
    const nutGeo = new THREE.CylinderGeometry(0.08, 0.08, 0.74, 6);
    const nutMat = new THREE.MeshStandardMaterial({ color: 0x00f0ff, metalness: 0.95, roughness: 0.15 });
    const nutMesh = new THREE.Mesh(nutGeo, nutMat);
    nutMesh.rotation.z = Math.PI / 2;
    rimGroup.add(nutMesh);

    // 10 Forged Rim Spokes
    const spokeGeo = new THREE.BoxGeometry(0.035, 0.42, 0.035);
    for (let s = 0; s < 10; s++) {
      const angle = (s * Math.PI * 2) / 10;
      const spoke = new THREE.Mesh(spokeGeo, rimMat);
      spoke.position.set(0.28, Math.sin(angle) * 0.30, Math.cos(angle) * 0.30);
      spoke.rotation.x = -angle;
      rimGroup.add(spoke);
    }

    // 4. Ventilated Carbon-Ceramic Brake Disc & Red Brembo Caliper
    const discGeo = new THREE.CylinderGeometry(0.42, 0.42, 0.05, 32);
    const discMat = new THREE.MeshStandardMaterial({ color: 0x3a3d45, metalness: 0.7, roughness: 0.5 });
    discMesh = new THREE.Mesh(discGeo, discMat);
    discMesh.rotation.z = Math.PI / 2;
    discMesh.position.set(0.08, 0, 0);
    wheelPivot.add(discMesh);

    const caliperGeo = new THREE.BoxGeometry(0.16, 0.22, 0.12);
    const caliperMat = new THREE.MeshStandardMaterial({ color: 0xe10600, metalness: 0.6, roughness: 0.3 });
    const caliperMesh = new THREE.Mesh(caliperGeo, caliperMat);
    caliperMesh.position.set(0.08, 0.34, 0.12);
    caliperMesh.rotation.x = 0.3;
    wheelPivot.add(caliperMesh);

    // 5. High-Tech Asphalt Ground Plane with Racing Grid
    const groundGeo = new THREE.PlaneGeometry(12, 12, 12, 12);
    const groundMat = new THREE.MeshStandardMaterial({
      color: 0x07090e,
      roughness: 0.95
    });
    const ground = new THREE.Mesh(groundGeo, groundMat);
    ground.rotation.x = -Math.PI / 2;
    ground.position.y = -0.895;
    scene.add(ground);

    // Kerbing / Racing Track Line
    const kerbGeo = new THREE.PlaneGeometry(0.28, 12);
    const kerbMat = new THREE.MeshBasicMaterial({ color: 0xe5a93c });
    const kerb = new THREE.Mesh(kerbGeo, kerbMat);
    kerb.rotation.x = -Math.PI / 2;
    kerb.position.set(0.32, -0.89, 0);
    scene.add(kerb);

    function anim() {
      requestAnimationFrame(anim);
      renderer.render(scene, camera);
    }
    anim();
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
    if (!sidewallStripe) return;
    const colors = {
      SOFT: 0xff2d55,
      MEDIUM: 0xffb800,
      HARD: 0xf8fafc
    };
    sidewallStripe.material.color.setHex(colors[state.activeCompound] || 0xffb800);

    el.hudCompound.className = `compound-pill comp-pill-${state.activeCompound.toLowerCase().substring(0, 4)}`;
    el.hudCompound.textContent = `${state.activeCompound} (C3)`;
  }

  // -------------------------------------------------------------------------
  // Contact Patch: 2D FEA Heatmap & Pressure Footprint
  // -------------------------------------------------------------------------
  function initContactPatch() {
    drawContactPatch();
  }

  function drawContactPatch() {
    const canvas = el.contactPatchCanvas;
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    const rect = canvas.getBoundingClientRect();
    canvas.width = rect.width * (window.devicePixelRatio || 1);
    canvas.height = rect.height * (window.devicePixelRatio || 1);

    const w = canvas.width;
    const h = canvas.height;
    ctx.clearRect(0, 0, w, h);

    const cx = w * 0.48;
    const cy = h * 0.48;

    // Technical coordinate crosshairs
    ctx.strokeStyle = '#1e2636';
    ctx.lineWidth = 1;
    ctx.setLineDash([3, 3]);
    ctx.beginPath();
    ctx.moveTo(cx, 15); ctx.lineTo(cx, h - 15);
    ctx.moveTo(15, cy); ctx.lineTo(w - 15, cy);
    ctx.stroke();
    ctx.setLineDash([]);

    // Tyre Footprint Ellipse under load
    const patchW = (w * 0.42) + (state.wheelLoad - 400) * 0.08;
    const patchH = (h * 0.62) + (state.wheelLoad - 400) * 0.12;

    // Outer FEA Heat Halo
    const haloGrad = ctx.createRadialGradient(cx, cy, patchW * 0.2, cx, cy, patchW * 0.85);
    haloGrad.addColorStop(0, 'rgba(255, 45, 85, 0.4)');
    haloGrad.addColorStop(0.5, 'rgba(255, 184, 0, 0.25)');
    haloGrad.addColorStop(0.85, 'rgba(0, 240, 255, 0.1)');
    haloGrad.addColorStop(1, 'rgba(0, 0, 0, 0)');
    ctx.fillStyle = haloGrad;
    ctx.beginPath();
    ctx.ellipse(cx, cy, patchW * 0.7, patchH * 0.6, 0, 0, Math.PI * 2);
    ctx.fill();

    // 5 Longitudinal Tread Ribs
    const nRibs = 5;
    const ribW = patchW / nRibs;

    for (let i = 0; i < nRibs; i++) {
      const rx = cx - patchW / 2 + i * ribW + 2;
      const ry = cy - patchH / 2;
      const rw = ribW - 3;
      const rh = patchH;

      // Thermal gradient: Inner shoulder (left) is hottest during negative camber
      const heatFactor = 1.0 - (i / (nRibs - 1)) * 0.4 + (state.wheelLoad - 400) * 0.002;
      const grad = ctx.createLinearGradient(rx, ry, rx, ry + rh);

      if (i === 0) {
        // Inboard shoulder hotspot (Intense Red/Gold)
        grad.addColorStop(0, '#ff1744');
        grad.addColorStop(0.5, '#ff9100');
        grad.addColorStop(1, '#ff1744');
      } else if (i === 1 || i === 2) {
        // Center ribs (Optimum Gold/Yellow)
        grad.addColorStop(0, '#ff9100');
        grad.addColorStop(0.5, '#ffd600');
        grad.addColorStop(1, '#ff9100');
      } else {
        // Outboard shoulder (Cyan/Green cooler)
        grad.addColorStop(0, '#00e676');
        grad.addColorStop(0.5, '#00f0ff');
        grad.addColorStop(1, '#00e676');
      }

      ctx.fillStyle = grad;
      ctx.beginPath();
      ctx.roundRect(rx, ry, rw, rh, 3);
      ctx.fill();

      // Horizontal micro-sipe blocks
      ctx.strokeStyle = 'rgba(0, 0, 0, 0.35)';
      ctx.lineWidth = 1.5;
      for (let s = 1; s <= 7; s++) {
        ctx.beginPath();
        ctx.moveTo(rx, ry + (s * rh) / 8);
        ctx.lineTo(rx + rw, ry + (s * rh) / 8);
        ctx.stroke();
      }
    }

    // Slip Angle & Force Vector Arrow (from center)
    const arrowLen = 35 + state.slipAngle * 4;
    const arrowAngle = (state.slipAngle * Math.PI) / 180;
    const ax = cx - Math.sin(arrowAngle) * arrowLen;
    const ay = cy - Math.cos(arrowAngle) * arrowLen;

    ctx.strokeStyle = '#00f0ff';
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.moveTo(cx, cy);
    ctx.lineTo(ax, ay);
    ctx.stroke();

    ctx.fillStyle = '#00f0ff';
    ctx.beginPath();
    ctx.arc(ax, ay, 3.5, 0, Math.PI * 2);
    ctx.fill();

    // Engineering dimension calipers
    ctx.strokeStyle = '#64748b';
    ctx.lineWidth = 1;
    ctx.font = `${Math.floor(8 * (window.devicePixelRatio || 1))}px JetBrains Mono`;
    ctx.fillStyle = '#94a3b8';

    // Width label
    ctx.fillText(`${Math.round(185 + (state.wheelLoad - 400) * 0.1)} mm`, cx - 18, cy + patchH / 2 + 12);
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

    const pad = { top: 22, right: 20, bottom: 24, left: 36 };
    const chartW = w - pad.left - pad.right;
    const chartH = h - pad.top - pad.bottom;

    // Technical background grid
    ctx.strokeStyle = '#151b27';
    ctx.lineWidth = 1;
    for (let i = 0; i <= 4; i++) {
      const y = pad.top + (i * chartH) / 4;
      ctx.beginPath();
      ctx.moveTo(pad.left, y);
      ctx.lineTo(pad.left + chartW, y);
      ctx.stroke();
    }

    ctx.fillStyle = '#64748b';
    ctx.font = `${Math.floor(8.5 * (window.devicePixelRatio || 1))}px JetBrains Mono`;
    ctx.fillText('BAYESIAN TYRE DEGRADATION (s/lap wear)', pad.left, pad.top - 8);

    const deg = getActiveDegradation();
    const maxWearLaps = 32;

    const compounds = [
      { name: 'SOFT', color: '#ff2d55', base: deg.SOFT * state.degScale, offset: -state.softAdv },
      { name: 'MEDIUM', color: '#ffb800', base: deg.MEDIUM * state.degScale, offset: -state.softAdv * 0.5 },
      { name: 'HARD', color: '#f8fafc', base: deg.HARD * state.degScale, offset: 0.0 }
    ];

    // Plot compound curves
    compounds.forEach((c) => {
      ctx.strokeStyle = c.color;
      ctx.lineWidth = 2.2;
      ctx.beginPath();

      for (let lap = 1; lap <= maxWearLaps; lap++) {
        const delta = c.offset + c.base * (lap - 1);
        const x = pad.left + (lap / maxWearLaps) * chartW;
        const normY = (delta + 0.8) / 2.2;
        const y = pad.top + chartH - Math.max(0, Math.min(1, normY)) * chartH;

        if (lap === 1) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
      }
      ctx.stroke();
    });

    // Stint Cliff marker (99% quantile cap)
    const cliffX = pad.left + (25 / maxWearLaps) * chartW;
    ctx.strokeStyle = '#ff2d55';
    ctx.lineWidth = 1;
    ctx.setLineDash([3, 3]);
    ctx.beginPath();
    ctx.moveTo(cliffX, pad.top);
    ctx.lineTo(cliffX, pad.top + chartH);
    ctx.stroke();
    ctx.setLineDash([]);

    ctx.fillStyle = '#ff2d55';
    ctx.fillText('CLIFF (99% CAP)', cliffX + 4, pad.top + 14);

    // Live Scrub Line
    const scrubLap = (state.currentLap % maxWearLaps) || 1;
    const scrubX = pad.left + (scrubLap / maxWearLaps) * chartW;
    ctx.strokeStyle = 'rgba(0, 240, 255, 0.7)';
    ctx.lineWidth = 1.2;
    ctx.beginPath();
    ctx.moveTo(scrubX, pad.top);
    ctx.lineTo(scrubX, pad.top + chartH);
    ctx.stroke();
  }

  // -------------------------------------------------------------------------
  // Strategy Optimizer & Dynamic Regret Rankings
  // -------------------------------------------------------------------------
  function recalculateStrategyRankings() {
    const tbody = el.strategyTbody;
    tbody.innerHTML = '';

    const circData = (state.data && state.data.strategies && state.data.strategies[state.currentCircuit]) || null;
    let strategies = [];

    if (circData && circData.recommended && circData.recommended.length > 0) {
      strategies = JSON.parse(JSON.stringify(circData.recommended));
    } else {
      strategies = [
        { strategy: 'M26 | S24', stops: 1, mean_vs_best_s: 0.0, regret_mean_s: 5.3, prob_best: 0.22, used_by: 0 },
        { strategy: 'S26 | M24', stops: 1, mean_vs_best_s: 0.35, regret_mean_s: 5.65, prob_best: 0.12, used_by: 0 },
        { strategy: 'M16 | H34', stops: 1, mean_vs_best_s: 2.27, regret_mean_s: 7.57, prob_best: 0.28, used_by: 2 }
      ];
    }

    const degDelta = (state.degScale - 1.0) * 4.0;
    const softDelta = (state.softAdv - 0.4) * 8.0;

    strategies.forEach((st) => {
      let adj = st.mean_vs_best_s;
      const usesSoft = st.strategy.includes('S');
      const usesHard = st.strategy.includes('H');

      if (usesSoft) adj -= softDelta;
      if (usesHard) adj += softDelta * 0.5;
      if (st.stops === 2) adj -= degDelta;

      st.dyn_regret = Math.max(0, st.regret_mean_s + adj);
    });

    strategies.sort((a, b) => a.dyn_regret - b.dyn_regret);

    strategies.forEach((st, idx) => {
      const tr = document.createElement('tr');
      if (idx === 0) tr.className = 'optimal-row';
      else if (st.used_by > 0) tr.className = 'real-row';

      const parts = st.strategy.split('|').map((s) => s.trim());
      let badgesHtml = '';
      parts.forEach((p) => {
        const c = p.charAt(0).toUpperCase();
        badgesHtml += `<span class="stint-badge badge-${c.toLowerCase()}">${p}</span>`;
      });

      const status = st.used_by > 0 ? `REAL (${st.used_by})` : idx === 0 ? 'OPTIMAL' : 'VIABLE';

      tr.innerHTML = `
        <td>${badgesHtml}</td>
        <td>${st.stops}</td>
        <td>${st.dyn_regret.toFixed(1)}s</td>
        <td>${(st.prob_best * 100).toFixed(0)}%</td>
        <td style="color:${st.used_by > 0 ? 'var(--cyan)' : idx === 0 ? 'var(--gold)' : 'var(--text-muted)'}">${status}</td>
      `;

      tr.addEventListener('click', () => {
        const firstComp = parts[0].charAt(0).toUpperCase();
        state.activeCompound = firstComp === 'S' ? 'SOFT' : firstComp === 'M' ? 'MEDIUM' : 'HARD';
        updateTyreMaterial();
      });

      tbody.appendChild(tr);
    });

    if (strategies.length > 0) {
      const topFirst = strategies[0].strategy.split('|')[0].trim().charAt(0).toUpperCase();
      state.activeCompound = topFirst === 'S' ? 'SOFT' : topFirst === 'M' ? 'MEDIUM' : 'HARD';
      updateTyreMaterial();
    }
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
