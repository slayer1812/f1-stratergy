from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
for rel in ['scripts/build_position_geometry.py', 'scripts/build_phase3_position_trace.py']:
    p = ROOT / rel
    s = p.read_text(encoding='utf-8')
    s = s.replace('ROOT = Path(__file__).resolve().parents[2]', 'ROOT = Path(__file__).resolve().parents[1]')
    p.write_text(s, encoding='utf-8')

p = ROOT / 'scripts/build_position_geometry.py'
s = p.read_text(encoding='utf-8')
old = '''    grouped = (laps[laps["Year"] == 2025]
                .groupby(["Location", "DriverNumber"], dropna=True)
                .size().reset_index(name="n"))
    grouped = grouped.sort_values(["Location", "n"], ascending=[True, False])'''
new = '''    grouped = (laps[laps["Year"] == 2025]
                .groupby(["Location", "DriverNumber"], dropna=True)
                .size().reset_index(name="n"))
    # Prefer drivers exposed by the dashboard so the position trace and tyre
    # state remain aligned; fall back to the most complete driver otherwise.
    dashboard_driver_numbers = {1: 0, 4: 1, 16: 2, 44: 3}
    grouped["dashboard_priority"] = grouped["DriverNumber"].map(dashboard_driver_numbers).fillna(99)
    grouped = grouped.sort_values(["Location", "dashboard_priority", "n"], ascending=[True, True, False])'''
if old not in s:
    raise SystemExit('driver selection block not found')
p.write_text(s.replace(old, new, 1), encoding='utf-8')
print('phase3 scripts fixed')
