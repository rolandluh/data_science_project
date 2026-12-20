"""Build the 2030/2035 scenario workbook from the StandortTOOL dashboard and the NOW study.

Inputs
- data/raw/standorttool_kreise_bw_raw.csv: values read from the StandortTOOL dashboard charts
  (https://standorttool.de/dashboard?infrastructure=pkw&region=<id>), one row per Kreis plus
  Baden-Württemberg (region 9). Collected by hand in the browser on 16 Dec 2026, because the
  dashboard offers no bulk download and blocks scripted access. Region ids 196-239 are the 44
  Kreise in official code order (checked against the names shown on each page).
- data/processed/kreise_bw.geojson: official Kreis codes and names.
- NOW GmbH (2024): "Ladeinfrastruktur nach 2025/2030: Szenarien für den Markthochlauf",
  Neuauflage 2024. Germany-wide figures typed in below (STUDY_ROWS), with printed page numbers.

Output
- data/processed/future_demand_now_bw.xlsx: one workbook to share (README, per-Kreis table with
  derived factors, totals check, study figures).

Factor definition (notes and concepts/optimizer_v1.md, section 7):
    factor_Y = (public demand in Y / public demand in 2026) / (charging points in Y / 2026)
The dashboard gives only the demand *on top of* today's installed power, so demand in year Y is
taken as installed power 2026 + additional demand in Y (ASSUMPTION below).
"""

from pathlib import Path
import json

import pandas as pd

import params as P

ROOT = Path(__file__).resolve().parents[1]
RAW_CSV = ROOT / "data" / "raw" / "standorttool_kreise_bw_raw.csv"
KREISE = ROOT / "data" / "processed" / "kreise_bw.geojson"
OUT = ROOT / P.FUTURE_FACTORS_XLSX  # read by src/optimize.py (kreis_factors)

# --- tunable parameters -------------------------------------------------------------------
FIRST_KREIS_REGION_ID = 196            # dashboard region id of 08111 Stuttgart
BW_REGION_ID = 9
BASE_YEAR = 2026
TARGET_YEARS = tuple(P.SCENARIO_YEARS)  # params.py, shared with the optimizer
GROWTH_YEARS = tuple(P.SUPPLY_TREND_YEARS)  # points added in these years -> linear growth per year
# ASSUMPTION: public demand in year Y = installed charging power 2026 (all traffic) + additional
# demand in Y. Where additional demand is 0 the true demand may be lower (surplus is not shown),
# so the 2026 baseline is overstated there and the ratio is a lower bound.

POINT_TYPES = ("NLP", "SLP", "HPC")    # normal (<=22 kW), fast (>22 to <150 kW), high power (>=150 kW)

# Charging-hours reference for Baden-Württemberg shown on the dashboard (national access point
# data, average per observed point and day, 2026). Read on 16 Dec 2026.
DASHBOARD_UTILISATION_BW = [
    # point type, observed points, sessions per point and day, charging hours per point and day
    ("NLP (up to 22 kW)", 14742, 0.674, 2.158),
    ("SLP (over 22 kW to 150 kW)", 2920, 1.445, 1.931),
    ("HPC (150 kW and more)", 3376, 4.210, 2.751),
]

# NOW (2024) study, Germany. (table, scenario, use case, year, metric, value, unit, printed page)
SCEN = ["Reference", "Low home/work charging", "High home/work charging",
        "Digital optimisation", "High-power focus"]
UC = ["Customer parking", "Street", "Urban charging hub", "Highway charging hub", "All public"]


