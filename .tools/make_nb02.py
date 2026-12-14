import json
from pathlib import Path

cells = []
def md(s): cells.append({"cell_type": "markdown", "id": f"c{len(cells):02d}", "metadata": {}, "source": s.strip("\n")})
def code(s): cells.append({"cell_type": "code", "id": f"c{len(cells):02d}", "metadata": {}, "execution_count": None, "outputs": [], "source": s.strip("\n")})

md(r"""
# 02 · Childcare deserts by real travel time

Notebook 01 counted providers within about 2 miles in a straight line. That's unfair in two directions: in the outer suburbs, families drive farther than 2 miles without thinking about it, and for a parent without a car, 2 miles can be an hour's trip.

This notebook does the same count with **real travel times**:
- **Driving:** how many licensed slots are within a **10-minute drive** of home, shared among all the children within a 10-minute drive of each provider. This is the main measure for the suburbs.
- **Transit:** the same within **30 minutes door to door by walking, bus and train** (CTA, Pace and Metra). This is the measure for families without a car, who mostly live in Chicago and the inner suburbs.

Both use the same yardstick as notebook 01: a tract is a **desert** if it has more than 50 children under 5 and more than 3 children for every slot within reach.

**Choices up front (all in the settings cell):**
- **Trips start where people live:** in each of the ~6,000 block groups, the populated 2020 block nearest the block group's population-weighted center (the same method as the warming-centers project).
- **Morning drop-off:** trips leave on a weekday between 7:00 and 8:00am. Transit times are the median over departures in that hour.
- **Driving times are free-flow.** The routing engine uses speed limits, not rush-hour traffic, so real morning drives are slower and these results are on the generous side.
- **Walking with a stroller:** at most 15 minutes per walking stretch on a transit trip.
- **Date: Tuesday, December 15, 2026.** Childcare doesn't change with the season; the transit schedules downloaded for the warming-centers project cover that date. Reusing those exact files also means the routing engine can reuse its saved network instead of building a new one.

**Needs:** notebook 01 run first (it saves `data/tracts.gpkg`, `data/providers.gpkg` and the block populations). The street network comes from `~/transit-access` and the schedules from `~/warming-centers`.

**To run:** Run All with the `geo` kernel. The first run takes about an hour: roughly 35 minutes for driving and 25 for transit (the network itself loads in seconds if the warming-centers project already built it, about 6 minutes if not). Each mode is saved to `results/` as it finishes and skipped on a rerun, so you can stop between them and come back. To check that everything works first, set `TEST_ORIGINS = 200` (about 2 minutes). **Test-run numbers are meaningless:** only the sampled block groups' children count as demand, so slots look far more plentiful than they are.
""")

code(r"""
import json, os, sys, time, urllib.request, warnings
from datetime import date, datetime, timedelta
from pathlib import Path

# The routing engine runs in Java. If this kernel wasn't started from an activated `geo` env,
# point it at the copy conda installed into the env.
if "JAVA_HOME" not in os.environ:
    os.environ["JAVA_HOME"] = str(Path(sys.prefix) / "lib" / "jvm")
sys.argv += ["--max-memory", "5G"]   # 5 GB of the iMac's 8 GB, as in transit-access

import pyproj
os.environ.setdefault("PROJ_DATA", pyproj.datadir.get_data_dir())   # quiets a "Cannot find proj.db" warning

import geopandas as gpd
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import r5py

warnings.filterwarnings("ignore", category=DeprecationWarning)
pd.set_option("display.width", 160)

ROOT = Path(os.environ.get("CC_ROOT", Path.home() / "childcare-deserts"))
RAW, OUT, FIG, RES = ROOT / "data" / "raw", ROOT / "data", ROOT / "figures", ROOT / "results"
for p in (FIG, RES):
    p.mkdir(parents=True, exist_ok=True)

# ---- settings ----
DATE = date(2026, 12, 15)          # a Tuesday
DEPART = 7 * 60                    # minutes after midnight: 7:00am
WINDOW = 60                        # minutes of departures to take the median over (transit)
DRIVE_MIN = [10, 15]               # drive-time catchments; the first is the main one
TRANSIT_MIN = [30, 45]             # transit catchments (door to door); the first is the main one
WALK_MAX = 15                      # minutes per walking stretch on transit trips (stroller)
DESERT, MIN_KIDS = 3, 50           # same yardstick as notebook 01
CHUNK = 500                        # origins per routing call, to keep memory down
TEST_ORIGINS = None                # e.g. 200 for a quick trial; None for the full run
UTM = 26916
# ------------------
OSM = Path.home() / "transit-access" / "data" / "chicagoland.osm.pbf"
GTFS = sorted((Path.home() / "warming-centers" / "data" / "gtfs").glob("*.zip"))
print("r5py", r5py.__version__, "| streets:", OSM.exists(), "| schedules:", [g.name for g in GTFS],
      "|", DATE, DATE.strftime("%A"))
""")

