"""Print an ffmpeg select expression covering kept intervals (with margin) of a cuts JSON."""
import json, sys
cuts = json.load(open(sys.argv[1])); margin = float(sys.argv[2])
iv = []
for part in cuts.values():
    iv += [[max(0, a - margin), b + margin] for a, b in part["kept"]]
iv.sort(); m = []
for a, b in iv:
    if m and a <= m[-1][1]: m[-1][1] = max(m[-1][1], b)
    else: m.append([a, b])
terms = [f"between(t,{a:.3f},{b:.3f})" for a, b in m]

def tree(ts):
    """Balanced sum keeps ffmpeg's expression parser depth small."""
    if len(ts) == 1:
        return ts[0]
    mid = len(ts) // 2
    return f"({tree(ts[:mid])}+{tree(ts[mid:])})"

print(tree(terms))