def _study_rows():
    rows = []

    def add(table, scenario, values, use_cases, year, metric, unit, page):
        for uc, v in zip(use_cases, values):
            rows.append((table, scenario, uc, year, metric, v, unit, page))

    points_2030 = [(86300, 365800, 22200, 45500, 520000), (109500, 497800, 28500, 45400, 681000),
                   (64600, 258300, 16800, 45700, 386000), (78500, 350600, 19800, 35100, 484000),
                   (65100, 228600, 44600, 46100, 384000)]
    power_2030 = [(1700, 6600, 3200, 7300, 18900), (2200, 9000, 4100, 7300, 22600),
                  (1300, 4600, 2400, 7400, 15700), (1600, 6300, 2900, 5600, 16400),
                  (1400, 4100, 6300, 7400, 19300)]
    kwh_day_2030 = [(45, 45, 350, 349), (45, 43, 343, 345), (46, 46, 358, 349),
                    (49, 47, 393, 452), (48, 47, 354, 344)]
    points_2035 = [(142000, 578700, 29700, 74400, 825000), (182700, 805800, 38100, 73900, 1100000),
                   (104400, 378900, 22400, 76200, 582000), (122800, 535900, 24400, 50700, 734000),
                   (111600, 365300, 63100, 76400, 616000)]
    for s, p, w, e, p35 in zip(SCEN, points_2030, power_2030, kwh_day_2030, points_2035):
        add("Table 04", s, p, UC, 2030, "public charging points needed", "points", 42)
        add("Table 05", s, w, UC, 2030, "installed public charging power needed", "MW", 45)
        add("Table 07", s, e, UC[:4], 2030, "energy per point and day", "kWh/day", 48)
        add("Table 10", s, p35, UC, 2035, "public charging points needed", "points", 51)
    add("Table 11", "Reference", (48, 51, 427, 380), UC[:4], 2035, "energy per point and day", "kWh/day", 53)
    add("Table 12", "Reference", (2800, 10400, 4300, 12000), UC[:4], 2035,
        "installed public charging power needed", "MW", 53)
    # Share of all charged energy by place, 2030 (Table 06, page 47)
    places = ["Home", "Work", "Customer parking", "Street", "Urban charging hub",
              "Highway charging hub", "All public"]
    shares = [(45.0, 12.7, 3.7, 15.8, 7.5, 15.3, 42.3), (37.9, 12.2, 4.7, 20.7, 9.4, 15.1, 50.0),
              (51.9, 12.5, 2.9, 11.5, 5.8, 15.4, 35.6), (45.0, 12.7, 3.7, 15.8, 7.5, 15.3, 42.3),
              (44.3, 12.7, 2.9, 10.1, 15.0, 15.1, 43.1)]
    for s, v in zip(SCEN, shares):
        add("Table 06", s, v, places, 2030, "share of all charged energy", "%", 47)
    # Share of electric cars with charging access at home / at work (Appendix A2, page 83)
    years = [2025, 2026, 2027, 2028, 2029, 2030, 2035]
    home = [(68.0, 62.5, 73.0), (66.0, 59.5, 72.5), (64.5, 56.5, 72.0), (62.5, 54.0, 71.5),
            (61.5, 52.0, 71.0), (60.0, 50.0, 70.0), (55.0, 45.0, 65.0)]
    work = [(34.5, 32.5, 37.0), (36.0, 33.0, 39.0), (37.5, 34.0, 41.5), (39.0, 34.5, 44.0),
            (41.0, 35.5, 46.0), (42.5, 36.0, 48.5), (50.0, 40.0, 60.0)]
    for y, h, w in zip(years, home, work):
        for s, hv, wv in zip(SCEN[:3], h, w):
            rows.append(("Appendix A2", s, "Home", y, "share of electric cars with own charging access", hv, "%", 83))
            rows.append(("Appendix A2", s, "Work", y, "share of electric cars with own charging access", wv, "%", 83))
    # Charging power per use case, scenarios 1-4 (Table 03, page 28)
    for uc, mean, simult, reduced in [("Customer parking", 26, 0.8, 20), ("Street", 23, 0.8, 18),
                                      ("Urban charging hub", 241, 0.6, 145),
                                      ("Highway charging hub", 265, 0.6, 161)]:
        rows.append(("Table 03", "Scenarios 1-4", uc, 2030, "mean charging power per point", mean, "kW", 28))
        rows.append(("Table 03", "Scenarios 1-4", uc, 2030, "simultaneity factor", simult, "factor", 28))
        rows.append(("Table 03", "Scenarios 1-4", uc, 2030, "reduced mean charging power", reduced, "kW", 28))
    # Fleet and totals (pages 23, 47, 51-53)
    rows += [
        ("Text p. 23", "Reference", "Fleet", 2030, "electric cars (battery 13.4 M, plug-in hybrid 3.2 M)", 17.0, "million", 23),
        ("Text p. 51", "Reference", "Fleet", 2035, "electric cars (over 90 % battery electric)", 28.0, "million", 51),
        ("Text p. 47", "Reference", "All charging", 2030, "energy charged into electric cars", 37.8, "TWh/year", 47),
        ("Text p. 47", "Reference", "All public", 2030, "energy charged at public points", 16.0, "TWh/year", 47),
        ("Text p. 47", "Reference", "All public", 2030, "public energy per electric car", 80, "kWh/month", 47),
        ("Text p. 47", "Reference", "All public", 2030, "average energy per public point", 84, "kWh/day", 47),
        ("Text p. 33", "All", "All public", 2030, "sizing rule: quantile of simultaneously occupied points over 15-minute windows", 99, "%", 33),
    ]
    return pd.DataFrame(rows, columns=["source", "scenario", "use_case", "year", "metric",
                                       "value", "unit", "printed_page"])