md(r"""
## 1 · Where trips start, and how many children live there

Children under 5 are only published by tract, so each tract's children are split among its blocks by population (the same as notebook 01), then added up by block group.

We also pull **households with no vehicle** by block group (ACS 2024 5-year, `B25044`), for the transit results.
""")

code(r"""
tracts = gpd.read_file(OUT / "tracts.gpkg")
for c in ["judged", "in_chicago", "desert_cap", "desert_near"]:
    tracts[c] = tracts[c].astype(bool)
prov = gpd.read_file(OUT / "providers.gpkg").reset_index(drop=True)
prov["id"] = prov.index.astype(str)

blk = pd.read_csv(RAW / "blocks2020_chicagoland.csv", dtype={"GEOID": str})
blk = blk[blk.POP100 > 0].copy()
blk["tract"], blk["bg"] = blk.GEOID.str[:11], blk.GEOID.str[:12]
blk = blk[blk.tract.isin(tracts.GEOID)]
blk["kids"] = blk.tract.map(tracts.set_index("GEOID").kids5.fillna(0)) * blk.POP100 / blk.groupby("tract").POP100.transform("sum")

def start_point(g):
    lat = np.average(g.INTPTLAT, weights=g.POP100); lon = np.average(g.INTPTLON, weights=g.POP100)
    i = ((g.INTPTLAT - lat) ** 2 + ((g.INTPTLON - lon) * np.cos(np.radians(lat))) ** 2).idxmin()
    return pd.Series({"lat": g.INTPTLAT[i], "lon": g.INTPTLON[i]})

bg = blk.groupby("bg").apply(start_point, include_groups=False)
bg["kids"] = blk.groupby("bg").kids.sum()
bg["pop"] = blk.groupby("bg").POP100.sum()
bg["tract"] = bg.index.str[:11]

KEY = (Path.home() / ".census_api_key").read_text().strip()
car_file = RAW / "acs2024_bg_vehicles.csv"
if not car_file.exists():
    parts = []
    for c in ["031", "043", "089", "097", "111", "197"]:
        url = ("https://api.census.gov/data/2024/acs/acs5?get=B25044_001E,B25044_003E,B25044_010E"
               f"&for=block%20group:*&in=state:17%20county:{c}&key={KEY}")
        d = json.loads(urllib.request.urlopen(url, timeout=300).read())
        parts.append(pd.DataFrame(d[1:], columns=d[0]))
    pd.concat(parts).to_csv(car_file, index=False)
    print("downloaded", car_file.name)
veh = pd.read_csv(car_file, dtype=str)
veh.index = veh.state + veh.county + veh.tract + veh["block group"]
veh = veh[["B25044_001E", "B25044_003E", "B25044_010E"]].apply(pd.to_numeric, errors="coerce")
bg["households"] = veh.B25044_001E.reindex(bg.index).fillna(0)
bg["no_car"] = (veh.B25044_003E + veh.B25044_010E).reindex(bg.index).fillna(0)

origins = gpd.GeoDataFrame({"id": bg.index}, geometry=gpd.points_from_xy(bg.lon, bg.lat), crs=4326)
if TEST_ORIGINS:
    origins = origins.sample(TEST_ORIGINS, random_state=1)
dest = prov.to_crs(4326)[["id", "geometry"]]
print(f"{len(bg):,} block groups ({len(origins):,} routed), {bg.kids.sum():,.0f} children under 5, "
      f"{bg.no_car.sum():,.0f} households with no car; {len(dest):,} providers")
""")

md(r"""
## 2 · Route

One travel-time table per mode: every block group to every provider it can reach within the longest catchment (15 minutes driving, 45 by transit). Only pairs within reach are kept.
""")

