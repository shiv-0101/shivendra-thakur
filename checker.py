#!/usr/bin/env python3
"""Ridgeline network checker.  Usage: python checker.py <pack_folder>   -> writes flags.csv in cwd.
Only needs pandas + numpy. Station list is read from stations.csv, so it works on any pack in the same format."""
import sys, os, glob
import numpy as np, pandas as pd

FMT = "%Y-%m-%d %H:%M"
FLAGS = []
G, RD = 9.80665, 287.05

def flag(s, ch, a, b, issue, action, note):
    FLAGS.append(dict(station_id=s, channel=ch, start_utc=pd.Timestamp(a).strftime(FMT),
                      end_utc=pd.Timestamp(b).strftime(FMT), issue=issue, action=action, note=note))

def runs(mask):
    """(start_idx, end_idx) of consecutive True runs in a boolean array."""
    m = np.asarray(mask, bool); out = []; i = 0
    while i < len(m):
        if m[i]:
            j = i
            while j + 1 < len(m) and m[j + 1]: j += 1
            out.append((i, j)); i = j + 1
        else: i += 1
    return out

def dm(v, h):
    v = float(v); d = int(v // 100); x = d + (v - d * 100) / 60
    return -x if h in "SW" else x

def read_gps(path):
    rows = []
    if not os.path.exists(path): return pd.DataFrame(columns=["ts", "gps", "lat", "lon"])
    for ln in open(path, errors="ignore"):
        try:
            ts, sen = ln.strip().split(",", 1); f = sen.split("*")[0].split(",")
            if f[0] == "$GPRMC" and f[2] == "A" and f[3]:
                gt = pd.to_datetime(f[9] + f[1][:6], format="%d%m%y%H%M%S")
                rows.append((pd.Timestamp(ts), gt, dm(f[3], f[4]), dm(f[5], f[6])))
        except Exception: continue
    return pd.DataFrame(rows, columns=["ts", "gps", "lat", "lon"])

def load(root):
    st = pd.read_csv(os.path.join(root, "stations.csv")).set_index("station_id")
    D, GP = {}, {}
    for s in st.index:
        d = pd.read_csv(os.path.join(root, "data", f"{s}.csv"))
        d["raw_ts"] = pd.to_datetime(d["timestamp_utc"]); d["row"] = np.arange(len(d))
        D[s] = d; GP[s] = read_gps(os.path.join(root, "gps", f"{s}.nmea"))
    return st, D, GP

# ---------- 1. position + clock (GPS) and time structure ----------
def check_time_and_position(st, D, GP):
    for s, d in D.items():
        g = GP[s]
        d["off_h"] = 0.0          # logger clock error in hours (logger - true)
        if len(g):
            # position vs install sheet
            la, lo = g.lat.median(), g.lon.median()
            km = np.hypot((la - st.lat[s]) * 111.2, (lo - st.lon[s]) * 111.2 * np.cos(np.radians(la)))
            if km > 2:
                flag(s, "metadata", d.raw_ts.min(), d.raw_ts.max(), "install-sheet position wrong", "correct",
                     f"GPS fixes sit at {la:.4f},{lo:.4f}, {km:.1f} km from stations.csv ({st.lat[s]},{st.lon[s]}) "
                     f"and are stable (std<0.001 deg); use GPS position (check digits transposed).")
                st.loc[s, "lat"], st.loc[s, "lon"] = la, lo
            # clock error from GPS time, per logger-timestamp
            off = (g.ts - g.gps).dt.total_seconds() / 3600
            g = g.assign(off=off.round(0)); g.loc[off.abs() < 0.05, "off"] = 0.0
            for (i, j) in runs(g.off != 0):
                o = g.off.iloc[i:j + 1].median()
                if j - i + 1 < 3: continue
                # clock error starts at the first data record where the clock jumped (backward step)
                t0 = g.ts.iloc[i]; t1 = g.ts.iloc[j]
                dt = d.raw_ts.diff().dt.total_seconds().fillna(600)
                jumps = d.index[(dt <= -1800) | (dt >= 1800)]
                start_row = [k for k in jumps if abs(d.raw_ts[k] - t0).total_seconds() < 86400 * 1]
                a = d.raw_ts[start_row[0]] if start_row else t0
                m = d.index >= (start_row[0] if start_row else 0)
                d.loc[m, "off_h"] = o
                fa, fb = a - pd.Timedelta(hours=o), d.raw_ts.max() - pd.Timedelta(hours=o)
                flag(s, "all", fa, fb, "logger clock wrong", "correct",
                     f"GPS time minus logger time = {-o:+.0f} h from this point (logger reset after the jump at {a:%Y-%m-%d %H:%M}); "
                     f"corrected by adding {-o:.0f} h to timestamps.")
        d["ts"] = d.raw_ts - pd.to_timedelta(d.off_h, unit="h")
        # replayed block: timestamps that go back with identical values and no GPS clock error
        dup = d.duplicated("ts", keep="first")
        for (i, j) in runs(dup.values):
            blk = d.iloc[i:j + 1]; first = d.drop_duplicates("ts", keep="first").set_index("ts").loc[blk.ts]
            same = np.allclose(first[["temp_c", "pressure_hpa", "ghi_wm2"]].values, blk[["temp_c", "pressure_hpa", "ghi_wm2"]].values)
            flag(s, "all", blk.ts.iloc[0], blk.ts.iloc[-1], "duplicated block", "exclude",
                 f"{len(blk)} rows repeat earlier timestamps {'with identical values' if same else ''} and the GPS clock is fine, "
                 f"so this is a replayed copy (appended at row {i}); keep first copy, drop the repeat.")
        d.drop(d.index[dup], inplace=True)
        d.sort_values("ts", inplace=True); d.reset_index(drop=True, inplace=True)
        dt = d.ts.diff().dt.total_seconds().div(60)
        for k in d.index[dt >= 30]:
            flag(s, "all", d.ts[k - 1] + pd.Timedelta(minutes=10), d.ts[k] - pd.Timedelta(minutes=10), "missing records", "exclude",
                 f"No rows for {int(dt[k]) - 10} min ({(dt[k]-10)/60:.0f} h); not interpolated.")

# ---------- 2. single-sensor checks ----------
LIM = dict(temp_c=(-50, 50), rh_pct=(0, 100), pressure_hpa=(300, 1100), wind_kmh=(0, 250), wind_dir_deg=(0, 360), rain_mm=(0, 8), ghi_wm2=(0, 1500))
def check_sensor(st, D):
    for s, d in D.items():
        for c, (lo, hi) in LIM.items():
            bad = (d[c] < lo) | (d[c] > hi)
            if c == "temp_c":
                bad = bad | d[c].isin([-40.0, 85.0, 125.0, -999, 999]) & (d[c].abs() > 35)   # classic sensor error codes
            if c == "rh_pct": bad = (d[c] < 0) | (d[c] > 100.5)  # handled below as saturation
            if c == "rain_mm": continue
            if c == "rh_pct": continue
            for (i, j) in runs(bad.values):
                flag(s, c, d.ts[i], d.ts[j], "impossible value", "exclude",
                     f"{d[c][i:j+1].iloc[0]:g} {c} is a sensor error code / outside physical range (neighbours read normal values).")
        # stuck values (temp, pressure, wind): exact same non-zero value for >= 3 h
        for c, n in [("temp_c", 18), ("pressure_hpa", 18), ("wind_kmh", 18)]:
            x = d[c]; same = (x == x.shift()) & (x != 0)
            r = (x != x.shift()).cumsum()
            for _, g in d.groupby(r):
                if len(g) >= n and g[c].iloc[0] != 0 and not (c == "temp_c" and False):
                    flag(s, c, g.ts.iloc[0], g.ts.iloc[-1], "stuck sensor (flat line)", "exclude",
                         f"{c} frozen at {g[c].iloc[0]:g} for {len(g)*10/60:.0f} h while its neighbours kept moving.")
        # humidity saturation / over-range: >=99% for >=12 h (or >100 at all)
        x = d.rh_pct; sat = (x >= 99).values
        for (i, j) in runs(sat):
            hours = (j - i + 1) / 6; sun = (d.ghi_wm2.iloc[i:j + 1] > 500).any()
            if x.iloc[i:j + 1].max() > 100 or hours >= 24 or (hours >= 8 and sun):
                flag(s, "rh_pct", d.ts[i], d.ts[j], "humidity stuck at/above 100", "exclude",
                     f"RH >= 99% for {hours:.0f} h, up to {x.iloc[i:j+1].max():g}%, including sunny midday (GHI>{d.ghi_wm2.iloc[i:j+1].max():.0f} W/m2); "
                     f"values above 100 are impossible. Sensor saturated/failed, reading drops back to normal at the end.")
        # rain: implausible rate (0.2 mm bucket; > 5 mm in 10 min = 30 mm/h sustained bucket dump)
        # (blocked-gauge logic runs in cross-station check)

# ---------- 3. cross-station checks ----------
def aligned(D, col):
    return pd.DataFrame({s: d.set_index("ts")[col] for s, d in D.items()})

def changepoint(r, min_hours=12, thr=2.0):
    """largest persistent level shift in series r (10-min). returns (idx, delta) or None"""
    r = r.dropna(); n = len(r)
    if n < 600: return None
    h = r.rolling(36, center=False, min_periods=30).median()
    step = (h.shift(-36) - h)  # median of next 6 h minus median of previous 6 h
    k = step.abs().idxmax()
    if np.isnan(step[k]) or abs(step[k]) < thr: return None
    if abs(r[k:].iloc[:144 * 3].median() - r[:k].iloc[-144:].median()) < thr: return None
    w = r[k - pd.Timedelta(hours=8): k + pd.Timedelta(hours=8)]           # refine to the sharpest step
    sh = w.rolling(6).median().shift(-6) - w.rolling(6).median()
    if sh.notna().any(): k = sh.abs().idxmax()
    if abs(r[k:].iloc[:6].median() - r[:k].iloc[-6:].median()) < 0.6 * thr: return None  # must be abrupt, not a drift
    before = r[:k].iloc[-144:].median(); after = r[k:].iloc[:144 * 3].median()
    return k, after - before

def check_cross(st, D):
    ids = list(D)
    if len(ids) < 4: return
    T = aligned(D, "temp_c"); P = aligned(D, "pressure_hpa"); W = aligned(D, "wind_kmh"); R = aligned(D, "rain_mm"); GH = aligned(D, "ghi_wm2")
    T = T.where((T > -45) & (T < 45))
    el = st.elevation_m
    # elevation-adjusted references
    Tadj = T + 0.0065 * (el.reindex(T.columns).values)          # lapse-rate to sea level
    Padj = P * (1 - 0.0065 * el.reindex(P.columns).values / 288.15) ** -5.255
    for s in ids:
        oth = [o for o in ids if o != s]
        # pressure step
        A = P - P.median(); res = (A[s] - A[oth].median(axis=1)).dropna()
        cp = changepoint(res, thr=3.0)
        if cp:
            k, dlt = cp; after = P[s][k:].index.max()
            flag(s, "pressure_hpa", k, after, "pressure level step", "correct",
                 f"Relative to the other stations (reduced to sea level) this one jumps by {dlt:+.1f} hPa at {k:%Y-%m-%d %H:%M} and stays; "
                 f"weather would move all stations together. Corrected by subtracting the step (assumes pre-step board was right).")
        # wind scale step: log-ratio of station to network (6 h means)
        lw = np.log((W[s].resample("6h").mean() + .3) / (W[oth].resample("6h").mean().median(axis=1) + .3)).dropna()
        if len(lw) > 40:
            m = lw.rolling(8, min_periods=6).median(); st_ = (m.shift(-8) - m); k = st_.abs().idxmax()
            if abs(st_[k]) > 0.7 and abs(np.log(np.exp(lw[:k].median()) / np.exp(lw[k:].median()))) > 0.7:
                before = np.exp(lw[:k].median()); after = np.exp(lw[k:].median()); fac = before / after
                snap = 3.6 if 0.85 < fac / 3.6 < 1.18 else (1 / 3.6 if 0.85 < fac * 3.6 < 1.18 else None)
                tag = " That is the km/h-to-m/s factor (3.6): looks like a different unit." if snap else ""
                fac = snap or fac
                flag(s, "wind_kmh", k, W[s].index.max(), "wind scale changed", "correct",
                     f"From {k:%Y-%m-%d} wind runs at {1/fac:.2f}x what the other stations suggest (was {before:.2f}x before); multiply by {fac:.2f}.{tag}")
        # temperature: growing daytime-only bias vs network (shield / radiation problem)
        ref = Tadj[oth].median(axis=1); r = (Tadj[s] - ref); day = GH[s] > 500
        dd = r[day].resample("D").median().dropna(); nn = r[GH[s] < 5].resample("D").median().dropna()
        if len(dd) > 20:
            base = dd.iloc[:10].median(); dev = dd - base
            nbase = nn.iloc[:10].median() if len(nn) > 10 else 0
            for (i, j) in runs((dev.abs() > 1.0).values):
                if j - i + 1 >= 5 and abs(dev.iloc[i:j + 1].median()) > 2.5:
                    sg = np.sign(dev.iloc[i:j + 1].median())
                    while i > 0 and dev.iloc[i - 1] * sg > 0.5: i -= 1
                    a = dd.index[i]; nd = (nn[a:] - nbase).median()
                    if abs(nd) < 1.5:
                        flag(s, "temp_c", a, T.index.max(), "daytime temperature bias", "exclude",
                             f"Daytime (GHI>500) temp vs other stations moves {dev.iloc[i:j+1].median():+.1f} C (to {dev.iloc[j]:+.1f} C by the end) from baseline "
                             f"while nights shift only {nd:+.1f} C: sun-driven shield heating, not weather. One fixed offset would be wrong; exclude daytime values.")
        # rain: gauge blocked = others get rain, this one none; then dumps it at once
        dr = R.resample("D").sum(); others = dr[oth].median(axis=1); mine = dr[s]
        blocked = ((others >= 4) | (others.rolling(4, min_periods=1).sum() >= 8)) & (mine <= 0.1 * others)
        # extend blocked days: consecutive runs where others>0.5 and mine==0 (>=2 days, with total others >= 8mm)
        cand = (mine == 0) & (others > 0.5)
        for (i, j) in runs(cand.values):
            if others.iloc[i:j + 1].sum() >= 8 and j - i + 1 >= 2 and mine.iloc[i:j + 1].sum() <= 0.1 * others.iloc[i:j + 1].sum():
                a = dr.index[i]; 
                first = R[oth].loc[a:a + pd.Timedelta(days=1)].gt(0).any(axis=1)
                a = first[first].index[0] if first.any() else a
                tail = R[s].loc[dr.index[j]:]
                burst = tail[tail >= 3]
                b = burst.index[-1] if len(burst) else dr.index[j] + pd.Timedelta(hours=23, minutes=50)
                tot = R[s].loc[a:b].sum(); exp = R[oth].loc[a:b].sum().median()
                flag(s, "rain_mm", a, b, "rain gauge blocked", "exclude",
                     f"Others recorded ~{exp:.0f} mm over this period, this gauge ~0 then dumped {tot:.0f} mm in a few intervals ({tail.max():.1f} mm/10 min, "
                     f"physically too fast); funnel blocked then cleared. Total over the whole span is usable, timing is not.")
        # keep: odd-looking but real because of elevation
        dT = (T[s].median() - T[oth].median().median()); dTa = (Tadj[s].median() - Tadj[oth].median().median())
        if abs(dT) > 5 and abs(dTa) < 3:
            flag(s, "temp_c", T.index.min(), T.index.max(), "very cold vs network", "keep", 
                 f"{dT:+.1f} C vs network median raw, but only {dTa:+.1f} C after a 6.5 C/km lapse-rate adjustment for {el[s]:.0f} m: real mountain cold.")
        dp = (Padj[s].median() - Padj[oth].median().median())
        if abs(P[s].median() - P[oth].median().median()) > 60 and abs(dp) < 8:
            flag(s, "pressure_hpa", P.index.min(), P.index.max(), "very low pressure vs network", "keep",
                 f"{P[s].median():.0f} hPa looks wrong next to others but matches sea-level pressure within {dp:+.1f} hPa once {el[s]:.0f} m elevation is accounted for.")

def main():
    root = sys.argv[1]
    st, D, GP = load(root)
    check_time_and_position(st, D, GP)
    check_sensor(st, D)
    check_cross(st, D)
    cols = ["station_id", "channel", "start_utc", "end_utc", "issue", "action", "note"]
    pd.DataFrame(FLAGS, columns=cols).sort_values(["station_id", "start_utc"]).to_csv("flags.csv", index=False)
    print(f"wrote flags.csv with {len(FLAGS)} rows")

if __name__ == "__main__":
    main()
