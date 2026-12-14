"""Dark figures for the bergstromgis.com page, built from the notebooks' saved results.

Run after notebooks 01 and 02:   ~/miniconda3/envs/geo/bin/python make_figures.py
Writes figures/drive_map_dark.png, transit_map_dark.png, income_dark.png and hero_dark.png (1200x630 card).
An optional argument sends the output to another folder.
"""
import sys
from pathlib import Path

import geopandas as gpd
import matplotlib
matplotlib.use("Agg")
import matplotlib.patheffects as pe
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
DATA, RES = ROOT / "data", ROOT / "results"
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "figures"
OUT.mkdir(parents=True, exist_ok=True)
UTM = 26916
CREDIT = "Map by Brian Bergstrom  ·  December 2026  ·  bergstromgis.com"
SOURCES = "Providers: Illinois DCFS, December 2026. Children: ACS 2020-2024."

# bergstromgis.com brand tokens (--bg, --text, --text-muted) plus a land tone, as in earlier posts
BG, TEXT, SUB, MUTED, LAND = "#120D0B", "#F1E7D6", "#D8CAB4", "#B4A28C", "#2A201B"
# diverging around the desert line (3 kids per slot): blue arm = enough care, orange arm = desert.
# Each arm validated as a one-hue ordinal ramp on BG; blue vs orange passes CVD and normal-vision separation.
BINS = [0, 1, 2, 3, 5, np.inf]
STEPS = ["#1757ac", "#257de0", "#519ced", "#a8461a", "#e76624"]
LABELS = ["under 1", "1 to 2", "2 to 3", "3 to 5  (desert)", "more than 5  (desert)"]
NOT_JUDGED = "#3a2f29"
BLUE = "#338ced"
HALO = [pe.withStroke(linewidth=3, foreground=BG)]
plt.rcParams.update({"font.family": "DejaVu Sans", "text.color": TEXT, "axes.edgecolor": MUTED,
                     "xtick.color": MUTED, "ytick.color": MUTED, "axes.labelcolor": MUTED})

tracts = gpd.read_file(DATA / "tracts_travel_full.gpkg").to_crs(UTM)
for c in ["judged", "in_chicago"]:
    tracts[c] = tracts[c].astype(bool)
counties = tracts.dissolve("county_name")
chicago = tracts[tracts.in_chicago].union_all()
# label spots (lon, lat), placed by hand: Cook's own center falls in Chicago, and Chicago's label sits in the lake
LABEL_AT = {"McHenry": (-88.45, 42.33), "Lake": (-88.0, 42.33), "Kane": (-88.43, 41.93), "DuPage": (-88.09, 41.84),
            "Cook": (-87.8, 41.62), "Will": (-88.05, 41.42), "Chicago": (-87.49, 41.95)}
LABEL_AT = dict(zip(LABEL_AT, gpd.GeoSeries(gpd.points_from_xy(*zip(*LABEL_AT.values())), crs=4326)
                    .to_crs(UTM).apply(lambda p: (p.x, p.y))))


def kps_map(ax, col, labels=True):
    # GeoPackage stores "no slots in reach" (infinite kids per slot) as NULL; every judged tract was routed
    k = tracts[col].fillna(np.inf)
    cls = pd.cut(k, BINS, labels=False)
    tracts[~tracts.judged].plot(ax=ax, color=NOT_JUDGED, linewidth=0)
    for i, c in enumerate(STEPS):
        sel = tracts[tracts.judged & cls.eq(i)]
        if len(sel):
            sel.plot(ax=ax, color=c, linewidth=0)
    counties.boundary.plot(ax=ax, color=BG, linewidth=1.6)
    gpd.GeoSeries([chicago], crs=UTM).boundary.plot(ax=ax, color=TEXT, linewidth=1.1)
    if labels:
        for name, (x, y) in LABEL_AT.items():
            ax.text(x, y, name, fontsize=12, ha="center", va="center", color=TEXT, path_effects=HALO,
                    fontweight="bold" if name == "Chicago" else "normal")
    ax.set_axis_off()


def legend_handles():
    hs = [plt.Rectangle((0, 0), 1, 1, color=c) for c in STEPS + [NOT_JUDGED]]
    hs.append(plt.Line2D([], [], color=TEXT, linewidth=1.4))
    return hs, LABELS + ["50 or fewer kids (not judged)", "Chicago city limits"]