code(r"""
tag = "test" if TEST_ORIGINS else "full"
departure = datetime.combine(DATE, datetime.min.time()) + timedelta(minutes=DEPART)
MODES = {
    "drive":   dict(transport_modes=[r5py.TransportMode.CAR], max_time=timedelta(minutes=max(DRIVE_MIN))),
    "transit": dict(transport_modes=[r5py.TransportMode.TRANSIT, r5py.TransportMode.WALK],
                    max_time=timedelta(minutes=max(TRANSIT_MIN)), max_time_walking=timedelta(minutes=WALK_MAX),
                    departure_time_window=timedelta(minutes=WINDOW)),
}
todo = [m for m in MODES if not (RES / f"ttm_{tag}_{m}.parquet").exists()]
if todo and "network" not in globals():   # load once per kernel; a second load runs Java out of memory
    t0 = time.time()
    network = r5py.TransportNetwork(OSM, GTFS)
    print(f"network ready in {time.time() - t0:.0f} s")

for mode, kw in MODES.items():
    out = RES / f"ttm_{tag}_{mode}.parquet"
    if out.exists():
        print(f"{mode}: already done"); continue
    t1, parts = time.time(), []
    for i in range(0, len(origins), CHUNK):
        ttm = r5py.TravelTimeMatrix(network, origins=origins.iloc[i:i + CHUNK], destinations=dest,
                                    departure=departure, **kw)
        parts.append(pd.DataFrame(ttm).dropna(subset=["travel_time"]))
        print(f"  {mode}: {min(i + CHUNK, len(origins)):,} of {len(origins):,} origins, {time.time() - t1:.0f} s")
    pd.concat(parts).to_parquet(out)
    print(f"{mode}: done in {time.time() - t1:.0f} s")

ttm = {m: pd.read_parquet(RES / f"ttm_{tag}_{m}.parquet") for m in MODES}
for m, t in ttm.items():
    reached = t.from_id.nunique() / len(origins)
    print(f"{m:8s} {len(t):>10,} pairs within reach; {reached:.1%} of block groups reach at least one provider")
""")

md(r"""
## 3 · Slots within reach

The same two-step floating catchment as notebook 01, with travel time instead of distance:
1. For each provider, add up the children in every block group that can reach it within the catchment. Its slots are shared among them.
2. For each block group, add up those shares for every provider it can reach.

Then each tract gets the children-weighted average of its block groups, so the results line up with notebook 01's tracts.
""")

code(r"""
cap = prov.set_index("id").capacity
kids = bg.kids

def catchment(t, minutes):
    t = t[t.travel_time <= minutes]
    demand = t.assign(k=t.from_id.map(kids)).groupby("to_id").k.sum()          # step 1
    share = (cap.reindex(demand.index) / demand.replace(0, np.nan)).fillna(0)
    access = t.assign(s=t.to_id.map(share)).groupby("from_id").s.sum()          # step 2
    return access.reindex(origins.id).fillna(0)

SCEN = {f"drive {m} min": ("drive", m) for m in DRIVE_MIN} | {f"transit {m} min": ("transit", m) for m in TRANSIT_MIN}
acc = pd.DataFrame({name: catchment(ttm[mode], m) for name, (mode, m) in SCEN.items()})

def to_tracts(col):
    a = acc[col].to_frame("a").join(bg[["tract", "kids"]])
    w = a.assign(wa=a.a * a.kids).groupby("tract")[["wa", "kids"]].sum()
    return (w.wa / w.kids.replace(0, np.nan)).reindex(tracts.GEOID).to_numpy()

for name in SCEN:
    a = to_tracts(name)
    tracts[f"kps {name}"] = np.where(a > 0, 1 / np.where(a > 0, a, 1), np.where(np.isnan(a), np.nan, np.inf))
    tracts[f"desert {name}"] = tracts.judged & (tracts[f"kps {name}"] > DESERT)
print("tracts with no routed block group (TEST_ORIGINS, or nowhere to start):", tracts[f"kps {list(SCEN)[0]}"].isna().sum())
""")

md(r"""
## 4 · How many children live in a childcare desert?

Share of children under 5 living in a desert tract, under each measure, next to notebook 01's 2-mile straight line. The **drive** columns are the fair test for the suburbs; the **transit** columns answer "what if you don't have a car?".
""")

