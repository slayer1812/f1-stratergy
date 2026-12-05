from pathlib import Path
import json
import re
import subprocess

ROOT = Path(__file__).resolve().parents[2]
DASH = ROOT / 'dashboard'
DOCS = ROOT / 'docs'

# Extend the existing dashboard payload builder with historical lap replay data.
builder = ROOT / 'scripts' / 'build_dashboard_data.py'
text = builder.read_text(encoding='utf-8')
needle = "    full_payload = {\n        \"circuits\": sorted(list(pit_dict.keys())),"
insert = '''    # 7. Historical lap replay samples. These are measured lap-level fields;\n    # no per-frame GPS is claimed here. The browser interpolates a car marker\n    # along the current circuit path until Phase 2 adds position telemetry.\n    replay = {}\n    replay_circuits = [\"Las Vegas\", \"Catalunya\", \"Austin\", \"Jeddah\", \"Baku\", \"Hungaroring\"]\n    replay_drivers = [\"VER\", \"NOR\", \"LEC\", \"HAM\"]\n    if laps_path.exists():\n        for circ in replay_circuits:\n            cdf = df_laps[df_laps[\"Location\"] == circ].copy()\n            if cdf.empty:\n                continue\n            # Prefer 2025 for the held-out replay, then 2024, then latest data.\n            years = sorted(cdf[\"Year\"].dropna().unique().tolist(), reverse=True)\n            preferred_year = 2025 if 2025 in years else (2024 if 2024 in years else years[0])\n            ydf = cdf[cdf[\"Year\"] == preferred_year].copy()\n            replay[circ] = {\"year\": int(preferred_year), \"drivers\": {}}\n            for driver in replay_drivers:\n                ddf = ydf[ydf[\"Driver\"] == driver].sort_values([\"LapNumber\", \"LapStart\"])\n                if ddf.empty:\n                    continue\n                rows = []\n                for _, row in ddf.iterrows():\n                    if pd.isna(row.get(\"LapTimeS\")) or pd.isna(row.get(\"LapNumber\")):\n                        continue\n                    rows.append({\n                        \"lap\": int(row[\"LapNumber\"]),\n                        \"lap_time_s\": round(float(row[\"LapTimeS\"]), 3),\n                        \"compound\": str(row[\"Compound\"]),\n                        \"tyre_life\": int(row[\"TyreLife\"]) if pd.notna(row[\"TyreLife\"]) else None,\n                        \"stint\": int(row[\"Stint\"]) if pd.notna(row[\"Stint\"]) else None,\n                        \"track_temp_c\": round(float(row[\"TrackTemp\"]), 1) if pd.notna(row[\"TrackTemp\"]) else None,\n                        \"air_temp_c\": round(float(row[\"AirTemp\"]), 1) if pd.notna(row[\"AirTemp\"]) else None,\n                        \"rainfall\": bool(row[\"Rainfall\"]) if pd.notna(row[\"Rainfall\"]) else False,\n                        \"track_status\": str(row[\"TrackStatus\"]) if pd.notna(row[\"TrackStatus\"]) else \"1\",\n                        \"is_sc\": bool(row[\"is_sc\"]),\n                        \"is_vsc\": bool(row[\"is_vsc\"]),\n                        \"is_clean\": bool(row[\"is_clean\"]),\n                    })\n                if rows:\n                    replay[circ][\"drivers\"][driver] = rows\n\n    full_payload = {\n        \"circuits\": sorted(list(pit_dict.keys())),'''
if needle not in text:
    raise SystemExit('builder insertion point not found')
text = text.replace(needle, insert)
text = text.replace('        "track_coords": track_coords\n', '        "track_coords": track_coords,\n        "replay": replay,\n        "data_provenance": {\n            "replay": "measured lap-level OpenF1-derived fields; browser interpolation is not GPS telemetry",\n            "tyre_physics": "model estimate derived from posterior degradation, tyre age, lap pace, and weather",\n            "track_coords": "normalized circuit layout currently used for display; Phase 2 will replace with position-derived geometry"\n        }\n')
builder.write_text(text, encoding='utf-8')

