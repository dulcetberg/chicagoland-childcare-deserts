import json
from pathlib import Path

cells = []
def md(s): cells.append({"cell_type": "markdown", "id": f"c{len(cells):02d}", "metadata": {}, "source": s.strip("\n")})
def code(s): cells.append({"cell_type": "code", "id": f"c{len(cells):02d}", "metadata": {}, "execution_count": None, "outputs": [], "source": s.strip("\n")})

md(r"""
# 01 · Where are Chicagoland's childcare deserts?

**The question for the whole project:** can families with young kids find licensed childcare near home, and who can't?

This notebook does the first part: **how many children under 5 there are for every licensed childcare slot, tract by tract, across the six Chicagoland counties** (Cook, DuPage, Kane, Lake, McHenry, Will). Notebook 02 will add travel times: can a parent without a car reach one?

**The yardstick:** the Center for American Progress defines a **childcare desert** as a census tract with more than 50 children under 5 and either no licensed providers or **more than three children for every licensed slot**. It's the most widely used definition, so results here can be compared with theirs.

**Data:**
- *DCFS Day Care Provider Lookup* (Illinois Department of Children and Family Services): every licensed provider in the state, with its address, type and licensed capacity. One CSV export, saved in `data/raw/` with the pull date.
- *American Community Survey 2024 5-year* (Census Bureau): children under 3 and 3-4, children under 6 whose parents all work, and median household income, by census tract.
- *Census cartographic boundary files 2024*: tracts and places (cartographic, so Lake Michigan isn't drawn as land).
- Addresses are turned into map points with the *Census Bureau's batch geocoder*.

**Two limits to keep in mind:**
- **Capacity isn't split by age.** Most licenses cover 6 weeks to 12 years, so school-age kids use some of the same slots. Counting every slot against kids under 5 flatters supply. That's also how the CAP study did it.
- **License-exempt programs aren't in the list:** public-school pre-K, Head Start classrooms in schools, and some church and park programs. They mostly serve 3- and 4-year-olds, so the list is most complete for **babies and toddlers.**

**To run:** open in JupyterLab with the `geo` kernel and **Run All**. Downloads and geocoding (a few minutes the first time) are cached in `data/raw/` and skipped if already there. Change `PULLED` to get fresh data.

Judgement calls are marked **Choice:**, so you can argue with them.
""")

code(r"""
import csv, io, os, re, html as htmllib, json, urllib.parse, urllib.request, zipfile, warnings
from pathlib import Path

import geopandas as gpd
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import requests
from scipy.spatial import cKDTree

warnings.filterwarnings("ignore", category=DeprecationWarning)
pd.set_option("display.width", 160)

PULLED = "2026-12-14"          # date stamp on the downloaded files
COUNTIES = {"031": "Cook", "043": "DuPage", "089": "Kane", "097": "Lake", "111": "McHenry", "197": "Will"}
DESERT = 3                     # more than this many kids under 5 per slot = desert (CAP definition)
MIN_KIDS = 50                  # tracts with this many kids under 5 or fewer aren't judged (CAP definition)
RADIUS_KM = 3                  # "nearby" for the floating-catchment version in section 5 (about 2 miles)
UTM = 26916                    # UTM zone 16N, for distances in metres

ROOT = Path(os.environ.get("CC_ROOT", Path.home() / "childcare-deserts"))
RAW, OUT, FIG, RES = ROOT / "data" / "raw", ROOT / "data", ROOT / "figures", ROOT / "results"
for p in (RAW, FIG, RES):
    p.mkdir(parents=True, exist_ok=True)

def fetch(url, name):
    f = RAW / name
    if not f.exists():
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        f.write_bytes(urllib.request.urlopen(req, timeout=300).read())
        print("downloaded", f.name)
    return f
""")

md(r"""
## 1 · Download the licensed providers

The DCFS lookup page has an **Export** button that returns every licensed provider in Illinois as one CSV. We press it the same way a browser does: load the page, then send its form back with the Export button set.
""")