code(r"""
J = tracts[tracts.judged & tracts[f"kps {list(SCEN)[0]}"].notna()].copy()
J["area"] = np.where(J.in_chicago, "Chicago", "Suburbs")
flags = {"2 miles, straight line (nb01)": "desert_near"} | {name: f"desert {name}" for name in SCEN}

def pct(df):
    return pd.Series({lab: 100 * df.loc[df[f], "kids5"].sum() / df.kids5.sum() for lab, f in flags.items()})

tab = pd.concat({"All six counties": pct(J), **{c: pct(g) for c, g in J.groupby("county_name")},
                 **{a: pct(g) for a, g in J.groupby("area")}}, axis=1).T
print("% of children under 5 living in a childcare desert")
display(tab.round(1))
kids_tab = pd.Series({lab: J.loc[J[f], "kids5"].sum() for lab, f in flags.items()}, name="children in deserts")
display(kids_tab.astype(int).to_frame())
""")

md(r"""
## 5 · Income, by driving

Notebook 01 found the suburbs' middle-income tracts worst off. Does that hold with real drive times? Same five income groups as notebook 01, Chicago and suburbs separately.
""")

code(r"""
MAIN_DRIVE, MAIN_TRANSIT = f"drive {DRIVE_MIN[0]} min", f"transit {TRANSIT_MIN[0]} min"
J["income group"] = pd.qcut(J.income, 5, labels=["lowest fifth", "2nd", "middle", "4th", "highest fifth"])
inc = (J.groupby(["income group", "area"], observed=True)
         .apply(lambda g: 100 * g.loc[g[f"desert {MAIN_DRIVE}"], "kids5"].sum() / g.kids5.sum(), include_groups=False)
         .unstack("area").round(1))
inc.insert(0, "median household income", J.groupby("income group", observed=True).income.median().round(-2))
print(f"% of children under 5 in a desert ({MAIN_DRIVE})")
display(inc)
""")

md(r"""
## 6 · Without a car

Households with no vehicle, and how many of them live in a tract that's a desert by transit. Most are in Chicago, where transit is best, so this is the real test of whether the city's apparent advantage holds for families who can't drive.
""")

code(r"""
bgt = bg.join(tracts.set_index("GEOID")[["in_chicago", "county_name", "judged", f"desert {MAIN_TRANSIT}", f"desert {MAIN_DRIVE}"]], on="tract")
bgt = bgt[bgt.index.isin(origins.id) & bgt.judged.fillna(False)]
bgt["area"] = np.where(bgt.in_chicago, "Chicago", "Suburbs")
nc = bgt.groupby("area").apply(lambda g: pd.Series({
        "households with no car": g.no_car.sum(),
        "% of households": 100 * g.no_car.sum() / g.households.sum(),
        "no-car households in a transit desert": g.loc[g[f"desert {MAIN_TRANSIT}"].astype(bool), "no_car"].sum(),
        "% of no-car households in a transit desert":
            100 * g.loc[g[f"desert {MAIN_TRANSIT}"].astype(bool), "no_car"].sum() / g.no_car.sum()}), include_groups=False)
display(nc.round(1))
""")

md(r"""
## 7 · Maps

Left: children under 5 per slot within a 10-minute drive, all six counties. Right: per slot within 30 minutes by transit, Chicago and the inner suburbs, where most households without a car live. **Darker is worse**; the two darkest steps are deserts; grey tracts have 50 or fewer children under 5.
""")