# Dashboard markup: distinguish historical replay from live telemetry and estimates.
for folder in [DASH, DOCS]:
    html = folder / 'index.html'
    h = html.read_text(encoding='utf-8')
    h = h.replace('<span class="live-badge">\n        <span class="pulse-dot"></span>\n        <span>TELEMETRY SYNCHRONIZED</span>\n      </div>', '''<div class="live-badge replay-badge">\n        <span class="pulse-dot"></span>\n        <span id="telemetry-mode">HISTORICAL REPLAY</span>\n      </div>\n      <div class="replay-controls">\n        <button id="replay-toggle" type="button">PAUSE</button>\n        <span class="replay-rate-label">1x</span>\n      </div>''')
    h = h.replace('<span class="tag">ISO-532 FRICTION PROXY</span>', '<span class="tag">MODEL ESTIMATE // NOT DIRECT TELEMETRY</span>')
    h = h.replace('<span class="tag" id="tyre-status-badge">PIRELLI P-ZERO C3</span>', '<span class="tag" id="tyre-status-badge">HISTORICAL STINT STATE</span>')
    h = h.replace('<span class="lbl">ROTATION SPEED</span>', '<span class="lbl">LAP AVG SPEED</span>')
    h = h.replace('<span class="lbl">DYNAMIC CAMBER</span>', '<span class="lbl">CAMBER (EST)</span>')
    h = h.replace('<span class="lbl">SLIP ANGLE</span>', '<span class="lbl">SLIP ANGLE (EST)</span>')
    h = h.replace('<span class="lbl">WEAR ESTIMATE</span>', '<span class="lbl">WEAR MODEL</span>')
    h = h.replace('<span class="m-label">Wheel Load (Fz)</span>', '<span class="m-label">Wheel Load (EST)</span>')
    h = h.replace('<span class="m-label">Lateral Force (Fy)</span>', '<span class="m-label">Lateral Force (EST)</span>')
    h = h.replace('<span class="m-label">Hot Pressure</span>', '<span class="m-label">Pressure (EST)</span>')
    h = h.replace('<span class="m-label">Vertical Deflection</span>', '<span class="m-label">Deflection (EST)</span>')
    h = h.replace('<span class="m-label">Bayesian Deg / Lap</span>', '<span class="m-label">Bayesian Deg / Lap</span>')
    html.write_text(h, encoding='utf-8')

# Inject small replay CSS in both dashboard copies.
css_add = '''\n/* Phase 1: historical replay controls and provenance cues */\n.replay-badge { color: var(--cyan); border-color: rgba(0, 240, 255, 0.35); background: rgba(0, 240, 255, 0.08); }\n.replay-controls { display: flex; align-items: center; gap: 6px; }\n.replay-controls button { background: #0d121c; color: var(--cyan); border: 1px solid var(--border-bright); border-radius: 4px; padding: 4px 8px; font: 700 10px var(--font-mono); cursor: pointer; }\n.replay-controls button:hover { border-color: var(--gold); color: var(--gold); }\n.replay-rate-label { color: var(--text-muted); font-size: 10px; min-width: 18px; }\n'''
for folder in [DASH, DOCS]:
    css = folder / 'style.css'
    c = css.read_text(encoding='utf-8')
    if 'Phase 1: historical replay controls' not in c:
        css.write_text(c + css_add, encoding='utf-8')

