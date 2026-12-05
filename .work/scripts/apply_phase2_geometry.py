from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BUILDER = ROOT / 'scripts' / 'build_dashboard_data.py'
text = BUILDER.read_text(encoding='utf-8')
marker = '''    full_payload = {
        "circuits": sorted(list(pit_dict.keys())),'''
insert = '''    # 6b. Replace the former hand-authored circuit paths when the Phase 2
    # position-derived geometry artifact is available. Keep the old paths as
    # a fallback so the builder remains usable before geometry is downloaded.
    geometry_file = data_dir / "track_geometry.json"
    track_geometry = {}
    if geometry_file.exists():
        track_geometry = json.loads(geometry_file.read_text(encoding="utf-8"))
        for circuit, item in track_geometry.items():
            if item.get("points"):
                track_coords[circuit] = item["points"]

    full_payload = {
        "circuits": sorted(list(pit_dict.keys())),'''
if marker not in text:
    raise SystemExit('payload marker not found')
text = text.replace(marker, insert, 1)
text = text.replace('        "track_coords": track_coords,\n', '        "track_coords": track_coords,\n        "track_geometry": track_geometry,\n', 1)
BUILDER.write_text(text, encoding='utf-8')

for rel in ['dashboard/index.html', 'docs/index.html']:
    p = ROOT / rel
    s = p.read_text(encoding='utf-8')
    s = s.replace('<span class="tag" id="circuit-laps-badge">50 LAPS TOTAL</span>', '<span class="tag" id="geometry-source-badge">POSITION-DERIVED RACING LINE</span><span class="tag" id="circuit-laps-badge">50 LAPS TOTAL</span>')
    p.write_text(s, encoding='utf-8')

for rel in ['dashboard/app.js', 'docs/app.js']:
    p = ROOT / rel
    s = p.read_text(encoding='utf-8')
    s = s.replace("    circuitLapsBadge: document.getElementById('circuit-laps-badge'),", "    circuitLapsBadge: document.getElementById('circuit-laps-badge'),\n    geometrySourceBadge: document.getElementById('geometry-source-badge'),")
    old = "    el.circuitHeaderTitle.textContent = `${state.currentCircuit.toUpperCase()} GP // GPS TRACK & UNDERCUT RADAR`;\n    el.circuitLapsBadge.textContent = `${state.totalLaps} LAPS TOTAL`;"
    new = "    el.circuitHeaderTitle.textContent = `${state.currentCircuit.toUpperCase()} GP // POSITION-DERIVED TRACK & UNDERCUT RADAR`;\n    el.circuitLapsBadge.textContent = `${state.totalLaps} LAPS TOTAL`;\n    const geometry = state.data && state.data.track_geometry && state.data.track_geometry[state.currentCircuit];\n    if (el.geometrySourceBadge) el.geometrySourceBadge.textContent = geometry ? `OPENF1 RACING LINE // LAP ${geometry.lap}` : 'FALLBACK DISPLAY PATH';"
    if old not in s:
        raise SystemExit(f'header update marker not found in {rel}')
    s = s.replace(old, new, 1)
    p.write_text(s, encoding='utf-8')

print('phase2 source patch applied')
