from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
for rel in ['scripts/build_phase3_position_trace.py', '.work/scripts/build_phase3_position_trace.py']:
    p = ROOT / rel
    s = p.read_text(encoding='utf-8')
    s = s.replace('SUPPORTED = ["Las Vegas", "Catalunya", "Austin", "Baku", "Jeddah", "Hungaroring"]', 'SUPPORTED = None')
    s = s.replace('    for circuit in SUPPORTED:\n        g = geometry.get(circuit)', '    for circuit in sorted(geometry):\n        g = geometry.get(circuit)')
    p.write_text(s, encoding='utf-8')
print('expanded to all geometry circuits')