# Patch application logic with a measured lap replay layer.
app_add = r'''
  // -------------------------------------------------------------------------
  // Phase 1 historical replay: measured lap state + explicitly estimated physics
  // -------------------------------------------------------------------------
  function getReplayRows() {
    const circuit = state.data && state.data.replay && state.data.replay[state.currentCircuit];
    if (!circuit || !circuit.drivers) return [];
    return circuit.drivers[state.currentDriver] || Object.values(circuit.drivers)[0] || [];
  }

  function resetReplay() {
    state.replayClock = 0;
    state.replayRows = getReplayRows();
    state.replayPaused = false;
    if (state.replayRows.length) {
      state.currentLap = state.replayRows[0].lap;
      state.activeCompound = state.replayRows[0].compound;
    }
  }

  function replaySampleAt(clock) {
    const rows = state.replayRows || [];
    if (!rows.length) return null;
    let elapsed = 0;
    for (const row of rows) {
      const duration = Math.max(1, Number(row.lap_time_s) || 1);
      if (clock <= elapsed + duration) {
        return { row, fraction: Math.max(0, Math.min(1, (clock - elapsed) / duration)) };
      }
      elapsed += duration;
    }
    return { row: rows[rows.length - 1], fraction: 1 };
  }

  function applyReplayState(dt) {
    const rows = state.replayRows || [];
    if (!rows.length) return false;
    if (!state.replayPaused) state.replayClock += dt;
    const sample = replaySampleAt(state.replayClock);
    if (!sample) return false;
    const r = sample.row;
    const total = Math.max(state.totalLaps || 1, rows[rows.length - 1].lap || 1);
    state.currentLap = r.lap;
    state.activeCompound = r.compound;
    state.carProgress = Math.max(0, Math.min(0.999, ((r.lap - 1) + sample.fraction) / total));
    state.speed = Math.round((state.lapDistance / Math.max(1, r.lap_time_s)) * 3.6);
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

    // Physics values are estimates, anchored to measured lap pace, tyre age, and weather.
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
'''
for folder in [DASH, DOCS]:
    app = folder / 'app.js'
    a = app.read_text(encoding='utf-8')
    if 'Phase 1 historical replay' not in a:
        a = a.replace("    telemetryHistory: []\n", "    telemetryHistory: [],\n    replayRows: [],\n    replayClock: 0,\n    replayPaused: false,\n    replayRate: 1,\n    currentLapTime: null,\n    currentTyreLife: 0,\n    wearPct: 0,\n    trackTemp: null,\n    airTemp: null,\n    rainfall: false,\n    isSc: false,\n    isVsc: false,\n    telemetryMode: 'HISTORICAL REPLAY'\n")
        a = a.replace("    tyreCanvasContainer: document.getElementById('tyre-canvas-container')\n", "    tyreCanvasContainer: document.getElementById('tyre-canvas-container'),\n    replayToggle: document.getElementById('replay-toggle'),\n    telemetryMode: document.getElementById('telemetry-mode')\n")
        a = a.replace("    renderAll();\n    });\n\n    el.seasonSelect", "    resetReplay();\n      renderAll();\n    });\n\n    el.seasonSelect", 1)
        a = a.replace("    renderAll();\n    });\n\n    el.driverSelect", "    resetReplay();\n      renderAll();\n    });\n\n    el.driverSelect", 1)
        a = a.replace("    state.currentDriver = e.target.value;\n      renderAll();", "    state.currentDriver = e.target.value;\n      resetReplay();\n      renderAll();")
        a = a.replace("    window.addEventListener('resize', () => {", "    if (el.replayToggle) el.replayToggle.addEventListener('click', () => {\n      state.replayPaused = !state.replayPaused;\n      el.replayToggle.textContent = state.replayPaused ? 'PLAY' : 'PAUSE';\n    });\n\n    window.addEventListener('resize', () => {")
        a = a.replace("    await loadData();\n    init3DTyre();", "    await loadData();\n    resetReplay();\n    init3DTyre();")
        # Replace the synthetic telemetry block with a measured replay anchor.
        start = "      state.currentLap = Math.floor(state.carProgress * state.totalLaps) + 1;"
        end = "      // 3D Wheel Animation"
        i = a.find(start)
        j = a.find(end, i)
        if i == -1 or j == -1:
            raise SystemExit(f'telemetry replacement point not found in {app}')
        replacement = '''      const hasReplay = applyReplayState(dt);\n      if (!hasReplay) {\n        state.currentLap = Math.floor(state.carProgress * state.totalLaps) + 1;\n      }\n\n      // Update measured/replay state and explicitly labelled estimates.\n'''
        a = a[:i] + replacement + a[j:]
        # Remove the old dynamic block between cornering dynamics and 3D animation.
        old_start = "      // Cornering dynamics\n"
        old_end = "      // Save for live graph\n"
        i = a.find(old_start)
        j = a.find(old_end, i)
        if i != -1 and j != -1:
            a = a[:i] + a[j:]
        # Replace HUD update section with replay-aware labels.
        a = a.replace("      el.hudSpeed.textContent = `${state.speed} km/h`;", "      el.hudSpeed.textContent = `${state.speed} km/h`;\n      el.hudWearPct.textContent = `${(state.wearPct || 0).toFixed(1)}% (model)`;")
        a = a.replace("      el.metricArea.textContent = `${(21000 + state.wheelLoad * 1.6).toLocaleString()} mm²`;", "      el.metricArea.textContent = `${(21000 + state.wheelLoad * 1.6).toLocaleString()} mm²`;\n      if (el.telemetryMode) el.telemetryMode.textContent = state.telemetryMode;")
        a = a.replace("      // Thermal zones\n      const tempBase = 96 + state.wheelLoad * 0.045;", "      // Thermal zones are estimated from load and the selected historical state.\n      const tempBase = (state.trackTemp || 28) + 67 + state.wheelLoad * 0.045 + (state.currentTyreLife || 0) * 0.15;")
        a = a.replace("      el.tzIn.textContent = `IN ${tIn}°C`;", "      el.tzIn.textContent = `IN ${tIn}°C`;\n      el.tyreStatusBadge && (el.tyreStatusBadge.textContent = `${state.activeCompound} // LAP ${state.currentLap}`);")
        a = a.replace("    tyreCanvasContainer: document.getElementById('tyre-canvas-container'),", "    tyreCanvasContainer: document.getElementById('tyre-canvas-container'),\n    tyreStatusBadge: document.getElementById('tyre-status-badge'),")
        # Prevent loop's old synthetic progress from being authoritative when replay exists.
        a = a.replace("      state.carProgress = (state.carProgress + (dt * 0.025)) % 1.0;", "      if (!state.replayRows || !state.replayRows.length) state.carProgress = (state.carProgress + (dt * 0.025)) % 1.0;")
        app.write_text(a, encoding='utf-8')

# Regenerate the payload, copy it to the docs deployment folder, and keep both dashboards aligned.
subprocess.run(['py', '-3', 'scripts/build_dashboard_data.py'], cwd=ROOT, check=True)
for name in ['index.html', 'style.css', 'app.js', 'data.json']:
    src = DASH / name
    dst = DOCS / name
    dst.write_bytes(src.read_bytes())
# data.js is the static-file deployment equivalent of data.json.
js = 'window.F1_DASHBOARD_DATA = ' + (DASH / 'data.json').read_text(encoding='utf-8') + ';\n'
(DASH / 'data.js').write_text(js, encoding='utf-8')
(DOCS / 'data.js').write_text(js, encoding='utf-8')
print('Phase 1 dashboard replay upgrade complete')
