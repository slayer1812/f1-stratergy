from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

p = ROOT / 'scripts' / 'build_dashboard_data.py'
s = p.read_text(encoding='utf-8')
s = s.replace('''            replay[circ] = {"year": int(preferred_year), "drivers": {}}
            for driver in replay_drivers:
                ddf = ydf[ydf["Driver"] == driver].sort_values(["LapNumber", "LapStart"])
                if ddf.empty:
                    continue
                rows = []
                for _, row in ddf.iterrows():''', '''            replay[circ] = {"year": int(preferred_year), "drivers": {}}
            for driver in replay_drivers:
                ddf = ydf[ydf["Driver"] == driver].sort_values(["LapNumber", "LapStart"])
                if ddf.empty:
                    continue
                valid_starts = ddf["LapStart"].dropna()
                replay_base = valid_starts.iloc[0] if len(valid_starts) else None
                rows = []
                for _, row in ddf.iterrows():''')
s = s.replace('''                        "lap": int(row["LapNumber"]),
                        "lap_time_s": round(float(row["LapTimeS"]), 3),''', '''                        "lap": int(row["LapNumber"]),
                        "elapsed_s": round(float((row["LapStart"] - replay_base).total_seconds()), 3) if replay_base is not None and pd.notna(row["LapStart"]) else None,
                        "lap_time_s": round(float(row["LapTimeS"]), 3),''')
s = s.replace('''                if rows:
                    replay[circ]["drivers"][driver] = rows''', '''                if rows:
                    replay[circ]["drivers"][driver] = rows
                    replay[circ].setdefault("base_utc", replay_base.isoformat() if replay_base is not None else None)''')
s = s.replace('''    # no per-frame GPS is claimed here. The browser interpolates a car marker
    # along the current circuit path until Phase 2 adds position telemetry.''', '''    # Lap rows carry measured elapsed session offsets. Position traces are added
    # by Phase 3 for the supported dashboard circuits.''')
p.write_text(s, encoding='utf-8')

helper = r'''
  function getPositionTrace() {
    const geometry = state.data && state.data.track_geometry && state.data.track_geometry[state.currentCircuit];
    return geometry && Array.isArray(geometry.position_trace) ? geometry.position_trace : [];
  }

  function positionSampleAt(clock) {
    const trace = getPositionTrace();
    if (!trace.length) return null;
    if (clock <= trace[0].t_s) return trace[0];
    for (let i = 1; i < trace.length; i++) {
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
'''

for rel in ['dashboard/app.js', 'docs/app.js']:
    p = ROOT / rel
    s = p.read_text(encoding='utf-8')
    if 'function getPositionTrace' not in s:
        marker = '  function replaySampleAt(clock) {'
        if marker not in s:
            raise SystemExit(f'position helper marker missing in {rel}')
        s = s.replace(marker, helper + '\n' + marker, 1)
    old = '''    let elapsed = 0;
    for (const row of rows) {
      const duration = Math.max(1, Number(row.lap_time_s) || 1);
      if (clock <= elapsed + duration) {
        return { row, fraction: Math.max(0, Math.min(1, (clock - elapsed) / duration)) };
      }
      elapsed += duration;
    }'''
    new = '''    let elapsed = 0;
    for (const row of rows) {
      const start = row.elapsed_s == null ? elapsed : Number(row.elapsed_s);
      const duration = Math.max(1, Number(row.lap_time_s) || 1);
      if (clock <= start + duration) {
        return { row, fraction: Math.max(0, Math.min(1, (clock - start) / duration)) };
      }
      elapsed = start + duration;
    }'''
    if old in s:
        s = s.replace(old, new, 1)
    old2 = '''    state.speed = Math.round((state.lapDistance / Math.max(1, r.lap_time_s)) * 3.6);
    const deg = getActiveDegradation();'''
    new2 = '''    const position = positionSampleAt(state.replayClock);
    state.speed = position && position.speed_kmh != null
      ? Math.round(position.speed_kmh)
      : Math.round((state.lapDistance / Math.max(1, r.lap_time_s)) * 3.6);
    const deg = getActiveDegradation();'''
    if old2 not in s:
        raise SystemExit(f'speed marker missing in {rel}')
    s = s.replace(old2, new2, 1)
    old3 = '''      const hasReplay = applyReplayState(dt);
      if (!hasReplay) {
        state.currentLap = Math.floor(state.carProgress * state.totalLaps) + 1;
      }
      // Update measured/replay state and explicitly labelled estimates.'''
    new3 = '''      const hasReplay = applyReplayState(dt);
      if (!hasReplay) {
        state.currentLap = Math.floor(state.carProgress * state.totalLaps) + 1;
      }
      const position = positionSampleAt(state.replayClock);
      if (position && pathLength > 0) {
        el.carDot.setAttribute('cx', position.x);
        el.carDot.setAttribute('cy', position.y);
      }
      // Update measured/replay state and explicitly labelled estimates.'''
    if old3 not in s:
        raise SystemExit(f'marker update point missing in {rel}')
    s = s.replace(old3, new3, 1)
    old4 = "    const geometry = state.data && state.data.track_geometry && state.data.track_geometry[state.currentCircuit];\n    if (el.geometrySourceBadge) el.geometrySourceBadge.textContent = geometry ? `OPENF1 RACING LINE // LAP ${geometry.lap}` : 'FALLBACK DISPLAY PATH';"
    new4 = "    const geometry = state.data && state.data.track_geometry && state.data.track_geometry[state.currentCircuit];\n    if (el.geometrySourceBadge) el.geometrySourceBadge.textContent = geometry ? (geometry.position_trace ? `OPENF1 POSITION TRACE // DRIVER #${geometry.trace_driver_number}` : `OPENF1 RACING LINE // LAP ${geometry.lap}`) : 'FALLBACK DISPLAY PATH';"
    if old4 not in s:
        raise SystemExit(f'geometry badge marker missing in {rel}')
    s = s.replace(old4, new4, 1)
    p.write_text(s, encoding='utf-8')

print('phase3 replay patch applied')