code(r"""
prov_file = RAW / f"dcfs_providers_{PULLED}.csv"
if not prov_file.exists():
    U = "https://sunshine.dcfs.illinois.gov/Content/Licensing/Daycare/ProviderLookup.aspx"
    s = requests.Session(); s.headers["User-Agent"] = "Mozilla/5.0"
    page = s.get(U, timeout=60).text
    form = {m.group(1): htmllib.unescape(m.group(2))
            for m in re.finditer(r'<input type="hidden" name="([^"]+)" id="[^"]*" value="([^"]*)"', page)}
    P = "ctl00$ContentPlaceHolderContent$"
    form.update({P + "ASPxProviderName": "", P + "ASPxCity": "", P + "ASPxCounty": "", P + "ASPxZip": "",
                 P + "ASPxButtonExport": "Export"})
    r = s.post(U, data=form, timeout=300)
    assert "csv" in (r.headers.get("content-disposition") or ""), "the export didn't return a CSV"
    prov_file.write_bytes(r.content)
    print("downloaded", prov_file.name)

raw = pd.read_csv(prov_file, dtype=str)
raw["capacity"] = pd.to_numeric(raw.DayCapacity, errors="coerce")
print(f"{len(raw):,} providers in Illinois")
display(raw.groupby("FacilityType").capacity.agg(providers="size", slots="sum"))
display(raw.Status.value_counts().to_frame("providers"))
""")

md(r"""
**Facility types:** `DCC` = day care center, `DCH` = family day care home (care in the provider's own home, usually up to 8 to 12 kids), `GDC` = group day care home (a larger home, up to 16).

**Choice: which providers count.** Providers that hold a license or permit, or are waiting on a renewal or an address change, are open. Providers the state refused to renew, revoked, or that surrendered their license, or face pending revocation, are dropped.

**Choice: county.** DCFS codes Chicago addresses as `CITY OF CHICAGO` rather than Cook, and leaves about 150 blank. So we keep every provider whose county is one of the six, Chicago, or blank, and decide the county in section 2 from where the address lands on the map.
""")

code(r"""
OPEN = ["License issued (IL)", "Pending renewal application (RN)", "Permit issued (IP)",
        "Pending address change application (AD)", "Amended permit (AP)"]
p = raw[raw.Status.isin(OPEN)].copy()
cty = p.County.str.upper().str.strip()
p = p[cty.isin([v.upper() for v in COUNTIES.values()] + ["CITY OF CHICAGO"]) | cty.isna()].copy()
print("blank county, kept for now:", p.County.isna().sum())
print("no capacity listed, dropped:", (p.capacity.isna() | p.capacity.eq(0)).sum())
p = p[p.capacity.gt(0)].copy()
p["type"] = p.FacilityType.map({"DCC": "center", "DCH": "family home", "GDC": "group home"})
print(f"{len(p):,} open providers to place on the map")
""")

md(r"""
## 2 · Put the providers on the map

The Census Bureau's batch geocoder matches each street address to a point. It takes up to 10,000 addresses at a time; we send them in chunks of 1,000 so one slow chunk doesn't time out the rest.

About 7% of the slots are at addresses it can't match, mostly centers in newer developments and office campuses. **Choice:** unmatched *centers* get a second try with OpenStreetMap's geocoder (Nominatim), at its limit of one request per second (about 2 minutes). Unmatched family and group homes are left out instead: they're people's houses, and together they hold only a few hundred slots. The cell prints what's still missing.

Then each provider gets its county from where it lands, and anything outside the six counties is dropped.
""")

