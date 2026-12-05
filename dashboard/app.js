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
    telemetryHistory: [],
    replayRows: [],
    replayClock: 0,
    replayPaused: false,
    replayRate: 1,
    currentLapTime: null,
    currentTyreLife: 0,
    wearPct: 0,
    trackTemp: null,
    airTemp: null,
    rainfall: false,
    isSc: false,
    isVsc: false,
    telemetryMode: 'HISTORICAL REPLAY',
    replayDriverResolved: true,
    driverLapTime: null,
    pitStops: [],
    selectedStrategyCompound: null,
    modelRecommendedCompound: null,
    replayFraction: 0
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
    speedSegmentsLayer: document.getElementById('speed-segments-layer'),
    drsZonesLayer: document.getElementById('drs-zones-layer'),
    sectorLayer: document.getElementById('sector-layer'),
    cornerLayer: document.getElementById('corner-layer'),
    carDot: document.getElementById('car-dot'),
    carHalo: document.getElementById('car-halo'),
    replayProgress: document.getElementById('replay-progress'),
    replayClockLabel: document.getElementById('replay-clock-label'),
    replayRuntimeLabel: document.getElementById('replay-runtime-label'),
    circuitHeaderTitle: document.getElementById('circuit-header-title'),
    circuitLapsBadge: document.getElementById('circuit-laps-badge'),
    geometrySourceBadge: document.getElementById('geometry-source-badge'),
    geometryDetailBadge: document.getElementById('geometry-detail-badge'),
    lblPitLoss: document.getElementById('lbl-pit-loss'),
    lblScRate: document.getElementById('lbl-sc-rate'),
    strategyScope: document.getElementById('strategy-scope'),
    pitHistory: document.getElementById('pit-history'),
    lblRejoinGap: document.getElementById('lbl-rejoin-gap'),
    lblUndercut: document.getElementById('lbl-undercut'),
    lblCurrentLap: document.getElementById('lbl-current-lap'),
    pitWindowBanner: document.getElementById('pit-window-banner'),
    curvesCanvas: document.getElementById('curves-canvas'),
    contactPatchCanvas: document.getElementById('contact-patch-canvas'),
    tyreCanvasContainer: document.getElementById('tyre-canvas-container'),
    tyreStatusBadge: document.getElementById('tyre-status-badge'),
    telemetryModeDuplicate: document.getElementById('telemetry-mode-duplicate'),
    lapSummaryValue: document.getElementById('lap-summary-value'),
    lapSummarySpeed: document.getElementById('lap-summary-speed'),
    primaryStrategy: document.getElementById('primary-strategy'),
    primaryStints: document.getElementById('primary-stints'),
    primaryProb: document.getElementById('primary-prob'),
    replayToggle: document.getElementById('replay-toggle'),
    telemetryMode: document.getElementById('telemetry-mode')
  };

  // -------------------------------------------------------------------------
  // Initialization
  // -------------------------------------------------------------------------
  async function init() {
    setupEventListeners();
    await loadData();
    resetReplay();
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
    setupCustomControls();
    el.circuitSelect.addEventListener('change', (e) => {
      state.currentCircuit = e.target.value;
      state.selectedStrategyCompound = null;
      if (state.data && state.data.strategies[state.currentCircuit]) {
        state.totalLaps = state.data.strategies[state.currentCircuit].total_laps || 55;
      }
      resetReplay();
      renderAll();
    });

    el.seasonSelect.addEventListener('change', (e) => {
      state.currentSeason = e.target.value;
      resetReplay();
      renderAll();
    });

    el.driverSelect.addEventListener('change', (e) => {
      state.currentDriver = e.target.value;
      state.selectedStrategyCompound = null;
      resetReplay();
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
      el.dispDegScale.textContent = `${state.degScale.toFixed(2)}×`;
      recalculateStrategyRankings();
      drawCurves();
    });

    if (el.replayToggle) el.replayToggle.addEventListener('click', () => {
      state.replayPaused = !state.replayPaused;
      el.replayToggle.textContent = state.replayPaused ? 'PLAY' : 'PAUSE';
    });

    if (el.replayProgress) {
      const scrub = (event) => {
        const rows = state.replayRows || [];
        if (!rows.length) return;
        const duration = replayDuration(rows);
        const target = Math.max(0, Number(event.target.value) / 1000 * duration);
        state.replayClock = target;
        state.replayPaused = true;
        if (el.replayToggle) el.replayToggle.textContent = 'PLAY';
        applyReplayState(0);
      };
      el.replayProgress.addEventListener('input', scrub);
      el.replayProgress.addEventListener('change', scrub);
    }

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
    el.circuitHeaderTitle.textContent = `${state.currentCircuit.toUpperCase()} · ${state.currentDriver} RACE STRATEGY`;
    el.circuitLapsBadge.textContent = `${state.totalLaps} LAPS TOTAL`;
    const geometry = state.data && state.data.track_geometry && state.data.track_geometry[state.currentCircuit];
    if (el.geometrySourceBadge) {
      const selectedTrace = geometry && geometry.driver_traces && geometry.driver_traces[driverNumberForKey(state.currentDriver)];
      el.geometrySourceBadge.textContent = selectedTrace
        ? `OPENF1 GPS · ${state.currentDriver} SELECTED`
        : geometry && geometry.position_trace
          ? `REPRESENTATIVE MAP · SELECTED ${state.currentDriver}`
          : 'FALLBACK DISPLAY PATH';
    }
    if (el.geometryDetailBadge) {
      const selectedTrace = geometry && geometry.driver_traces && geometry.driver_traces[driverNumberForKey(state.currentDriver)];
      el.geometryDetailBadge.textContent = selectedTrace
        ? `DRIVER ${state.currentDriver} GPS SPEED · SHARED SHAPE`
        : 'REPRESENTATIVE TRACK · SPEED UNAVAILABLE';
    }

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

  // -------------------------------------------------------------------------
  // Phase 1 historical replay: measured lap state + explicitly estimated physics
  // -------------------------------------------------------------------------
  function getReplayRows() {
    const circuit = state.data && state.data.replay && state.data.replay[state.currentCircuit];
    if (!circuit || !circuit.drivers) return [];
    state.replayDriverResolved = Boolean(circuit.drivers[state.currentDriver]);
    return circuit.drivers[state.currentDriver] || [];
  }

  function driverNumberForKey(key) {
    return ({ VER: '1', NOR: '4', LEC: '16', HAM: '44' })[key] || '';
  }

  function replayDuration(rows = state.replayRows || []) {
    if (!rows.length) return 1;
    const last = rows[rows.length - 1];
    const lastStart = Number(last.elapsed_s);
    return Math.max(1, (Number.isFinite(lastStart) ? lastStart : 0) + (Number(last.lap_time_s) || 0));
  }

  function replayPitStops() {
    const race = state.data && state.data.replay && state.data.replay[state.currentCircuit];
    const saved = race && race.pit_stops && race.pit_stops[state.currentDriver];
    if (Array.isArray(saved)) return saved.map(stop => ({ ...stop, stint: null }));
    const drivers = race && race.drivers;
    const rows = drivers && drivers[state.currentDriver] || [];
    const stops = [];
    rows.forEach((row, index) => {
      if (!index) return;
      const previous = rows[index - 1];
      if (row.stint != null && previous.stint != null && Number(row.stint) > Number(previous.stint)) {
        stops.push({ lap: Number(row.lap), from: previous.compound, to: row.compound, stint: Number(row.stint) });
      }
    });
    return stops;
  }

  function renderPitHistory() {
    if (!el.pitHistory) return;
    if (!state.replayDriverResolved) {
      el.pitHistory.textContent = `${state.currentDriver} race history unavailable for ${state.currentCircuit}.`;
      return;
    }
    if (!state.pitStops.length) {
      el.pitHistory.textContent = 'No recorded pit stops in the available replay.';
      return;
    }
    el.pitHistory.innerHTML = state.pitStops.map((stop, index) => {
      const transition = stop.from !== 'UNKNOWN' && stop.to !== 'UNKNOWN' && stop.from !== stop.to
        ? ` · ${stop.from} → ${stop.to}`
        : '';
      const duration = stop.stationary_s != null && Number.isFinite(Number(stop.stationary_s))
        ? ` · ${Number(stop.stationary_s).toFixed(1)}s service`
        : '';
      return `<span><b>P${index + 1}</b> LAP ${stop.lap}${transition}${duration}</span>`;
    }).join('');
  }

  function resetReplay() {
    state.replayClock = 0;
    state.replayRows = getReplayRows();
    state.pitStops = replayPitStops();
    state.replayPaused = false;
    state.selectedStrategyCompound = null;
    if (el.replayToggle) el.replayToggle.textContent = 'PAUSE';
    renderPitHistory();
    if (state.replayRows.length) {
      state.currentLap = state.replayRows[0].lap;
      state.activeCompound = state.replayRows[0].compound;
      state.driverLapTime = Number(state.replayRows[0].lap_time_s) || null;
      if (el.replayProgress) el.replayProgress.value = '0';
      if (el.replayClockLabel) el.replayClockLabel.textContent = `LAP ${state.currentLap} · 0:00`;
    } else {
      state.currentTyreLife = 0;
      state.activeCompound = 'MEDIUM';
      state.telemetryMode = 'NO DRIVER REPLAY';
    }
  }

  function getPositionTrace() {
    const geometry = state.data && state.data.track_geometry && state.data.track_geometry[state.currentCircuit];
    const traces = geometry && geometry.driver_traces;
    const selected = traces && traces[driverNumberForKey(state.currentDriver)];
    if (selected && Array.isArray(selected.position_trace) && selected.position_trace.length) return selected.position_trace;
    return geometry && Array.isArray(geometry.position_trace) ? geometry.position_trace : [];
  }

  function positionSampleAt(clock) {
    const trace = getPositionTrace();
    if (!trace.length) return null;
    if (clock <= trace[0].t_s) return trace[0];
    let low = 1;
    let high = trace.length - 1;
    while (low < high) {
      const mid = (low + high) >> 1;
      if (Number(trace[mid].t_s) < clock) low = mid + 1;
      else high = mid;
    }
    for (let i = Math.max(1, low); i <= Math.min(trace.length - 1, low + 1); i++) {
      const b = trace[i];
      if (clock <= b.t_s) {
        const a = trace[i - 1];
        const span = Math.max(0.001, b.t_s - a.t_s);
        const f = Math.max(0, Math.min(1, (clock - a.t_s) / span));
        return {
          x: a.x + (b.x - a.x) * f,
          y: a.y + (b.y - a.y) * f,
          speed_kmh: a.speed_kmh == null ? b.speed_kmh : (b.speed_kmh == null ? a.speed_kmh : a.speed_kmh + (b.speed_kmh - a.speed_kmh) * f),
          t_s: clock
        };
      }
    }
    return trace[trace.length - 1];
  }

  function replaySampleAt(clock) {
    const rows = state.replayRows || [];
    if (!rows.length) return null;
    let elapsed = 0;
    for (const row of rows) {
      const rowStart = row.elapsed_s == null ? elapsed : Number(row.elapsed_s);
      const duration = Math.max(1, Number(row.lap_time_s) || 1);
      if (clock <= rowStart + duration) {
        return { row, fraction: Math.max(0, Math.min(1, (clock - rowStart) / duration)) };
      }
      elapsed = rowStart + duration;
    }
    return { row: rows[rows.length - 1], fraction: 1 };
  }

  function applyReplayState(dt) {
    const rows = state.replayRows || [];
    if (!rows.length) return false;
    if (!state.replayPaused) state.replayClock += dt * state.replayRate;
    const sample = replaySampleAt(state.replayClock);
    if (!sample) return false;
    const r = sample.row;
    const total = Math.max(state.totalLaps || 1, rows[rows.length - 1].lap || 1);
    state.currentLap = r.lap;
    state.replayFraction = sample.fraction;
    state.activeCompound = r.compound;
    updateTyreMaterial();
    state.carProgress = Math.max(0, Math.min(0.999, ((r.lap - 1) + sample.fraction) / total));
    const position = positionSampleAt(state.replayClock);
    const traceGeometry = state.data && state.data.track_geometry && state.data.track_geometry[state.currentCircuit];
    const selectedTrace = traceGeometry && traceGeometry.driver_traces && traceGeometry.driver_traces[driverNumberForKey(state.currentDriver)];
    const traceLapTime = Number(selectedTrace && selectedTrace.lap_time_s) || Number(traceGeometry && traceGeometry.lap_time_s) || Number(r.lap_time_s) || 1;
    const driverPaceFactor = Math.max(0.88, Math.min(1.12, traceLapTime / Math.max(1, Number(r.lap_time_s) || traceLapTime)));
    state.driverLapTime = Number(r.lap_time_s) || state.driverLapTime;
    state.speed = position && position.speed_kmh != null
      ? Math.round(position.speed_kmh * driverPaceFactor)
      : Math.round((state.lapDistance / Math.max(1, r.lap_time_s)) * 3.6);
    const deg = getActiveDegradation();
    const tyreAge = Number(r.tyre_life || 0);
    const wear = Math.max(0, Math.min(100, tyreAge * (deg[state.activeCompound] || 0.05) * 100));
    state.wearPct = wear;
    state.trackTemp = r.track_temp_c;
    state.airTemp = r.air_temp_c;
    state.rainfall = r.rainfall;
    state.isSc = r.is_sc;
    state.isVsc = r.is_vsc;
    state.currentLapTime = r.lap_time_s;
    state.currentTyreLife = tyreAge;

    // Physics values are estimates anchored to measured lap pace, tyre age, and weather.
    const paceFactor = Math.max(0.7, Math.min(1.25, 100 / Math.max(70, state.speed)));
    const cornerPhase = Math.sin((sample.fraction * Math.PI * 2) + (r.lap * 0.31));
    state.camber = -3.0 + 0.38 * cornerPhase;
    state.slipAngle = Math.abs(1.8 + 1.4 * cornerPhase) * paceFactor;
    state.wheelLoad = Math.round(390 + 82 * Math.abs(cornerPhase) + tyreAge * 0.4);
    state.lateralForce = -(2.0 + 1.7 * cornerPhase) * paceFactor;
    state.aligningTorque = 27 + 11 * Math.abs(cornerPhase);
    state.telemetryMode = 'HISTORICAL REPLAY';
    return true;
  }

  // Circuit GPS Map Rendering (Clean thin line with speed styling)
  // -------------------------------------------------------------------------
  let pathLength = 0;

  function renderTrackMap() {
    const coords = (state.data && state.data.track_coords && state.data.track_coords[state.currentCircuit]) ||
                   [[15, 85], [50, 85], [85, 85], [88, 82], [88, 70], [85, 68], [70, 68], [65, 65], [65, 45], [72, 40], [85, 38], [88, 30], [85, 22], [70, 20], [40, 20], [20, 22], [15, 30], [18, 42], [25, 48], [25, 65], [18, 70]];

    const midpoint = (a, b) => [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];
    const first = midpoint(coords[coords.length - 1], coords[0]);
    let d = `M ${first[0]} ${first[1]}`;
    for (let i = 0; i < coords.length; i++) {
      const point = coords[i];
      const next = midpoint(point, coords[(i + 1) % coords.length]);
      d += ` Q ${point[0]} ${point[1]} ${next[0]} ${next[1]}`;
    }
    d += ' Z';

    el.trackPathBg.setAttribute('d', d);
    el.trackPathBg.setAttribute('stroke', '#1a2436');
    el.trackPathBg.setAttribute('stroke-width', '4');

    el.trackPathLine.setAttribute('d', d);
    el.trackPathLine.setAttribute('stroke', '#00f0ff');
    el.trackPathLine.setAttribute('stroke-width', '1.8');

    pathLength = el.trackPathLine.getTotalLength();
    const geometry = state.data && state.data.track_geometry && state.data.track_geometry[state.currentCircuit];
    const selectedTrace = geometry && geometry.driver_traces && geometry.driver_traces[driverNumberForKey(state.currentDriver)];
    const trace = selectedTrace && selectedTrace.position_trace || (geometry && geometry.position_trace) || [];
    renderSpeedSegments(trace, coords);
    renderCircuitMetadata();
  }

  function renderSpeedSegments(trace, coords) {
    const layer = el.speedSegmentsLayer;
    if (!layer) return;
    layer.replaceChildren();
    if (!trace || trace.length < 2 || !coords || coords.length < 2) return;

    const sums = new Array(coords.length).fill(0);
    const counts = new Array(coords.length).fill(0);
    for (let i = 0; i < trace.length; i += 3) {
      const point = trace[i];
      const speed = Number(point.speed_kmh);
      if (!Number.isFinite(speed) || speed <= 0) continue;
      let nearest = 0;
      let distance = Infinity;
      for (let j = 0; j < coords.length; j++) {
        const dx = Number(point.x) - Number(coords[j][0]);
        const dy = Number(point.y) - Number(coords[j][1]);
        const squared = dx * dx + dy * dy;
        if (squared < distance) { distance = squared; nearest = j; }
      }
      sums[nearest] += speed;
      counts[nearest]++;
    }

    const speedsAtPoint = sums.map((sum, i) => counts[i] ? sum / counts[i] : null);
    const speeds = speedsAtPoint.filter(speed => speed !== null);
    if (!speeds.length) return;
    for (let i = 0; i < speedsAtPoint.length; i++) {
      if (speedsAtPoint[i] === null) {
        for (let offset = 1; offset < speedsAtPoint.length; offset++) {
          const before = speedsAtPoint[(i - offset + speedsAtPoint.length) % speedsAtPoint.length];
          const after = speedsAtPoint[(i + offset) % speedsAtPoint.length];
          if (before !== null || after !== null) {
            speedsAtPoint[i] = before !== null && after !== null ? (before + after) / 2 : (before ?? after);
            break;
          }
        }
      }
    }

    const minSpeed = Math.min(...speeds);
    const maxSpeed = Math.max(...speeds);
    const span = Math.max(1, maxSpeed - minSpeed);
    const colorAt = (speed) => {
      const t = Math.max(0, Math.min(1, (speed - minSpeed) / span));
      const stops = [[225, 83, 71], [235, 177, 83], [108, 201, 160], [86, 191, 216]];
      const scaled = t * (stops.length - 1);
      const idx = Math.min(stops.length - 2, Math.floor(scaled));
      const f = scaled - idx;
      const rgb = stops[idx].map((channel, j) => Math.round(channel + (stops[idx + 1][j] - channel) * f));
      return `rgb(${rgb.join(',')})`;
    };

    coords.forEach((point, index) => {
      const next = coords[(index + 1) % coords.length];
      const speed = (speedsAtPoint[index] + speedsAtPoint[(index + 1) % speedsAtPoint.length]) / 2;
      layer.appendChild(svgElement('line', {
        x1: point[0], y1: point[1], x2: next[0], y2: next[1], class: 'speed-segment',
        stroke: colorAt(speed), 'stroke-width': 1.8, 'stroke-linecap': 'round', opacity: 0.96
      }));
    });
  }

  function svgElement(name, attrs, text) {
    const node = document.createElementNS('http://www.w3.org/2000/svg', name);
    Object.entries(attrs || {}).forEach(([key, value]) => node.setAttribute(key, value));
    if (text) node.textContent = text;
    return node;
  }

  function renderCircuitMetadata() {
    [el.drsZonesLayer, el.sectorLayer, el.cornerLayer].forEach(layer => {
      if (layer) layer.replaceChildren();
    });
    const geometry = state.data && state.data.track_geometry && state.data.track_geometry[state.currentCircuit];
    const metadata = (geometry && geometry.metadata) || (state.data && state.data.circuit_metadata && state.data.circuit_metadata[state.currentCircuit]);
    if (!metadata) return;

    (metadata.drs_zones || []).forEach(zone => {
      const line = svgElement('line', {
        x1: zone.start[0], y1: zone.start[1], x2: zone.end[0], y2: zone.end[1],
        class: 'drs-zone-line'
      });
      line.appendChild(svgElement('title', {}, `${zone.label}: telemetry-derived active window`));
      el.drsZonesLayer.appendChild(line);
      el.drsZonesLayer.appendChild(svgElement('text', {
        x: zone.start[0], y: zone.start[1] - 2, class: 'drs-zone-label'
      }, zone.label));
    });

    (metadata.sectors || []).forEach(sector => {
      const x = Number(sector.x), y = Number(sector.y);
      el.sectorLayer.appendChild(svgElement('circle', { cx: x, cy: y, r: 2.1, class: 'sector-marker' }));
      el.sectorLayer.appendChild(svgElement('text', { x: x + 2.5, y: y - 2, class: 'sector-label' }, sector.label));
    });

    (metadata.corners || []).forEach(corner => {
      const x = Number(corner.x), y = Number(corner.y);
      const group = svgElement('g', { class: 'corner-marker' });
      group.appendChild(svgElement('circle', { cx: x, cy: y, r: 1.35 }));
      group.appendChild(svgElement('text', { x: x + 1.8, y: y + 1.2 }, corner.label));
      group.appendChild(svgElement('title', {}, `${corner.label}: curvature-derived candidate`));
      el.cornerLayer.appendChild(group);
    });
  }

  function setupCustomControls() {
    const controls = document.querySelectorAll('.custom-select');
    controls.forEach((control) => {
      const select = document.getElementById(control.dataset.select);
      const trigger = control.querySelector('.control-trigger');
      const value = control.querySelector('.control-value');
      const options = control.querySelectorAll('.control-menu button[data-value]');
      if (!select || !trigger || !value) return;

      const sync = () => {
        const selectedOption = Array.from(options).find((option) => option.dataset.value === select.value);
        value.innerHTML = selectedOption ? selectedOption.innerHTML : select.value;
        options.forEach((option) => option.classList.toggle('is-selected', option.dataset.value === select.value));
      };
      trigger.addEventListener('click', (event) => {
        event.stopPropagation();
        document.querySelectorAll('.custom-select.is-open').forEach((other) => {
          if (other !== control) other.classList.remove('is-open');
        });
        control.classList.toggle('is-open');
        trigger.setAttribute('aria-expanded', control.classList.contains('is-open') ? 'true' : 'false');
      });
      options.forEach((option) => option.addEventListener('click', () => {
        select.value = option.dataset.value;
        select.dispatchEvent(new Event('change', { bubbles: true }));
        sync();
        control.classList.remove('is-open');
        trigger.setAttribute('aria-expanded', 'false');
      }));
      sync();
    });
    document.addEventListener('click', () => {
      document.querySelectorAll('.custom-select.is-open').forEach((control) => {
        control.classList.remove('is-open');
        const trigger = control.querySelector('.control-trigger');
        if (trigger) trigger.setAttribute('aria-expanded', 'false');
      });
    });
  }

  // -------------------------------------------------------------------------
  // Telemetry Loop (60 FPS)
  // -------------------------------------------------------------------------
  let lastTime = performance.now();

  function startTelemetryLoop() {
    function loop(t) {
      const dt = Math.min(0.1, Math.max(0, (t - lastTime) / 1000));
      lastTime = t;

      if (!state.replayRows || !state.replayRows.length) state.carProgress = (state.carProgress + (dt * 0.025)) % 1.0;
      if (pathLength > 0) {
        const pt = el.trackPathLine.getPointAtLength(state.carProgress * pathLength);
        el.carDot.setAttribute('cx', pt.x);
        el.carDot.setAttribute('cy', pt.y);
      }

      const hasReplay = applyReplayState(dt);
      if (!hasReplay) {
        state.currentLap = Math.floor(state.carProgress * state.totalLaps) + 1;
      }
      const position = positionSampleAt(state.replayClock);
      if (position && pathLength > 0) {
        el.carDot.setAttribute('cx', position.x);
        el.carDot.setAttribute('cy', position.y);
        if (el.carHalo) {
          el.carHalo.setAttribute('cx', position.x);
          el.carHalo.setAttribute('cy', position.y);
        }
      }

      if (el.replayProgress && state.replayRows.length) {
        const duration = replayDuration();
        if (!state.replayPaused && state.replayClock >= duration) {
          state.replayClock = duration;
          state.replayPaused = true;
          if (el.replayToggle) el.replayToggle.textContent = 'PLAY';
        }
        const clock = Math.max(0, Math.min(duration, state.replayClock));
        el.replayProgress.value = String(Math.round(clock / duration * 1000));
        if (el.replayClockLabel) {
          const mins = Math.floor(clock / 60);
          const secs = Math.floor(clock % 60).toString().padStart(2, '0');
          el.replayClockLabel.textContent = `LAP ${state.currentLap} · ${mins}:${secs}`;
        }
        if (el.replayRuntimeLabel) {
          const totalMins = Math.floor(duration / 60);
          const totalSecs = Math.floor(duration % 60).toString().padStart(2, '0');
          el.replayRuntimeLabel.textContent = `OF ${totalMins}:${totalSecs}`;
        }
      }

      // Update measured/replay state and explicitly labelled estimates.
      el.lblCurrentLap.textContent = `Lap ${state.currentLap} / ${state.totalLaps}`;
      if (el.lapSummaryValue) el.lapSummaryValue.textContent = `LAP ${state.currentLap} / ${state.totalLaps}`;
      if (el.lapSummarySpeed) el.lapSummarySpeed.textContent = `${state.speed} KM/H`;
      const actualStop = state.pitStops.find(stop => stop.lap === state.currentLap);
      const nextStop = state.pitStops.find(stop => stop.lap > state.currentLap);
      const targetStop = actualStop || nextStop;
      const pitOpen = Boolean(nextStop && state.currentLap >= nextStop.lap - 2);
      el.pitWindowBanner.className = pitOpen || actualStop ? 'window-banner open' : 'window-banner closed';
      if (!state.replayRows.length) el.pitWindowBanner.textContent = 'NO DRIVER REPLAY';
      else if (actualStop) el.pitWindowBanner.textContent = `PIT IN · LAP ${actualStop.lap}`;
      else if (!targetStop) el.pitWindowBanner.textContent = state.pitStops.length ? 'STOPS COMPLETE' : 'NO RECORDED STOP';
      else el.pitWindowBanner.textContent = `NEXT PIT · LAP ${targetStop.lap}`;
      el.hudSpeed.textContent = `${state.speed} km/h`;
      el.hudCamber.textContent = `${state.camber.toFixed(2)}°`;
      el.hudSlip.textContent = `${state.slipAngle.toFixed(2)}°`;
      el.hudWearPct.textContent = `${(state.wearPct || 0).toFixed(1)}% (model)`;
      el.metricFz.textContent = `${state.wheelLoad} kg`;
      el.metricFy.textContent = `${state.lateralForce.toFixed(2)} kN`;
      el.metricMz.textContent = `${state.aligningTorque.toFixed(1)} Nm`;
      el.metricArea.textContent = `${(21000 + state.wheelLoad * 1.6).toLocaleString()} mm²`;
      el.metricPress.textContent = `${(21.6 + state.wheelLoad * 0.003).toFixed(1)} psi`;
      el.metricDeflect.textContent = `${(14.2 + state.wheelLoad * 0.005).toFixed(1)} mm`;
      const cornerPhase = Math.sin((state.currentLap * 0.31) + ((state.replayFraction || 0) * Math.PI * 2));
      const tempBase = (state.trackTemp || 28) + 67 + state.wheelLoad * 0.045 + (state.currentTyreLife || 0) * 0.15;
      el.tzIn.textContent = `IN ${Math.floor(tempBase + 7 * Math.abs(cornerPhase))}°C`;
      el.tzMid.textContent = `MID ${Math.floor(tempBase)}°C`;
      el.tzOut.textContent = `OUT ${Math.floor(tempBase - 5 * Math.abs(cornerPhase))}°C`;
      if (el.telemetryMode) el.telemetryMode.textContent = state.telemetryMode;
      if (el.telemetryModeDuplicate) el.telemetryModeDuplicate.textContent = state.telemetryMode;
      if (el.tyreStatusBadge) el.tyreStatusBadge.textContent = !state.replayDriverResolved
        ? `${state.currentDriver} DATA UNAVAILABLE`
        : `${state.activeCompound} // LAP ${state.currentLap} // AGE ${state.currentTyreLife}`;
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
    renderer.domElement.setAttribute('aria-label', 'Animated 3D racing tyre with compound sidewall marker');
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.outputEncoding = THREE.sRGBEncoding;
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 1.12;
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

    // Rounded slick profile: shoulder rolls and sidewall lip read like a real tire.
    const points = [
      [0.48, -0.34], [0.53, -0.37], [0.63, -0.38], [0.74, -0.355],
      [0.82, -0.31], [0.865, -0.24], [0.887, -0.14], [0.895, 0],
      [0.887, 0.14], [0.865, 0.24], [0.82, 0.31], [0.74, 0.355],
      [0.63, 0.38], [0.53, 0.37], [0.48, 0.34]
    ].map(([radius, axial]) => new THREE.Vector2(radius, axial));
    const latheGeo = new THREE.LatheGeometry(points, 96);
    const tyreMat = new THREE.MeshStandardMaterial({
      color: 0x141719,
      roughness: 0.96,
      metalness: 0.0
    });
    tyreMesh = new THREE.Mesh(latheGeo, tyreMat);
    tyreMesh.rotation.z = Math.PI / 2;
    wheelPivot.add(tyreMesh);

    // Shoulder embossing and subtle molded sidewall lettering rings.
    const shoulderGeo = new THREE.TorusGeometry(0.82, 0.012, 8, 96);
    const shoulderMat = new THREE.MeshStandardMaterial({ color: 0x252c31, roughness: 0.65, metalness: 0.05 });
    [-0.31, 0.31].forEach((x) => {
      const shoulder = new THREE.Mesh(shoulderGeo, shoulderMat);
      shoulder.position.set(x, 0, 0);
      shoulder.rotation.y = Math.PI / 2;
      wheelPivot.add(shoulder);
    });
    const sidewallRidgeGeo = new THREE.TorusGeometry(0.56, 0.008, 6, 96);
    [-0.365, 0.365].forEach((x) => {
      const ridge = new THREE.Mesh(sidewallRidgeGeo, shoulderMat);
      ridge.position.set(x, 0, 0);
      ridge.rotation.y = Math.PI / 2;
      wheelPivot.add(ridge);
    });

    // Compound stripe, switched live with the replayed tire.
    const stripeGeo = new THREE.TorusGeometry(0.718, 0.018, 10, 96);
    const stripeBase = new THREE.MeshBasicMaterial({ color: 0xe0b35f });
    sidewallStripe = new THREE.Mesh(stripeGeo, stripeBase);
    sidewallStripe.position.set(0.365, 0, 0);
    sidewallStripe.rotation.y = Math.PI / 2;
    wheelPivot.add(sidewallStripe);

    // Forged satin-alloy wheel, machined lip and restrained hardware highlights.
    rimGroup = new THREE.Group();
    wheelPivot.add(rimGroup);
    const rimMat = new THREE.MeshStandardMaterial({ color: 0x89949a, metalness: 0.82, roughness: 0.28 });
    const rimLipGeo = new THREE.TorusGeometry(0.535, 0.023, 12, 96);
    const rimLip = new THREE.Mesh(rimLipGeo, new THREE.MeshStandardMaterial({ color: 0xb5bec0, metalness: 0.9, roughness: 0.2 }));
    rimLip.position.set(0.335, 0, 0);
    rimLip.rotation.y = Math.PI / 2;
    rimGroup.add(rimLip);
    const innerLip = new THREE.Mesh(rimLipGeo, new THREE.MeshStandardMaterial({ color: 0x67737a, metalness: 0.85, roughness: 0.25 }));
    innerLip.position.set(-0.335, 0, 0);
    innerLip.rotation.y = Math.PI / 2;
    rimGroup.add(innerLip);
    // Central Wheel Hub (Titanium)
    const hubGeo = new THREE.CylinderGeometry(0.18, 0.18, 0.68, 24);
    const hubMat = new THREE.MeshStandardMaterial({ color: 0x53616a, metalness: 0.9, roughness: 0.22 });
    const hubMesh = new THREE.Mesh(hubGeo, hubMat);
    hubMesh.rotation.z = Math.PI / 2;
    rimGroup.add(hubMesh);

    // Anodized Locking Nut (Cyan)
    const nutGeo = new THREE.CylinderGeometry(0.08, 0.08, 0.74, 6);
    const nutMat = new THREE.MeshStandardMaterial({ color: 0xe0b35f, metalness: 0.95, roughness: 0.18 });
    const nutMesh = new THREE.Mesh(nutGeo, nutMat);
    nutMesh.rotation.z = Math.PI / 2;
    rimGroup.add(nutMesh);

    // Ten clean, swept spokes with tapered proportions.
    const spokeGeo = new THREE.BoxGeometry(0.032, 0.39, 0.052);
    for (let s = 0; s < 10; s++) {
      const angle = (s * Math.PI * 2) / 10 + 0.1;
      const spoke = new THREE.Mesh(spokeGeo, rimMat);
      spoke.position.set(0.28, Math.sin(angle) * 0.295, Math.cos(angle) * 0.295);
      spoke.rotation.x = -angle;
      spoke.rotation.y = 0.08;
      rimGroup.add(spoke);
    }
    const lugMat = new THREE.MeshStandardMaterial({ color: 0xc3cbca, metalness: 0.92, roughness: 0.2 });
    for (let s = 0; s < 5; s++) {
      const a = s * Math.PI * 2 / 5;
      const lug = new THREE.Mesh(new THREE.CylinderGeometry(0.023, 0.023, 0.03, 8), lugMat);
      lug.rotation.z = Math.PI / 2;
      lug.position.set(0.345, Math.sin(a) * 0.13, Math.cos(a) * 0.13);
      rimGroup.add(lug);
    }

    // Cross-drilled carbon-ceramic disc, visible through the spokes.
    const discMaterial = new THREE.MeshStandardMaterial({ color: 0x42494d, metalness: 0.68, roughness: 0.48 });
    const discGeo = new THREE.CylinderGeometry(0.42, 0.42, 0.05, 32);
    const discMat = discMaterial;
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

    // Five concentric ventilation rings and drilled rotor apertures.
    const rotorHoleMat = new THREE.MeshBasicMaterial({ color: 0x161b1e });
    for (let ring = 0; ring < 2; ring++) {
      const radius = ring === 0 ? 0.29 : 0.36;
      const count = ring === 0 ? 18 : 24;
      for (let i = 0; i < count; i++) {
        const a = i * Math.PI * 2 / count + ring * 0.11;
        const hole = new THREE.Mesh(new THREE.CylinderGeometry(0.014, 0.014, 0.058, 8), rotorHoleMat);
        hole.rotation.z = Math.PI / 2;
        hole.position.set(0.115, Math.sin(a) * radius, Math.cos(a) * radius);
        wheelPivot.add(hole);
      }
    }

    // Discreet technical floor with a soft studio halo.
    const groundGeo = new THREE.PlaneGeometry(12, 12, 12, 12);
    const groundMat = new THREE.MeshStandardMaterial({
      color: 0x07090e,
      roughness: 0.95
    });
    const ground = new THREE.Mesh(groundGeo, groundMat);
    ground.rotation.x = -Math.PI / 2;
    ground.position.y = -0.895;
    scene.add(ground);

    // Soft contact shadow under the slick replaces the decorative color strip.
    const shadowCanvas = document.createElement('canvas');
    shadowCanvas.width = shadowCanvas.height = 128;
    const shadowCtx = shadowCanvas.getContext('2d');
    const shadowGradient = shadowCtx.createRadialGradient(64, 64, 8, 64, 64, 62);
    shadowGradient.addColorStop(0, 'rgba(0, 0, 0, .62)');
    shadowGradient.addColorStop(.55, 'rgba(0, 0, 0, .3)');
    shadowGradient.addColorStop(1, 'rgba(0, 0, 0, 0)');
    shadowCtx.fillStyle = shadowGradient;
    shadowCtx.fillRect(0, 0, 128, 128);
    const shadow = new THREE.Mesh(
      new THREE.PlaneGeometry(2.15, 1.3),
      new THREE.MeshBasicMaterial({ map: new THREE.CanvasTexture(shadowCanvas), transparent: true, depthWrite: false })
    );
    shadow.rotation.x = -Math.PI / 2;
    shadow.position.set(0, -0.887, 0);
    scene.add(shadow);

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
      SOFT: 0xff4f6b,
      MEDIUM: 0xffb800,
      HARD: 0xf0f0f0
    };
    const displayCompound = state.selectedStrategyCompound || state.activeCompound || state.modelRecommendedCompound || 'MEDIUM';
    const color = colors[displayCompound] || colors.MEDIUM;
    sidewallStripe.material.color.setHex(color);
    if (el.hudCompound) {
      el.hudCompound.style.color = `#${color.toString(16).padStart(6, '0')}`;
      el.hudCompound.className = `compound-pill comp-pill-${displayCompound.toLowerCase().substring(0, 4)}-active`;
      el.hudCompound.textContent = displayCompound;
    }
    const marker = document.querySelector('.compound-dot');
    if (marker) marker.style.backgroundColor = `#${color.toString(16).padStart(6, '0')}`;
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

    const margin = Math.max(12, 16 * (window.devicePixelRatio || 1));
    const patchW = Math.min(w * 0.68, h * 1.22);
    const patchH = Math.min(h * 0.39, w * 0.46);
    const cx = w * 0.5;
    const cy = h * 0.52;
    if (patchW < 12 || patchH < 10) return;

    // Faint engineering datum lines.
    ctx.strokeStyle = 'rgba(120, 145, 154, .16)';
    ctx.lineWidth = Math.max(1, window.devicePixelRatio || 1);
    ctx.setLineDash([4, 6]);
    ctx.beginPath();
    ctx.moveTo(cx, margin); ctx.lineTo(cx, h - margin);
    ctx.moveTo(margin, cy); ctx.lineTo(w - margin, cy);
    ctx.stroke();
    ctx.setLineDash([]);

    // Smooth thermal field from estimated shoulder temperatures; not measured tyre telemetry.
    const tyreAges = Math.max(0, Number(state.currentTyreLife) || 0);
    const tempBase = (state.trackTemp || 28) + 67 + state.wheelLoad * 0.045 + tyreAges * 0.15;
    const inboard = tempBase + 7 * Math.abs(state.camber / 4.2);
    const center = tempBase;
    const outboard = tempBase - 5 * Math.abs(state.camber / 4.2);
    const target = 105;
    const spread = Math.max(11, Math.max(Math.abs(inboard - target), Math.abs(center - target), Math.abs(outboard - target)) + 8);
    const gradientColor = (ratio) => {
      const stops = [
        [0, [72, 145, 184]], [0.36, [96, 190, 179]], [0.58, [216, 190, 105]], [0.78, [235, 132, 73]], [1, [215, 77, 66]]
      ];
      const t = Math.max(0, Math.min(1, ratio));
      let i = 0;
      while (i < stops.length - 2 && t > stops[i + 1][0]) i++;
      const f = (t - stops[i][0]) / (stops[i + 1][0] - stops[i][0]);
      const rgb = stops[i][1].map((v, j) => Math.round(v + (stops[i + 1][1][j] - v) * f));
      return `rgb(${rgb.join(',')})`;
    };
    const blur = Math.max(8, patchH * 0.17);
    const halo = ctx.createRadialGradient(cx, cy, patchH * 0.12, cx, cy, patchW * 0.72);
    halo.addColorStop(0, 'rgba(225, 163, 86, .19)');
    halo.addColorStop(1, 'rgba(96, 176, 193, 0)');
    ctx.fillStyle = halo;
    ctx.beginPath();
    ctx.ellipse(cx, cy, patchW * 0.72, patchH * 1.8, 0, 0, Math.PI * 2);
    ctx.fill();

    const cellCount = 15;
    const cellGap = Math.max(2, 3 * (window.devicePixelRatio || 1));
    const cellW = (patchW - cellGap * (cellCount - 1)) / cellCount;
    const rows = 5;
    const cellH = (patchH - cellGap * (rows - 1)) / rows;
    const radius = Math.max(2, cellW * 0.18);
    const camberBias = Math.max(-1, Math.min(1, -state.camber / 5));

    ctx.save();
    ctx.shadowColor = 'rgba(0,0,0,.5)';
    ctx.shadowBlur = blur;
    for (let row = 0; row < rows; row++) {
      for (let col = 0; col < cellCount; col++) {
        const lateral = col / (cellCount - 1);
        const across = inboard * (1 - lateral) + outboard * lateral;
        const localTemp = across + (center - (inboard + outboard) / 2) * Math.sin(lateral * Math.PI) * 0.55
          + Math.sin((col + 1) * 1.13 + row * 0.74) * 1.8
          + (row === 0 || row === rows - 1 ? -1.5 : 0)
          + camberBias * (0.5 - lateral) * 4;
        const x = cx - patchW / 2 + col * (cellW + cellGap);
        const y = cy - patchH / 2 + row * (cellH + cellGap);
        const heat = Math.max(0, Math.min(1, 0.5 + (localTemp - target) / (spread * 2)));
        const fill = gradientColor(heat);
        ctx.fillStyle = fill;
        ctx.beginPath();
        ctx.roundRect(x, y, cellW, cellH, radius);
        ctx.fill();
      }
    }
    ctx.restore();

    // Crisp footprint outline, subtle horizontal grain, and force direction cue.
    ctx.strokeStyle = 'rgba(228, 237, 238, .24)';
    ctx.lineWidth = Math.max(1, window.devicePixelRatio || 1);
    ctx.beginPath();
    ctx.roundRect(cx - patchW / 2 - 4, cy - patchH / 2 - 4, patchW + 8, patchH + 8, 9);
    ctx.stroke();

    const arrowY = cy + patchH / 2 + Math.max(14, h * 0.12);
    const arrowX0 = cx - patchW * 0.31;
    const arrowX1 = cx + patchW * 0.31;
    ctx.strokeStyle = 'rgba(109, 200, 212, .78)';
    ctx.lineWidth = Math.max(1.4, 1.5 * (window.devicePixelRatio || 1));
    ctx.beginPath(); ctx.moveTo(arrowX0, arrowY); ctx.lineTo(arrowX1, arrowY); ctx.stroke();
    ctx.beginPath(); ctx.moveTo(arrowX1 - 5, arrowY - 4); ctx.lineTo(arrowX1, arrowY); ctx.lineTo(arrowX1 - 5, arrowY + 4); ctx.stroke();

    ctx.font = `${Math.max(8, Math.floor(8 * (window.devicePixelRatio || 1)))}px var(--mono, monospace)`;
    ctx.fillStyle = '#91a1a8';
    ctx.textAlign = 'center';
    ctx.fillText('LATERAL LOAD', cx, Math.max(11, cy - patchH / 2 - 8));
    ctx.textAlign = 'left';
    ctx.fillText(`IN ${Math.round(inboard)}°`, Math.max(3, cx - patchW / 2 - 3), Math.min(h - 3, cy + patchH / 2 + 18));
    ctx.textAlign = 'right';
    ctx.fillText(`OUT ${Math.round(outboard)}°`, Math.min(w - 3, cx + patchW / 2 + 3), Math.min(h - 3, cy + patchH / 2 + 18));
    ctx.textAlign = 'start';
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
    const ratio = Math.min(window.devicePixelRatio || 1, 2);
    const width = Math.max(1, Math.round(rect.width * ratio));
    const height = Math.max(1, Math.round(rect.height * ratio));
    if (canvas.width !== width || canvas.height !== height) {
      canvas.width = width;
      canvas.height = height;
    }
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
    const w = rect.width;
    const h = rect.height;
    ctx.clearRect(0, 0, w, h);

    const pad = { top: 12, right: 9, bottom: 21, left: 37 };
    const chartW = Math.max(1, w - pad.left - pad.right);
    const chartH = Math.max(1, h - pad.top - pad.bottom);
    const maxWearLaps = 32;
    const minDelta = -0.5;
    const maxDelta = 2.0;
    const xAt = lap => pad.left + (lap / maxWearLaps) * chartW;
    const yAt = delta => pad.top + chartH - (delta - minDelta) / (maxDelta - minDelta) * chartH;

    ctx.font = '8px "DM Mono", monospace';
    ctx.textBaseline = 'middle';
    ctx.textAlign = 'right';
    for (let tick = minDelta; tick <= maxDelta + 0.001; tick += 0.5) {
      const y = yAt(tick);
      ctx.strokeStyle = tick === 0 ? '#313a48' : '#1b222d';
      ctx.lineWidth = tick === 0 ? 1.1 : 0.7;
      ctx.beginPath();
      ctx.moveTo(pad.left, y);
      ctx.lineTo(pad.left + chartW, y);
      ctx.stroke();
      ctx.fillStyle = '#788394';
      ctx.fillText(`${tick > 0 ? '+' : ''}${tick.toFixed(1)}`, pad.left - 5, y);
    }

    ctx.textAlign = 'center';
    ctx.textBaseline = 'top';
    for (let lap = 0; lap <= maxWearLaps; lap += 8) {
      const x = xAt(lap);
      ctx.strokeStyle = '#202734';
      ctx.lineWidth = 0.7;
      ctx.beginPath();
      ctx.moveTo(x, pad.top);
      ctx.lineTo(x, pad.top + chartH);
      ctx.stroke();
      ctx.fillStyle = '#788394';
      ctx.fillText(String(lap), x, pad.top + chartH + 6);
    }

    const deg = getActiveDegradation();
    const compounds = [
      { name: 'SOFT', color: '#ff5262', base: deg.SOFT * state.degScale, offset: -state.softAdv },
      { name: 'MEDIUM', color: '#e0b35f', base: deg.MEDIUM * state.degScale, offset: -state.softAdv * 0.5 },
      { name: 'HARD', color: '#e9eff0', base: deg.HARD * state.degScale, offset: 0.0 }
    ];

    compounds.forEach(compound => {
      ctx.strokeStyle = compound.color;
      ctx.lineWidth = compound.name === state.activeCompound ? 2.7 : 1.8;
      ctx.lineJoin = 'round';
      ctx.beginPath();
      for (let lap = 0; lap <= maxWearLaps; lap++) {
        const delta = compound.offset + compound.base * Math.max(0, lap - 1);
        const x = xAt(lap);
        const y = yAt(delta);
        if (lap === 0) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
      }
      ctx.stroke();
    });

    // Replay age is a live guide; it is not a fitted tyre cliff.
    const stintAge = Math.max(0, Math.min(maxWearLaps, Number(state.currentTyreLife) || 0));
    const replayX = xAt(stintAge);
    ctx.strokeStyle = 'rgba(95, 208, 222, .88)';
    ctx.lineWidth = 1.1;
    ctx.setLineDash([3, 3]);
    ctx.beginPath();
    ctx.moveTo(replayX, pad.top);
    ctx.lineTo(replayX, pad.top + chartH);
    ctx.stroke();
    ctx.setLineDash([]);
  }

  // -------------------------------------------------------------------------
  // Strategy Optimizer & Dynamic Regret Rankings
  // -------------------------------------------------------------------------
  function recalculateStrategyRankings() {
    const tbody = el.strategyTbody;
    tbody.innerHTML = '';

    if (el.strategyScope) el.strategyScope.textContent = `${state.currentCircuit.toUpperCase()} · CIRCUIT-LEVEL MODEL · 2025 REPLAY`;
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

      tr.tabIndex = 0;
      tr.setAttribute('aria-label', `Select modelled strategy ${st.strategy}`);
      const selectStrategy = () => {
        const firstComp = parts[0].charAt(0).toUpperCase();
        state.selectedStrategyCompound = firstComp === 'S' ? 'SOFT' : firstComp === 'M' ? 'MEDIUM' : 'HARD';
        updateTyreMaterial();
      };
      tr.addEventListener('click', selectStrategy);
      tr.addEventListener('keydown', event => {
        if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); selectStrategy(); }
      });

      tbody.appendChild(tr);
    });

    if (strategies.length > 0) {
      const top = strategies[0];
      if (el.primaryStrategy) el.primaryStrategy.textContent = `${top.stops} STOP${top.stops === 1 ? '' : 'S'}`;
      if (el.primaryStints) el.primaryStints.textContent = top.strategy.replace(/\|/g, '→').replace(/M/g, 'MEDIUM ').replace(/S/g, 'SOFT ').replace(/H/g, 'HARD ').trim();
      if (el.primaryProb) el.primaryProb.textContent = `${(top.prob_best * 100).toFixed(0)}%`;
    }

    if (strategies.length > 0) {
      const topFirst = strategies[0].strategy.split('|')[0].trim().charAt(0).toUpperCase();
      state.modelRecommendedCompound = topFirst === 'S' ? 'SOFT' : topFirst === 'M' ? 'MEDIUM' : 'HARD';
      updateTyreMaterial();
    }
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