def map_figure(col, title, sub, note, path):
    fig = plt.figure(figsize=(8, 10.4), facecolor=BG)
    ax = fig.add_axes([0.0, 0.07, 1.0, 0.82])
    kps_map(ax, col)
    hs, ls = legend_handles()
    # sits in the empty corner south of Kane County, clear of Will
    leg = fig.legend(hs, ls, loc="upper left", bbox_to_anchor=(0.03, 0.385), frameon=False, fontsize=12, labelcolor=TEXT,
              handlelength=1.6, labelspacing=0.45, title="Kids under 5 per licensed slot",
              title_fontproperties={"size": 12, "weight": "bold"}, alignment="left")
    leg.get_title().set_color(TEXT)
    fig.text(0.03, 0.975, title, fontsize=22, fontweight="bold", color=TEXT, va="top")
    fig.text(0.03, 0.93, sub, fontsize=13, color=SUB, va="top")
    fig.text(0.03, 0.014, note + "\n" + SOURCES + "\n" + CREDIT, fontsize=9.5, color=MUTED, va="bottom", linespacing=1.5)
    fig.savefig(path, dpi=150, facecolor=BG)
    plt.close(fig)
    print("wrote", path)


# ---- 1 · Drive map -------------------------------------------------------------------------------
map_figure("kps drive 10 min", "Childcare within a 10-minute drive",
           "Kids under 5 per licensed childcare slot a family can reach by car",
           "Weekday morning, no traffic. Each provider's slots are shared among all the kids who can reach it.",
           OUT / "drive_map_dark.png")

# ---- 2 · Transit map -----------------------------------------------------------------------------
map_figure("kps transit 30 min", "Childcare within 30 minutes by transit",
           "Kids under 5 per licensed childcare slot a family can reach without a car",
           "Weekday 7-8 am. CTA, Pace and Metra, walking at most 15 minutes at a time.",
           OUT / "transit_map_dark.png")

# ---- 3 · Income chart ----------------------------------------------------------------------------
inc = pd.read_csv(RES / "full_drive_by_income_and_area.csv")
ticks = [f"{g}\n${m / 1000:.0f}k" for g, m in zip(["lowest\nfifth", "second", "middle", "fourth", "highest\nfifth"],
                                                  inc["median household income"])]
fig, axes = plt.subplots(1, 2, figsize=(8, 5.6), sharey=True, facecolor=BG)
fig.subplots_adjust(left=0.04, right=0.98, top=0.7, bottom=0.25, wspace=0.08)
for ax, area in zip(axes, ["Chicago", "Suburbs"]):
    ax.set_facecolor(BG)
    v = inc[area].to_numpy()
    x = np.arange(len(v))
    ax.bar(x, v, width=0.62, color=BLUE)
    for xi, vi in zip(x, v):
        ax.text(xi, vi + 1, f"{int(vi + 0.5)}%", ha="center", va="bottom", fontsize=12, color=TEXT)
    ax.set_xticks(x, ticks, fontsize=10)
    ax.tick_params(axis="x", length=0, pad=6)
    ax.set_yticks([])
    for sp in ("top", "right", "left"):
        ax.spines[sp].set_visible(False)
    ax.set_title(area, loc="left", fontsize=14, color=TEXT, fontweight="bold")
    ax.set_ylim(0, 48)
fig.text(0.04, 0.965, "Middle-income neighborhoods are the most\nlikely to be childcare deserts", fontsize=18,
         fontweight="bold", va="top", linespacing=1.2)
fig.text(0.04, 0.83, "Share of kids under 5 living in a desert, within a 10-minute drive,\n"
         "by the neighborhood's median household income", fontsize=12, color=SUB, va="top", linespacing=1.35)
fig.text(0.04, 0.015, "Census tracts in five equal groups by median household income (six counties together).\n"
         + SOURCES + "\n" + CREDIT.replace("Map", "Chart"), fontsize=9.5, color=MUTED, va="bottom", linespacing=1.5)
fig.savefig(OUT / "income_dark.png", dpi=150, facecolor=BG)
plt.close(fig)
print("wrote", OUT / "income_dark.png")

# ---- 4 · Hero card, 1200 x 630 -------------------------------------------------------------------
fig = plt.figure(figsize=(8, 4.2), dpi=150, facecolor=BG)
ax = fig.add_axes([0.55, 0.02, 0.43, 0.96])
kps_map(ax, "kps drive 10 min", labels=False)
fig.text(0.05, 0.84, "Chicagoland's\nchildcare deserts", fontsize=21, fontweight="bold",
         color=TEXT, va="top", linespacing=1.15)
fig.text(0.05, 0.53, "1 in 4 kids under 5 lives where there\nisn't enough licensed childcare within\n"
         "a 10-minute drive. Most are in the suburbs.", fontsize=10.5, color=SUB, va="top", linespacing=1.5)
for i, (c, l) in enumerate([(STEPS[4], "more than 5 kids per slot"), (STEPS[3], "3 to 5 kids per slot"),
                            (STEPS[1], "fewer than 3")]):
    y = 0.27 - i * 0.055
    fig.patches.append(plt.Rectangle((0.05, y), 0.022, 0.035, color=c, transform=fig.transFigure))
    fig.text(0.082, y + 0.004, l, fontsize=8.5, color=TEXT)
fig.text(0.05, 0.04, "bergstromgis.com", fontsize=8, color=MUTED)
fig.savefig(OUT / "hero_dark.png", dpi=150, facecolor=BG)
plt.close(fig)
print("wrote", OUT / "hero_dark.png")