code(r"""
geo_file = RAW / f"geocoded_{PULLED}.csv"
if not geo_file.exists():
    GEOCODER = "https://geocoding.geo.census.gov/geocoder/locations/addressbatch"
    rows = []
    for i in range(0, len(p), 1000):
        chunk = p.iloc[i:i + 1000]
        buf = io.StringIO(); w = csv.writer(buf)
        for _, r in chunk.iterrows():
            w.writerow([r.ProviderID, r.Street, r.City, "IL", (r.Zip or "")[:5]])
        resp = requests.post(GEOCODER, files={"addressFile": ("a.csv", buf.getvalue())},
                             data={"benchmark": "Public_AR_Current"}, timeout=900)
        resp.raise_for_status()
        for rec in csv.reader(io.StringIO(resp.text)):
            if len(rec) >= 6 and rec[2] == "Match":
                lon, lat = rec[5].split(",")
                rows.append({"ProviderID": rec[0], "match": "census " + rec[3].lower(), "lon": float(lon), "lat": float(lat)})
        print(f"census geocoder: {min(i + 1000, len(p)):,} of {len(p):,} sent")
    pd.DataFrame(rows).to_csv(geo_file, index=False)

osm_file = RAW / f"geocoded_osm_{PULLED}.csv"
if not osm_file.exists():
    import time
    done = set(pd.read_csv(geo_file, dtype={"ProviderID": str}).ProviderID)
    todo = p[~p.ProviderID.isin(done) & p.type.eq("center")]
    rows = []
    for k, r in enumerate(todo.itertuples()):
        q = {"street": r.Street, "city": r.City, "state": "Illinois", "postalcode": (r.Zip or "")[:5],
             "countrycodes": "us", "format": "jsonv2", "limit": 1}
        hit = requests.get("https://nominatim.openstreetmap.org/search", params=q, timeout=60,
                           headers={"User-Agent": "childcare-deserts-notebook/1.0"}).json()
        if not hit:   # retry as one line, without a suite/unit/room number
            street = re.sub(r"\s*(#|\bSTE\b|\bSUITE\b|\bUNIT\b|\bRM\b|\bROOM\b|\bBLDG\b|\bFL\b).*$", "", r.Street, flags=re.I)
            time.sleep(1.1)
            hit = requests.get("https://nominatim.openstreetmap.org/search", timeout=60,
                               params={"q": f"{street}, {r.City}, IL {(r.Zip or '')[:5]}", "countrycodes": "us",
                                       "format": "jsonv2", "limit": 1},
                               headers={"User-Agent": "childcare-deserts-notebook/1.0"}).json()
        if hit:
            rows.append({"ProviderID": r.ProviderID, "match": "osm", "lon": float(hit[0]["lon"]), "lat": float(hit[0]["lat"])})
        time.sleep(1.1)
        if (k + 1) % 25 == 0:
            print(f"OpenStreetMap: {k + 1} of {len(todo)} tried")
    pd.DataFrame(rows, columns=["ProviderID", "match", "lon", "lat"]).to_csv(osm_file, index=False)

g = pd.concat([pd.read_csv(f, dtype={"ProviderID": str}) for f in (geo_file, osm_file)])
p = p.drop(columns=[c for c in ("match", "lon", "lat") if c in p]).merge(g, on="ProviderID", how="left")
print(p.match.fillna("not matched").value_counts().to_string(), "\n")
miss = p.lon.isna()
print(f"matched {(~miss).sum():,} of {len(p):,} providers ({(~miss).mean():.1%}); "
      f"unmatched hold {p.loc[miss, 'capacity'].sum():,.0f} of {p.capacity.sum():,.0f} slots "
      f"({p.loc[miss, 'capacity'].sum() / p.capacity.sum():.1%})")
display(p[miss].groupby("type").capacity.agg(providers="size", slots="sum"))
prov = gpd.GeoDataFrame(p[~miss], geometry=gpd.points_from_xy(p.lon[~miss], p.lat[~miss]), crs=4326).to_crs(UTM)

# county from location
zf = fetch("https://www2.census.gov/geo/tiger/GENZ2024/shp/cb_2024_17_tract_500k.zip", "cb_2024_17_tract_500k.zip")
cty_shapes = gpd.read_file(zf)
cty_shapes = cty_shapes[cty_shapes.COUNTYFP.isin(list(COUNTIES))].dissolve("COUNTYFP").reset_index().to_crs(UTM)
prov = gpd.sjoin(prov, cty_shapes[["COUNTYFP", "geometry"]].rename(columns={"COUNTYFP": "cfips"}),
                 predicate="within", how="left").drop(columns="index_right")
print(f"outside the six counties, dropped: {prov.cfips.isna().sum()} "
      f"(of which DCFS listed {prov.loc[prov.cfips.isna(), 'County'].isna().sum()} with a blank county)")
prov = prov[prov.cfips.notna()].copy()
prov["county"] = prov.cfips.map(COUNTIES)

print(f"\n{len(prov):,} open providers in the six counties, {prov.capacity.sum():,.0f} licensed slots")
t = prov.groupby(["county", "type"]).capacity.agg(providers="size", slots="sum").unstack("type", fill_value=0)
t.loc["All six counties"] = t.sum()
display(t.astype(int))
""")

