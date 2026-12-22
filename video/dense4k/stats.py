#!/usr/bin/env python3
# per-frame numbers for the dense v3 overlay, from the saved farm records of the chip each frame shows -> stats.json
import csv, json, os, re
from concurrent.futures import ProcessPoolExecutor
R = "../../farm/res/"; rows = list(csv.DictReader(open("../chips_final.csv")))
def rd(p):
    try: return open(p).read()
    except OSError: return ""
def one(key):
    d = R + key + "/"; j = json.loads(rd(d + "row.json")); m = dict(l.split(",", 1) for l in rd(d + "logs/so_metrics.csv").splitlines() if "," in l)
    traj = [int(x) for x in re.findall(r"\d+", rd(d + "logs/trajectory.txt").split("STOPPED")[0])]
    pos = {p[0]: (int(p[2]) / 2000, int(p[3]) / 2000) for p in (l.split() for l in rd(d + "placement.pos").splitlines()) if len(p) >= 4}   # um (2000 units per um)
    g = lambda k: float(m.get("design__instance__count" + k, 0) or 0)
    return key, dict(j=j, traj=traj, cells=g("__stdcell") - g("__class:endcap_cell") - g("__class:tap_cell"), fill=g("__class:fill_cell"), ff=g("__class:sequential_cell"), comb=g("__class:multi_input_combinational_cell"),
        util=float(m.get("design__instance__utilization", 0) or 0), power=float(m.get("power__total", 0) or 0)), pos
if __name__ == "__main__":
    keys = [r["archive"] + "/" + r["fdir"] for r in rows]; S, P = {}, {}
    with ProcessPoolExecutor(12) as ex:
        for k, s, p in ex.map(one, sorted(set(keys)), chunksize=40): S[k] = s; P[k] = p
    out = []; prev = None; seen = set(); tot = dict(chips=0, nets=0, minutes=0.0, viol=0)
    for r, k in zip(rows, keys):
        s = dict(S[k]); p = P[k]; mv = 0; dist = 0.0
        if prev and prev != k:
            q = P[prev]
            for n, a in p.items():
                b = q.get(n)
                if b and a != b: mv += 1; dist += abs(a[0] - b[0]) + abs(a[1] - b[1])
        s["moved"] = mv; s["move_sum"] = dist
        if k not in seen:
            seen.add(k); tot["chips"] += 1; tot["nets"] += int(s["j"].get("rerouted") or 0); tot["viol"] += (s["traj"] or [0])[0]
            tot["minutes"] += (float(s["j"].get("t_route_all_tries") or 0) + sum(float(s["j"].get(x) or 0) for x in ("t_finish", "t_picture", "t_signoff_renders"))) / 60
        s["tot"] = dict(tot); s["key"] = k; s["own"] = int(r["shown"]) == int(r["frame"]); s["shown"] = int(r["shown"]); prev = k; out.append(s)
    json.dump(out, open("stats.json", "w")); t = out[-1]["tot"]; print("frames", len(out), "totals", t, "= %.0f h" % (t["minutes"] / 60))
    print("no trajectory", sum(not s["traj"] for s in out), "traj not ending 0", sum(bool(s["traj"]) and s["traj"][-1] != 0 for s in out), "max len", max(len(s["traj"]) for s in out), "peak", max(max(s["traj"] or [0]) for s in out))
    print({k: v for k, v in out[1687].items() if k not in ("j", "tot")})