code(r"""
BINS = [0, 1, 2, 3, 5, np.inf]
LABELS = ["under 1 child per slot", "1-2", "2-3", "3-5 (desert)", "more than 5 (desert)"]
STEPS = ["#cce3fd", "#84b9f3", "#338ced", "#1b64be", "#0e3d7e"]
GREY = "#e6e6e6"
counties = tracts.dissolve("county_name")
inner = tracts[tracts.county_name.eq("Cook")]

fig, axes = plt.subplots(1, 2, figsize=(15, 10), gridspec_kw={"width_ratios": [1.15, 1]})
for ax, (col, title, area) in zip(axes, [(f"kps {MAIN_DRIVE}", f"Within a {DRIVE_MIN[0]}-minute drive", tracts),
                                         (f"kps {MAIN_TRANSIT}", f"Within {TRANSIT_MIN[0]} minutes by transit (Cook County)", inner)]):
    d = area.assign(bin=pd.cut(area[col], BINS, labels=False))
    d[~d.judged | d[col].isna()].plot(ax=ax, color=GREY, linewidth=0)
    for k, c in enumerate(STEPS):
        sel = d[d.judged & d.bin.eq(k)]
        if len(sel):
            sel.plot(ax=ax, color=c, linewidth=0)
    if area is tracts:
        counties.boundary.plot(ax=ax, color="white", linewidth=1.2)
        for name, pt in counties.representative_point().items():
            ax.annotate(name, (pt.x, pt.y), fontsize=10, ha="center", color="#191919",
                        bbox=dict(boxstyle="round,pad=0.2", fc="white", ec="none", alpha=0.7))
    ax.set_title(title, loc="left", fontsize=13); ax.set_axis_off()

handles = [plt.Rectangle((0, 0), 1, 1, color=c) for c in STEPS + [GREY]]
fig.legend(handles, LABELS + ["50 or fewer kids under 5"], loc="lower center", bbox_to_anchor=(0.5, 0.035),
           ncol=6, frameon=False, fontsize=10)
fig.suptitle("Children under 5 per licensed childcare slot within reach", x=0.02, ha="left", fontsize=15)
fig.text(0.02, 0.005, f"Weekday 7-8am, {DATE:%B %-d, %Y}. Drive times are free-flow (no traffic). Transit: CTA, Pace, Metra, "
         f"walking at most {WALK_MAX} min per stretch. Providers: Illinois DCFS. Children: ACS 2024 5-year.",
         fontsize=8, color="#666666")
fig.subplots_adjust(bottom=0.1, top=0.92, wspace=0.02)
fig.savefig(FIG / f"{tag}_drive_vs_transit_map.png", dpi=150, bbox_inches="tight")
plt.show()
""")

md(r"""
## 8 · Worst places by driving

Ranked by **slots short** within a 10-minute drive: the slots a tract would need to reach 3 children per slot, minus what it can reach now. Compare with notebook 01's list.
""")

code(r"""
a = 1 / tracts[f"kps {MAIN_DRIVE}"]        # slots per child; 0 where nothing is in reach, NaN where not routed
tracts["slots_short_drive"] = (tracts.kids5 / DESERT - tracts.kids5 * a).clip(lower=0)
worst = (tracts[tracts.judged].sort_values("slots_short_drive", ascending=False)
         [["GEOID", "place", "county_name", "kids5", "under3", f"kps {MAIN_DRIVE}", "slots_short_drive", "kids_per_slot_near", "income"]]
         .head(25))
display(worst.round(1))
print(f"Total shortfall, {MAIN_DRIVE}: {tracts.loc[tracts[f'desert {MAIN_DRIVE}'].astype(bool), 'slots_short_drive'].sum():,.0f} slots")
""")

md(r"""
## 9 · Save
""")

code(r"""
keep = ["GEOID", "place", "county_name", "in_chicago", "kids5", "under3", "income", "judged", "desert_near",
        "kids_per_slot_near", "slots_short_drive"] + [c for c in tracts if c.startswith(("kps ", "desert "))]
tracts[keep + ["geometry"]].replace([np.inf, -np.inf], np.nan).to_file(OUT / f"tracts_travel_{tag}.gpkg")
tab.to_csv(RES / f"{tag}_deserts_by_measure.csv")
inc.to_csv(RES / f"{tag}_drive_by_income_and_area.csv")
nc.to_csv(RES / f"{tag}_no_car.csv")
worst.to_csv(RES / f"{tag}_worst_tracts_drive.csv", index=False)
print("saved to", OUT.name, "and", RES.name)
""")

md(r"""
## What's next

- **Babies and toddlers.** The capacity numbers cover all ages. IECAM (University of Illinois) publishes licensed capacity by age group for larger areas; checking how much of the supply takes infants would sharpen the story for under-3s, where the DCFS list is most complete.
- **The write-up.** The likely shape: how many kids live in a desert, the suburbs vs. Chicago, the squeezed middle, and the worst places, with a drive-time map.
""")

nb = {"cells": cells, "metadata": {"kernelspec": {"display_name": "Python 3 (geo)", "language": "python", "name": "python3"}},
      "nbformat": 4, "nbformat_minor": 5}
out = Path(__file__).resolve().parents[1] / "notebooks" / "02-travel-times.ipynb"
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(json.dumps(nb, indent=1))
print("wrote", out)