md(r"""
## 3 · Children, by census tract

From the ACS 2024 5-year estimates:
- `B09001_003`, `B09001_004`: children **under 3** and **3 to 4**. Under 5 is the sum.
- `B23008_004`, `_010`, `_013`: children **under 6 whose parents all work** (both parents in a two-parent family, or the one parent in a single-parent family). These are the kids most likely to need care.
- `B19013_001`: median household income.

The API key is read from `~/.census_api_key` and never printed.
""")

code(r"""
KEY = (Path.home() / ".census_api_key").read_text().strip()
VARS = {"B09001_003E": "under3", "B09001_004E": "age3_4", "B23008_004E": "w_both", "B23008_010E": "w_dad",
        "B23008_013E": "w_mom", "B23008_002E": "under6", "B19013_001E": "income"}
acs_file = RAW / "acs2024_tracts.csv"
if not acs_file.exists():
    url = ("https://api.census.gov/data/2024/acs/acs5?get=" + ",".join(VARS) + "&for=tract:*&in=state:17"
           "&in=county:" + ",".join(COUNTIES) + "&key=" + KEY)
    data = json.loads(urllib.request.urlopen(url, timeout=300).read())
    pd.DataFrame(data[1:], columns=data[0]).to_csv(acs_file, index=False)
    print("downloaded", acs_file.name)

acs = pd.read_csv(acs_file, dtype=str).rename(columns=VARS)
acs["GEOID"] = acs.state + acs.county + acs.tract
for c in VARS.values():
    acs[c] = pd.to_numeric(acs[c], errors="coerce")
acs.loc[acs.income < 0, "income"] = np.nan          # the API's "not available" code
acs["kids5"] = acs.under3 + acs.age3_4
acs["working6"] = acs.w_both + acs.w_dad + acs.w_mom
acs["county_name"] = acs.county.map(COUNTIES)

zf = fetch("https://www2.census.gov/geo/tiger/GENZ2024/shp/cb_2024_17_tract_500k.zip", "cb_2024_17_tract_500k.zip")
tracts = gpd.read_file(zf)
tracts = tracts[tracts.COUNTYFP.isin(COUNTIES)][["GEOID", "geometry"]].to_crs(UTM)
tracts = tracts.merge(acs[["GEOID", "county_name", "under3", "age3_4", "kids5", "under6", "working6", "income"]],
                      on="GEOID", how="left")

pf = fetch("https://www2.census.gov/geo/tiger/GENZ2024/shp/cb_2024_17_place_500k.zip", "cb_2024_17_place_500k.zip")
chicago = gpd.read_file(pf).query("NAME == 'Chicago'").to_crs(UTM)
pts = tracts.representative_point()
tracts["in_chicago"] = pts.within(chicago.geometry.iloc[0])

print(f"{len(tracts):,} tracts, {tracts.kids5.sum():,.0f} children under 5 "
      f"({tracts.under3.sum():,.0f} under 3), {tracts.working6.sum():,.0f} under 6 with all parents working")
display(tracts.groupby("county_name")[["kids5", "under3", "working6"]].sum().astype(int))
""")