def _kreis_codes():
    with open(KREISE, encoding="utf-8") as f:
        feats = json.load(f)["features"]
    kreise = sorted((ft["properties"]["AGS"], ft["properties"]["GEN"], ft["properties"]["BEZ"]) for ft in feats)
    if len(kreise) != 44:
        raise ValueError(f"expected 44 Kreise in {KREISE}, found {len(kreise)}")
    return {FIRST_KREIS_REGION_ID + i: k for i, k in enumerate(kreise)}


def load_raw():
    if not RAW_CSV.exists():
        raise FileNotFoundError(f"{RAW_CSV} is missing; it is collected by hand from the dashboard")
    df = pd.read_csv(RAW_CSV, sep=";")
    codes = _kreis_codes()
    df["ars"] = df["region_id"].map(lambda r: "08" if r == BW_REGION_ID else codes[r][0])
    df["kreis"] = df["region_id"].map(lambda r: "Baden-Württemberg" if r == BW_REGION_ID else codes[r][1])
    df["kreis_type"] = df["region_id"].map(lambda r: "Land" if r == BW_REGION_ID else codes[r][2])
    # The page name must contain the official name, otherwise the region id order is wrong.
    bad = df[(df.region_id != BW_REGION_ID)
             & ~df.apply(lambda r: r.kreis.split(" (")[0].split(" im ")[0] in r["name"], axis=1)]
    if len(bad):
        raise ValueError(f"region id order does not match Kreis codes: {bad[['region_id', 'name', 'kreis']]}")
    if df.isna().any().any():
        raise ValueError("raw table has missing values")
    return df


def add_factors(df):
    for y in range(2022, BASE_YEAR + 1):
        df[f"points_total_{y}"] = sum(df[f"points_{t}_{y}"] for t in POINT_TYPES)
    first, last = GROWTH_YEARS[0] - 1, GROWTH_YEARS[-1]
    df["points_added_per_year"] = (df[f"points_total_{last}"] - df[f"points_total_{first}"]) / len(GROWTH_YEARS)
    df["kw_per_point_2026"] = df["installed_kw_2026_all_traffic"] / df[f"points_total_{BASE_YEAR}"]
    bw = df.loc[df.region_id == BW_REGION_ID].iloc[0]
    base_demand = df["installed_kw_2026_all_traffic"] + df[f"additional_kw_{BASE_YEAR}"]
    for y in TARGET_YEARS:
        df[f"demand_ratio_{y}"] = (df["installed_kw_2026_all_traffic"] + df[f"additional_kw_{y}"]) / base_demand
        # Main version (optimizer_v1 section 7): each Kreis grows by its own 2023-2025 average.
        df[f"supply_ratio_{y}"] = 1 + df["points_added_per_year"] * (y - BASE_YEAR) / df[f"points_total_{BASE_YEAR}"]
        df[f"factor_{y}"] = df[f"demand_ratio_{y}"] / df[f"supply_ratio_{y}"]
        # Sensitivity: supply ratio of Baden-Württemberg as a whole, applied to every Kreis.
        bw_supply = 1 + bw["points_added_per_year"] * (y - BASE_YEAR) / bw[f"points_total_{BASE_YEAR}"]
        df[f"supply_ratio_state_{y}"] = bw_supply
        df[f"factor_state_supply_{y}"] = df[f"demand_ratio_{y}"] / bw_supply
    return df


def totals_check(df):
    kreise = df[df.region_id != BW_REGION_ID]
    bw = df[df.region_id == BW_REGION_ID].iloc[0]
    cols = ([f"points_total_{y}" for y in range(2022, BASE_YEAR + 1)]
            + ["installed_kw_2026_all_traffic", "installed_kw_2026_local_traffic"]
            + [f"additional_kw_{y}" for y in (2026, 2027, 2028, 2029, 2030, 2035)]
            + ["stock_BEV_2024", "registrations_BEV_2025"])
    out = pd.DataFrame({"column": cols,
                        "sum_of_44_kreise": [kreise[c].sum() for c in cols],
                        "baden_wuerttemberg_page": [bw[c] for c in cols]})
    out["kreise_divided_by_state"] = out.sum_of_44_kreise / out.baden_wuerttemberg_page.where(out.baden_wuerttemberg_page != 0)
    return out


