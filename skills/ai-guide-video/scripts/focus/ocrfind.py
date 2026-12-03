"""ocrfind.py <part> <t0> <t1> <검색어>... : 구간에서 글자 검색, 같은 자리 연속 등장은 묶어 출력."""
import sys, os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C
part, t0, t1 = sys.argv[1], float(sys.argv[2]), float(sys.argv[3])
for sub in sys.argv[4:]:
    runs = []
    for e, b, t in C.find(part, t0, t1, sub):
        for r in runs:
            if all(abs(p - q) <= 4 for p, q in zip(r[2], b)) and e - r[1] <= 2.1: r[1] = e; break
        else: runs.append([e, e, b, t])
    for a, z, b, t in runs: print(f"{sub} | {a}-{z} {b} {t}")