md(r"""
## 4 · Childcare deserts, the CAP way

Count the licensed slots inside each tract and divide the tract's children under 5 by them. A tract is a **desert** if it has more than 50 children under 5 and either no slots or more than 3 children per slot.

This is easy to explain, but it treats tract lines as walls: a family just across the street from a big center counts as having nothing. Section 5 fixes that.
""")

code(r"""
j = gpd.sjoin(prov[["capacity", "type", "geometry"]], tracts[["GEOID", "geometry"]], predicate="within")
print(f"providers outside every tract (on a county edge or in the lake): {len(prov) - len(j)}")
slots = j.groupby("GEOID").capacity.sum()
tracts["slots"] = tracts.GEOID.map(slots).fillna(0)
tracts["judged"] = tracts.kids5 > MIN_KIDS
tracts["kids_per_slot"] = np.where(tracts.slots > 0, tracts.kids5 / tracts.slots.replace(0, np.nan), np.inf)
tracts["desert_cap"] = tracts.judged & (tracts.kids_per_slot > DESERT)

def share(df, flag):
    return pd.Series({"tracts judged": df.judged.sum(), "deserts": df[flag].sum(),
                      "kids under 5": df.kids5.sum(), "kids in deserts": df.loc[df[flag], "kids5"].sum(),
                      "% of kids in deserts": 100 * df.loc[df[flag], "kids5"].sum() / df.kids5.sum()})

cap_tab = tracts.groupby("county_name").apply(share, flag="desert_cap", include_groups=False)
cap_tab.loc["All six counties"] = share(tracts, "desert_cap")
display(cap_tab.round(1))
""")

md(r"""
## 5 · Deserts, counting providers nearby

Families don't stop at tract lines. The standard fix is a **two-step floating catchment** (2SFCA), used in public health for doctors per patient:
1. For each provider, add up the children under 5 living within `RADIUS_KM` of it. Its slots are shared among them: a 100-slot center with 400 kids nearby offers 0.25 slots per child.
2. For each place where kids live, add up those shares for every provider within `RADIUS_KM`. The result is slots per child within reach; flip it to get **children per nearby slot**.

A tract where many families compete for the same few centers scores badly even if a center sits inside it.

**Choice: measure from where people live, not from the middle of the tract.** Suburban tracts can be miles across, and a single point in the middle can be more than 3 km from a center that's inside the same tract. So the distances run from every populated **2020 Census block** (about the size of a city block), and each block gets a share of its tract's children in proportion to its population. A tract's score is the average over its blocks, weighted by children. Block populations come from Census TIGERweb (`POP100`), downloaded once.

**Choice: a tract's own providers always count** for everyone in it, even if they're more than 3 km away, and a provider's own tract's children always count toward its demand.

**Edge effect:** providers just over the line in Kendall, DeKalb, Grundy, Kankakee or Boone counties, or in Indiana or Wisconsin, aren't counted, so tracts on the outer edge of the region look a little worse than they are.

**Choice: `RADIUS_KM = 3`** (about 2 miles), as a straight line. That's a short drive anywhere, and a long walk with a stroller. Notebook 02 replaces it with real travel times. Change it at the top and rerun to see how much it matters.
""")

code(r"""
blk_file = RAW / "blocks2020_chicagoland.csv"
if not blk_file.exists():
    url = "https://tigerweb.geo.census.gov/arcgis/rest/services/TIGERweb/Tracts_Blocks/MapServer/2/query?"
    where = "STATE='17' AND COUNTY IN (" + ",".join(f"'{c}'" for c in COUNTIES) + ")"
    parts, offset = [], 0
    while True:
        q = urllib.parse.urlencode({"where": where, "outFields": "GEOID,POP100,INTPTLAT,INTPTLON",
                                    "returnGeometry": "false", "orderByFields": "GEOID", "resultOffset": offset,
                                    "resultRecordCount": 10000, "f": "json"})
        feats = json.loads(urllib.request.urlopen(url + q, timeout=180).read())["features"]
        parts += [f["attributes"] for f in feats]
        if len(feats) < 10000:
            break
        offset += 10000
    pd.DataFrame(parts).to_csv(blk_file, index=False)
    print("downloaded", blk_file.name)

blk = pd.read_csv(blk_file, dtype={"GEOID": str})
blk = blk[blk.POP100 > 0].copy()
blk["tract"] = blk.GEOID.str[:11]
blk = blk[blk.tract.isin(tracts.GEOID)].reset_index(drop=True)
blk["kids"] = blk.tract.map(tracts.set_index("GEOID").kids5.fillna(0)) * blk.POP100 / blk.groupby("tract").POP100.transform("sum")
bxy = gpd.GeoSeries(gpd.points_from_xy(blk.INTPTLON, blk.INTPTLAT), crs=4326).to_crs(UTM)
print(f"{len(blk):,} populated 2020 blocks; children placed: {blk.kids.sum():,.0f} of {tracts.kids5.sum():,.0f}")
""")

