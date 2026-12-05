from pathlib import Path
import re

block = r'''      // Update measured/replay state and explicitly labelled estimates.
      el.lblCurrentLap.textContent = `Lap ${state.currentLap} / ${state.totalLaps}`;
      const pitWinStart = Math.floor(state.totalLaps * 0.32);
      const pitWinEnd = Math.floor(state.totalLaps * 0.48);
      const pitOpen = state.currentLap >= pitWinStart && state.currentLap <= pitWinEnd;
      el.pitWindowBanner.className = pitOpen ? 'window-banner open' : 'window-banner closed';
      el.pitWindowBanner.textContent = pitOpen ? `PIT WINDOW: OPEN (LAPS ${pitWinStart}-${pitWinEnd})` : `PIT WINDOW: CLOSED (TARGET LAP ${pitWinStart + 3})`;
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
      const cornerPhase = Math.sin((state.currentLap * 0.31) + (state.carProgress * Math.PI * 2));
      const tempBase = (state.trackTemp || 28) + 67 + state.wheelLoad * 0.045 + (state.currentTyreLife || 0) * 0.15;
      el.tzIn.textContent = `IN ${Math.floor(tempBase + 7 * Math.abs(cornerPhase))}°C`;
      el.tzMid.textContent = `MID ${Math.floor(tempBase)}°C`;
      el.tzOut.textContent = `OUT ${Math.floor(tempBase - 5 * Math.abs(cornerPhase))}°C`;
      if (el.telemetryMode) el.telemetryMode.textContent = state.telemetryMode;
      if (el.tyreStatusBadge) el.tyreStatusBadge.textContent = `${state.activeCompound} // LAP ${state.currentLap} // AGE ${state.currentTyreLife}`;
      // 3D Wheel Animation
'''

for rel in ['dashboard/app.js', 'docs/app.js']:
    p = Path(rel)
    s = p.read_text(encoding='utf-8')
    pattern = r'      // Update measured/replay state and explicitly labelled estimates\..*?      // 3D Wheel Animation\n'
    s2, n = re.subn(pattern, block, s, count=1, flags=re.S)
    if n != 1:
        raise SystemExit(f'replay block boundary not found in {rel}')
    p.write_text(s2, encoding='utf-8')
print('repaired')
