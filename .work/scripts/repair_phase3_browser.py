from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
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
        s = s.replace('  function replaySampleAt(clock) {', helper + '\n  function replaySampleAt(clock) {', 1)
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
    s = s.replace('''    state.speed = Math.round((state.lapDistance / Math.max(1, r.lap_time_s)) * 3.6);
    const deg = getActiveDegradation();''', '''    const position = positionSampleAt(state.replayClock);
    state.speed = position && position.speed_kmh != null
      ? Math.round(position.speed_kmh)
      : Math.round((state.lapDistance / Math.max(1, r.lap_time_s)) * 3.6);
    const deg = getActiveDegradation();''', 1)
    marker = '''      const hasReplay = applyReplayState(dt);
      if (!hasReplay) {
        state.currentLap = Math.floor(state.carProgress * state.totalLaps) + 1;
      }

      // Update measured/replay state and explicitly labelled estimates.'''
    replacement = '''      const hasReplay = applyReplayState(dt);
      if (!hasReplay) {
        state.currentLap = Math.floor(state.carProgress * state.totalLaps) + 1;
      }
      const position = positionSampleAt(state.replayClock);
      if (position && pathLength > 0) {
        el.carDot.setAttribute('cx', position.x);
        el.carDot.setAttribute('cy', position.y);
      }

      // Update measured/replay state and explicitly labelled estimates.'''
    if marker in s:
        s = s.replace(marker, replacement, 1)
    old_badge = "    if (el.geometrySourceBadge) el.geometrySourceBadge.textContent = geometry ? `OPENF1 RACING LINE // LAP ${geometry.lap}` : 'FALLBACK DISPLAY PATH';"
    new_badge = "    if (el.geometrySourceBadge) el.geometrySourceBadge.textContent = geometry ? (geometry.position_trace ? `OPENF1 POSITION TRACE // DRIVER #${geometry.trace_driver_number}` : `OPENF1 RACING LINE // LAP ${geometry.lap}`) : 'FALLBACK DISPLAY PATH';"
    if old_badge in s:
        s = s.replace(old_badge, new_badge, 1)
    p.write_text(s, encoding='utf-8')
print('phase3 browser repair complete')
