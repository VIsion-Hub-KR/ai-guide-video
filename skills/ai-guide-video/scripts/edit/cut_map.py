"""Source↔edit timecode map per part (30 fps CFR frames with source t in [in, out])."""
import csv, json, math, sys

FPS = 30

def tc(s):
    ms = round(s * 1000); h, r = divmod(ms, 3600000); m, r = divmod(r, 60000); sec, ms = divmod(r, 1000)
    return f"{h:02}:{m:02}:{sec:02}.{ms:03}"

def frames(a, b):
    return math.floor(b * FPS + 1e-9) - math.ceil(a * FPS - 1e-9) + 1

def main(cuts_json, out_csv):
    cuts = json.load(open(cuts_json))
    with open(out_csv, "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["part", "clip", "source_in", "source_out", "edit_in", "edit_out", "removed_before_seconds"])
        for part, d in cuts.items():
            edit = 0; prev_end = d["source_start"]
            for i, (a, b) in enumerate(d["kept"], 1):
                n = frames(a, b)
                w.writerow([part, i, tc(a), tc(b), tc(edit / FPS), tc((edit + n) / FPS), round(a - prev_end, 3)])
                edit += n; prev_end = b
            print(part, "edit_frames", edit, "edit_seconds", round(edit / FPS, 3))

if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