code(r"""
R = RADIUS_KM * 1000
bp = np.column_stack([bxy.x, bxy.y])
pp = np.column_stack([prov.geometry.x, prov.geometry.y])
kids = blk.kids.to_numpy()
cap = prov.capacity.to_numpy()

# which tract each provider sits in, and the blocks of each tract (for the own-tract rule)
ptract = gpd.sjoin(prov[["geometry"]], tracts[["GEOID", "geometry"]], predicate="within", how="left").GEOID
ptract = ptract[~ptract.index.duplicated()].reindex(prov.index).to_numpy()
blocks_of = blk.groupby("tract").groups
provs_of = pd.Series(range(len(prov))).groupby(ptract).groups if len(prov) else {}

# step 1: children near each provider (within R, plus its own tract)
near_blocks = cKDTree(bp).query_ball_point(pp, R)
demand = np.empty(len(prov))
for j, ix in enumerate(near_blocks):
    own = blocks_of.get(ptract[j], []) if isinstance(ptract[j], str) else []
    demand[j] = kids[list(set(ix) | set(own))].sum()
ratio = np.where(demand > 0, cap / np.where(demand > 0, demand, 1), 0)

# step 2: slots per child within reach of each block (within R, plus its tract's own providers)
near_prov = cKDTree(pp).query_ball_point(bp, R)
access = np.empty(len(blk))
for i, ix in enumerate(near_prov):
    own = provs_of.get(blk.tract.iat[i], [])
    access[i] = ratio[list(set(ix) | set(own))].sum()
blk["access"] = access

# tract score: children-weighted average over its blocks
w = blk.assign(wa=blk.access * blk.kids).groupby("tract")[["wa", "kids"]].sum()
tract_access = (w.wa / w.kids.replace(0, np.nan)).reindex(tracts.GEOID).fillna(0).to_numpy()
tracts["slots_near_per_kid"] = tract_access
tracts["kids_per_slot_near"] = np.where(tract_access > 0, 1 / np.where(tract_access > 0, tract_access, 1), np.inf)
tracts["desert_near"] = tracts.judged & (tracts.kids_per_slot_near > DESERT)

near_tab = tracts.groupby("county_name").apply(share, flag="desert_near", include_groups=False)
near_tab.loc["All six counties"] = share(tracts, "desert_near")
display(near_tab.round(1))

both = pd.crosstab(tracts.loc[tracts.judged, "desert_cap"], tracts.loc[tracts.judged, "desert_near"],
                   rownames=["desert, CAP way"], colnames=["desert, nearby way"])
display(both)
""")

md(r"""
## 6 · Who lives in the deserts?

Using the nearby version from section 5: what share of children under 5, and of kids under 6 whose parents all work, live in a desert, split by
- **Chicago vs suburbs** (tracts whose middle point falls inside the city), and
- **tract income**, in five equal groups of tracts by median household income (lowest fifth to highest fifth), and
- **income within Chicago and within the suburbs separately**, using the same five income groups. The poorest tracts are mostly in Chicago, which has the most centers, so the overall income pattern could just be the city-suburb gap in disguise. This table checks.
""")