README = [
    ("What", "Scenario inputs for 2030 and 2035 in Baden-Württemberg: StandortTOOL dashboard values per Kreis, derived demand factors, and Germany-wide figures from the NOW study."),
    ("Built", "src/build_future_factors.py from data/raw/standorttool_kreise_bw_raw.csv; dashboard values read on 16 Dec 2026."),
    ("Dashboard source", "https://standorttool.de/dashboard?infrastructure=pkw&region=<region_id> (NOW GmbH / Nationale Leitstelle Ladeinfrastruktur). Demand charts use the reference scenario."),
    ("Study source", "NOW GmbH (2024): Ladeinfrastruktur nach 2025/2030: Szenarien für den Markthochlauf, Neuauflage 2024. Germany only, no regional figures."),
    ("Point types", "NLP = normal points up to 22 kW; SLP = fast points over 22 kW and under 150 kW; HPC = high-power points 150 kW and more."),
    ("installed_kw_2026_all_traffic", "Installed public charging power in 2026, local plus long-distance traffic (dashboard holds it constant for all years)."),
    ("installed_kw_2026_local_traffic", "Same, local traffic only (pie chart). This explains the two different state figures (953,750 vs 1,243,344 kW)."),
    ("additional_kw_Y", "Charging power to add on top of today's installed power to cover modelled demand in year Y (kilowatt). 0 means today's power covers it; it does NOT mean demand is zero."),
    ("demand_ratio_Y", "(installed 2026 + additional Y) / (installed 2026 + additional 2026). ASSUMPTION: demand = installed power + additional demand. Where additional demand is 0, surplus power is not shown, so the ratio is a lower bound (Stadtkreis Heilbronn, Hohenlohekreis, Main-Tauber-Kreis, Alb-Donau-Kreis and Ravensburg have 0 in 2030)."),
    ("supply_ratio_Y", "Points in Y / points in 2026, with each Kreis growing linearly by its own average of points added in 2023-2025."),
    ("factor_Y", "USE THIS. demand_ratio_Y / supply_ratio_Y. Multiply a site's charging point-hours by this factor (concept: notes and concepts/optimizer_v1.md section 7)."),
    ("factor_state_supply_Y", "Sensitivity only: same, but supply grows by the state-wide trend (about 5,860 points per year) for every Kreis."),
    ("Caveat 5", "Small Kreise have noisy trends; one-off jumps move them (Emmendingen added about 440 normal points in 2024 alone)."),
    ("Caveat 1", "Points and installed power of the 44 Kreise add up exactly to the state page, but additional demand does not (2026: 30,482 kW summed over Kreise vs 0 on the state page; 2030: 549,897 vs 509,000). The state page apparently nets surplus against shortage across the whole state. Use Kreis values for Kreis factors."),
    ("Caveat 2", "Demand is in kilowatt of power to install, not energy or hours. The share of high-power points is rising, so a points-based supply ratio overstates the factor a little."),
    ("Caveat 3", "2026 points are the dashboard stock in December 2026; the 2026 increase (about 3,300 in the state) is below the 2023-2025 average."),
    ("Caveat 4", "Vehicle stock series end in 2024 (only the first 10 years are readable from the chart text)."),
    ("Study use", "Germany-wide reference, for example: public points needed 520,000 (2030) and 825,000 (2035), energy per point and day 45 kWh street/customer parking, 350 kWh hubs (2030). Use for plausibility checks and sensitivity ranges, not as Kreis inputs."),
]


def save_future_factors():
    df = add_factors(load_raw())
    lead = ["region_id", "ars", "kreis", "kreis_type"]
    derived = ([f"points_total_{y}" for y in range(2022, BASE_YEAR + 1)]
               + ["points_added_per_year", "kw_per_point_2026"]
               + [c for y in TARGET_YEARS for c in (f"demand_ratio_{y}", f"supply_ratio_{y}", f"factor_{y}",
                                                     f"supply_ratio_state_{y}", f"factor_state_supply_{y}")])
    raw_cols = [c for c in df.columns if c not in lead + derived + ["name"]]
    table = df[lead + derived + raw_cols].sort_values("ars")
    util = pd.DataFrame(DASHBOARD_UTILISATION_BW, columns=["point_type", "observed_points",
                                                           "sessions_per_point_day", "charging_hours_per_point_day"])
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with pd.ExcelWriter(OUT, engine="openpyxl") as xl:
        pd.DataFrame(README, columns=["item", "description"]).to_excel(xl, sheet_name="README", index=False)
        table.to_excel(xl, sheet_name="kreise", index=False)
        totals_check(df).to_excel(xl, sheet_name="totals_check", index=False)
        _study_rows().to_excel(xl, sheet_name="now_study_germany", index=False)
        util.to_excel(xl, sheet_name="utilisation_bw_2026", index=False)
        for ws in xl.book.worksheets:
            ws.freeze_panes = "B2"
            for col in ws.columns:
                ws.column_dimensions[col[0].column_letter].width = min(60, max(10, len(str(col[0].value)) + 2))
    print(f"wrote {OUT}")
    return table


if __name__ == "__main__":
    save_future_factors()
