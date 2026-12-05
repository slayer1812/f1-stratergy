from pathlib import Path

helpers = r'''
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
    if (!state.replayPaused) state.replayClock += dt * state.replayRate;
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
'''

for rel in ['dashboard/app.js', 'docs/app.js']:
    p = Path(rel)
    s = p.read_text(encoding='utf-8')
    if 'function applyReplayState' not in s:
        marker = '  // Circuit GPS Map Rendering (Clean thin line with speed styling)\n'
        if marker not in s:
            raise SystemExit(f'insertion marker not found in {rel}')
        s = s.replace(marker, helpers + '\n' + marker, 1)
        p.write_text(s, encoding='utf-8')
print('helpers inserted')