code(r"""
j6 = tracts[tracts.judged].copy()
j6["area"] = np.where(j6.in_chicago, "Chicago", "Suburbs")
j6["income group"] = pd.qcut(j6.income, 5, labels=["lowest fifth", "2nd", "middle", "4th", "highest fifth"])

def who(df):
    d = df.desert_near
    return pd.Series({"tracts": len(df), "kids under 5": df.kids5.sum(),
                      "% kids under 5 in deserts": 100 * df.loc[d, "kids5"].sum() / df.kids5.sum(),
                      "% kids with working parents in deserts": 100 * df.loc[d, "working6"].sum() / df.working6.sum(),
                      "median kids per nearby slot": df.kids_per_slot_near.replace(np.inf, np.nan).median()})

by_area = j6.groupby("area").apply(who, include_groups=False)
by_income = j6.groupby("income group", observed=True).apply(who, include_groups=False)
by_income["median household income"] = j6.groupby("income group", observed=True).income.median()
display(by_area.round(1)); display(by_income.round(1))

by_both = j6.groupby(["income group", "area"], observed=True).apply(who, include_groups=False)
split = by_both["% kids under 5 in deserts"].unstack("area").round(1)
split[["tracts: Chicago", "tracts: suburbs"]] = by_both["tracts"].unstack("area").fillna(0).astype(int).to_numpy()
split.insert(0, "median household income", by_income["median household income"].round(-2))
print("% of kids under 5 living in a desert, by income group, Chicago and suburbs separately")
display(split)
""")

md(r"""
## 7 · Map

Children under 5 per licensed slot within about 2 miles (section 5). **Darker is worse.** The two darkest steps are deserts. Grey tracts have 50 or fewer children under 5 and aren't judged.

Provider points aren't drawn. Most are family day care homes, which are someone's house.

**Reading it:** the big dark tracts on the outer edges of McHenry, Kane and Will are mostly farmland: large areas with few children, where no provider is within 2 miles but families drive farther anyway. They look more alarming than they are. Notebook 02's drive times will be fairer there. The dense, populated tracts are where a dark color means the most kids affected.
""")

code(r"""
BINS = [0, 1, 2, 3, 5, np.inf]
LABELS = ["under 1 child per slot", "1-2", "2-3", "3-5 (desert)", "more than 5 (desert)"]
STEPS = ["#cce3fd", "#84b9f3", "#338ced", "#1b64be", "#0e3d7e"]
GREY = "#e6e6e6"

m = tracts.copy()
m["bin"] = pd.cut(m.kids_per_slot_near, BINS, labels=False, right=True)
counties = tracts.dissolve("county_name")

fig, axes = plt.subplots(1, 2, figsize=(15, 10), gridspec_kw={"width_ratios": [1.15, 1]})
for ax, (title, clip) in zip(axes, [("Six counties", None), ("Chicago", chicago)]):
    d = m if clip is None else m[m.in_chicago]
    d[~d.judged].plot(ax=ax, color=GREY, linewidth=0)
    for k, col in enumerate(STEPS):
        d[d.judged & d.bin.eq(k)].plot(ax=ax, color=col, linewidth=0)
    if clip is None:
        counties.boundary.plot(ax=ax, color="white", linewidth=1.2)
        for name, c in counties.representative_point().items():
            ax.annotate(name, (c.x, c.y), fontsize=10, ha="center", color="#191919",
                        bbox=dict(boxstyle="round,pad=0.2", fc="white", ec="none", alpha=0.7))
    else:
        clip.boundary.plot(ax=ax, color="#191919", linewidth=0.6)
    ax.set_title(title, loc="left", fontsize=13); ax.set_axis_off()

handles = [plt.Rectangle((0, 0), 1, 1, color=c) for c in STEPS + [GREY]]
fig.legend(handles, LABELS + ["50 or fewer kids under 5"], loc="lower center", bbox_to_anchor=(0.5, 0.035),
           ncol=6, frameon=False, fontsize=10)
fig.suptitle("Children under 5 per licensed childcare slot within about 2 miles", x=0.02, ha="left", fontsize=15)
fig.text(0.02, 0.005, f"Licensed providers: Illinois DCFS, pulled {PULLED}. Children: ACS 2024 5-year. "
         "Two-step floating catchment, 3 km straight-line radius. Excludes license-exempt programs such as public-school pre-K.",
         fontsize=8, color="#666666")
fig.subplots_adjust(bottom=0.1, top=0.92, wspace=0.02)
fig.savefig(FIG / "kids_per_slot_map.png", dpi=150, bbox_inches="tight")
plt.show()
""")

md(r"""
## 8 · Worst places

Ranked by **how many slots short** each tract is: the slots it would need to get down to 3 children per slot, minus what it can reach now (`kids under 5 ÷ 3 − kids under 5 × slots per kid nearby`). That puts the places where the most families are affected at the top, rather than tiny rural tracts with no provider nearby.

Place names come from the Census place each tract's middle falls in ("unincorporated" if none). Look for clusters: one bad tract can be noise, a run of them is a pattern.
""")

code(r"""
places = gpd.read_file(pf).to_crs(UTM)[["NAME", "geometry"]]
pl = gpd.sjoin(gpd.GeoDataFrame(geometry=pts.to_crs(UTM)), places, predicate="within", how="left").NAME
tracts["place"] = pl[~pl.index.duplicated()].reindex(tracts.index).fillna("unincorporated").to_numpy()
tracts["slots_short"] = (tracts.kids5 / DESERT - tracts.kids5 * tracts.slots_near_per_kid).clip(lower=0).fillna(0)

worst = (tracts[tracts.judged].sort_values("slots_short", ascending=False)
         [["GEOID", "place", "county_name", "kids5", "under3", "working6", "slots", "kids_per_slot_near", "slots_short", "income"]]
         .head(25))
display(worst.round(1))
print(f"Total shortfall across all desert tracts: {tracts.loc[tracts.desert_near, 'slots_short'].sum():,.0f} slots")
""")

md(r"""
## 9 · Save
""")

code(r"""
keep = ["ProviderID", "DoingBusinessAs", "Street", "City", "Zip", "county", "type", "DayAgeRange",
        "capacity", "Status", "match", "geometry"]
prov[keep].to_file(OUT / "providers.gpkg")
tracts.drop(columns=[]).assign(kids_per_slot=tracts.kids_per_slot.replace(np.inf, np.nan),
                               kids_per_slot_near=tracts.kids_per_slot_near.replace(np.inf, np.nan)
                               ).to_file(OUT / "tracts.gpkg")
cap_tab.to_csv(RES / "deserts_cap_by_county.csv")
near_tab.to_csv(RES / "deserts_nearby_by_county.csv")
by_area.to_csv(RES / "deserts_by_area.csv")
by_income.to_csv(RES / "deserts_by_income.csv")
split.to_csv(RES / "deserts_by_income_and_area.csv")
worst.to_csv(RES / "worst_tracts.csv", index=False)
print("saved:", *sorted(x.name for x in OUT.glob("*.gpkg")), *sorted(x.name for x in RES.glob("*.csv")), sep="\n  ")
""")

md(r"""
## What's next

**Notebook 02 (can you get there?):** swap the straight-line 2 miles for real travel times, using the r5py setup from `~/transit-access`:
- **By car** for everyone, and **by transit** for the households with no car.
- **On the way to work:** a parent who drops a toddler off on the way to the train has a different map than one going from home and back.

**Babies and toddlers:** the DCFS list doesn't split capacity by age. IECAM (University of Illinois) publishes licensed capacity by age group for larger areas, which could tell us how much of the supply actually takes infants.
""")

nb = {"cells": cells, "metadata": {"kernelspec": {"display_name": "Python 3 (geo)", "language": "python", "name": "python3"}},
      "nbformat": 4, "nbformat_minor": 5}
out = Path(__file__).resolve().parents[1] / "notebooks" / "01-childcare-deserts.ipynb"
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(json.dumps(nb, indent=1))
print("wrote", out)
