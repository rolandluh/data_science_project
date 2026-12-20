# Cost and revenue parameters for public charging points

Checked against the sources on 14 Dec 2026.

- Format: **default value (low–high)**. "Net" = without 19% VAT.
- **E1, E2, …** = evidence number. The file **charging-cost-evidence.pdf** shows each one with the source page and the number highlighted in yellow.
- Status: **✅ sourced** = the number is in the source. **🔢 calculated** = worked out from sourced numbers (formula shown). **✋ own assumption** = our own choice, **no source**. **❌ not checkable** = source no longer available.

## 1. Main table

| Parameter | AC (11 kW, 2-point site) | DC (150 kW) | Unit | Where the numbers come from | Evidence | Status |
|---|---|---|---|---|---|---|
| **Per-site cost: grid connection + civil works** | **3,000** (1,000–5,000) | **2-point site: 35,000** (8,500–70,000)<br>**10-point hub: 200,000** (100,000–200,000) | € per site | **AC low 1,000:** Agora, Table 1, row "Netzanschlusskosten", column AC 11 kW (2 points per site).<br>**AC high 5,000:** Deloitte, Tab. 2, column "Normalladesäule": Netzanschluss ca. €2,000 + Baukosten €1,500–3,000 = €3,500–5,000.<br>**AC default 3,000:** middle of the range.<br>**DC 2-point:** Deloitte, Tab. 2, column "Schnellladesäule": Netzanschluss €5,000–15,000 + Baukosten €3,500–20,000 = €8,500–35,000 per column. Two separate columns: up to €70,000.<br>**DC 10-point:** Agora, Table 1, row "Netzanschlusskosten": €100,000 (10 × 50 kW), €200,000 (10 × 150 kW), €400,000 (10 × 350 kW). A medium-voltage connection incl. building cost contribution costs €150,000–200,000 (E4). | E1, E2, E4 | AC range ✅ / default ✋<br>DC 2-point 🔢 + ✋<br>DC 10-point ✅ |
| **Per-point cost: hardware + installation** | **4,000** (1,500–6,500) | **60,000** (30,000–150,000) | € per point | **AC default 4,000:** Agora, Table 1, row "Ladeinfrastruktur pro Ladepunkt … und Installation": €4,000 (11 kW).<br>**AC low 1,500:** Deloitte, Tab. 2, "Normalladesäule": hardware €2,500 + approval/planning €500 = €3,000 per column, ÷ 2 points = €1,500 per point.<br>**AC high 6,500:** NRW municipal guide (07/2022), p. 13: AC normal charging columns cost €4,000–13,000 depending on model and manufacturer (hardware only), ÷ 2 points = €2,000–6,500 per point. The same page gives a real example: building one complete AC column cost €16,600 gross on average (Energieversorgung Leverkusen).<br>**DC:** Agora, same row: €30,000 (50 kW), €60,000 (150 kW), €150,000 (350 kW), incl. power unit and installation. NRW guide p. 13 for comparison: DC columns from about €12,000 (25 kW) to over €80,000 (320 kW), hardware only. | E1, E2, E27 | AC 4,000 ✅, 1,500 🔢, 6,500 🔢 from ✅<br>DC ✅ |
| **Annual running costs (without electricity)** | **250** (76–400) | **600** (118–2,000) | € per point per year | **Default:** NPM (2020), quoted in the header text of Agora Table 1: €250 (up to 22 kW), €600 (50–350 kW).<br>**Low:** Hecht et al., Table 1, row "OpEx in €/a": €76.3 (4–12 kW), €117.6 (≥ 200 kW). The caption calls OpEx "quite optimistic".<br>**High:** Deloitte, Tab. 2, row "OPEX p.a.": ca. €800 per AC column (÷ 2 = €400 per point), ca. €2,000 per DC column. | E1, E5, E2 | ✅ (AC 400 🔢) |
| **Lifetime** | **8** (8–10) | **8** (8–10) | years | **8:** Hecht et al., Table 1, row "Lifetime in years".<br>**10:** our own assumption. **No source.** | E5 | 8 ✅<br>10 ✋ |
| **Discount rate (real)** | **4%** (4–8%) | **4%** (4–8%) | per year | **4%:** Hecht et al., Table 1, row "Real interest rate". The caption calls it "quite optimistic".<br>**8%:** our own assumption, as a more careful value. **No source.** | E5 | 4% ✅<br>8% ✋ |
| **Delivered power while a car is plugged in** | **3** (2.9–5.4) | **40** (15–46) | kW | **AC 2.9:** Hecht p. 9: median 11 kW event = 11.75 kWh in 4 h → 11.75 ÷ 4 = 2.9 kW.<br>**AC 5.4:** Hecht p. 3: fewer than half of the 22 kW events reach 10.7 kWh in 2 h → 10.7 ÷ 2 = 5.4 kW (upper limit).<br>**DC 46:** Hecht p. 9: above 200 kW, median 46 kWh after 1 h.<br>**DC 15:** Hecht p. 3: realised energy is 30–60% of rated power → 50 kW × 30% = 15 kW.<br>**AC 3 and DC 40:** chosen within these ranges. | E6, E7, E8 | ranges 🔢 from ✅<br>defaults ✋ |
| **Price the driver pays per kWh (ad hoc)** | **45.4 net** (43.7–45.4)<br>= 54 gross | **62.2 net** (51.3–62.2)<br>= 74 gross | ct/kWh | **Default:** mobiflip (Ladechef index), 1 Nov 2026, typical price without a contract: AC €0.54, DC €0.74 per kWh (gross).<br>**Low:** Lichtblick Ladesäulencheck 2026: AC average 52 ct, fast charging 61 ct (tariffs without a monthly fee).<br>Net = gross ÷ 1.19: 54 ÷ 1.19 = 45.4; 74 ÷ 1.19 = 62.2; 52 ÷ 1.19 = 43.7; 61 ÷ 1.19 = 51.3. | E11, E12 | ✅ + 🔢 |
| **Energy cost per kWh (procurement, grid fees, levies, electricity tax; without VAT)** | **27** (20–31) | **19.9** (19.9–27) | ct/kWh | **AC default 27:** Bundesnetzagentur, Monitoringbericht 2026: commercial customer (50 MWh per year), 1 Apr 2026 = 26.99 ct/kWh.<br>**AC low 20:** Hecht p. 7: "~20 €ct/kWh", taken from the BNetzA Monitoringbericht 2021 (old).<br>**AC high 31:** BDEW household price 2026 = 37.3 ct incl. VAT → 37.3 ÷ 1.19 = 31.3 ct.<br>**DC default 19.9:** BDEW industry 2026 = 17.9 ct (incl. the **reduced** electricity tax of 0.05 ct). A CPO pays the **standard** tax of 2.05 ct, so add 2.05 − 0.05 = 2.0 → 19.9 ct.<br>**DC note:** BDEW's latest quarter (10/26) = 21.2 ct → 23.2 ct.<br>**DC high 27:** a small 2-point site uses less than BDEW's minimum of 160,000 kWh per year, so it may pay the commercial price instead. | E14, E9, E10, E15–E20 | ✅ + 🔢<br>(BNetzA: VAT status not stated in the press release) |
| **Subsidies** | **0** | **0** | € | Bundestag WD 5 (14 Oct 2026): all federal programmes for public AC points are closed (p. 4, footnote 2). Old rates: 2017–2020 max 60% / €3,000 per point (p. 5); 2021–2024 max 80% / €4,000 (p. 5); 2021–2025 max 60% / €2,500 (p. 6). The new federal call (05/2026) is for e-truck DC chargers only, and AC is **not eligible** (PtJ, p. 2). | E21–E24 | federal ✅<br>state (e.g. BW) not checked |
| **Greenhouse-gas quota (THG-Quote) revenue** | not included | not included | € per kWh | Hecht et al. also leave it out (caption of Table 1). | E5 | not researched |

## 2. Own assumptions (no source behind them)

These values are **our choice**. Present them as assumptions, not as sourced facts:

| Value | What it is | Why |
|---|---|---|
| Lifetime **10 years** | upper end of the range | sensitivity check; Hecht only uses 8 |
| Discount rate **8%** | upper end of the range | Hecht calls 4% "quite optimistic", but gives no higher value |
| AC per-site **3,000 €** | default | middle of Agora (1,000) and Deloitte (5,000) |
| DC 2-point per-site **35,000 €** | default | top of the Deloitte range for one column |
| AC delivered power **3 kW**, DC **40 kW** | defaults | chosen within the ranges from Hecht |

## 3. Calculations

- Net price = gross ÷ 1.19
- DC energy cost = 17.9 + (2.05 − 0.05) = **19.9 ct/kWh**
- Deloitte per point = per column ÷ 2 (one column = 2 charging points)
- Annuity factor (8 years, 4%) = 0.04 ÷ (1 − 1.04^−8) = **0.1485**
- Cost per point per year = (per-site cost + points × per-point cost) × 0.1485 ÷ points + running costs
- kWh needed per year = cost per point per year ÷ (price − energy cost)
- Occupancy = (kWh needed ÷ delivered power) ÷ 8,760 h

## 4. Check: break-even occupancy per point (new defaults)

| Case | Cost per point per year | kWh needed per year | Hours per day | Occupancy |
|---|---|---|---|---|
| AC, 2-point site, 3 kW | €1,067 | 5,798 | 5.3 h | **22%** |
| AC, 2-point site, 5.4 kW | €1,067 | 5,798 | 2.9 h | **12%** |
| DC, 2-point site, 40 kW | €12,111 | 28,631 | 2.0 h | **8%** |
| DC, 10-point hub, 40 kW | €12,482 | 29,509 | 2.0 h | **8%** |

The old defaults gave AC 33% (8.0 h per day), or 18% at 5.4 kW, and DC 12% (2.9 h per day). I recalculated these and the old maths was correct for the old values.

## 5. What changed compared with the old table

1. **AC energy cost: 30 → 27 ct/kWh.** The old 29–36 ct came from the "Alter Vertrag" (old contract) column of the preisvergleich.de article. Those are crisis-era contracts. I replaced them with the official Bundesnetzagentur commercial price.
2. **Charging price: ACE → mobiflip.** The ACE page no longer shows 52.3 / 70.5 / 74.8 ct. It now only gives ranges (AC 40–60 ct, DC 50–80 ct).
3. **DC per-site cost:** split into 2-point (Deloitte) and 10-point (Agora). The old 100,000 was a 10 × 50 kW hub.
4. **AC per-point cost: 5,750 → 4,000.** The 5,750 came only from the Baden-Baden PDF, which now returns 404.
5. **Running costs:** Deloitte added as the upper end.
6. **Lifetime 10 years and discount rate 8%** are now clearly marked as own assumptions.

## 6. Notes

- **Small DC sites:** a 2-point 150 kW site (300 kW) is close to the limit of a low-voltage connection, so it may need a transformer. Then the cost moves towards the hub values.
- **Building cost contributions (dvlp.energy, 6 Feb 2026):** the page gives Westfalen Weser Netz €125/kW, Überlandwerke Mittelbaden €136/kW, Stadtwerke Pirmasens €154/kW and Netze BW +€87/kW, but **does not say which voltage level** these are for (its maps show medium voltage). The old note's "€130–190/kW" and "Stuttgart Netze: no charge for the first 30 kW" are **not on that page**.
- **The price is an upper bound:** with a mobility-provider contract, the CPO gets a negotiated roaming fee instead of the ad-hoc price (amount not found).
- **Agora** values are a 2030 projection in 2021 prices. Today's hardware is probably more expensive.
- **Occupancy percentiles** in the old notes (AC 90th percentile 30.8%, DC median 9.5%, 75th percentile 14.9%) are **not in the text** of the Hecht paper (arXiv version). Check them in its Figure 9 or the iScience version before using them.
- **Result:** AC still needs 22% occupancy, which is high, so many AC sites will fail. DC needs about 8%. This matches Hecht et al.: most charging points don't cover their costs, and slow AC points do worst.

## 7. Sources

| # | Source | Date | Checked |
|---|---|---|---|
| 1 | Agora Verkehrswende: Abschätzung der Kosten je Leistungsklasse der Ladepunkte beim erwarteten Ausbaustand 2030, Tabelle 1 (2021 prices). https://agora-verkehrswende.de/fileadmin/Projekte/2022/Ladeinfrastruktur/Tab_1/74_Ladeinfrastruktur_Tab-1.pdf | 02/2022 | ✅ |
| 2 | Deloitte: Ladeinfrastruktur als Geschäftsmodell. https://www.deloitte.com/content/dam/Deloitte/de/Documents/energy-resources/Deloitte-Ladeinfrastruktur-als-Geschaeftsmodell.pdf | 02/2023 | ✅ (values per column) |
| 3 | elektroauto-news.net: Wie Batteriespeicher Schnellladen wirtschaftlicher machen (quotes a battery-storage vendor). https://www.elektroauto-news.net/news/batteriespeicher-schnellladen-wirtschaftlicher | 14 Nov 2025 | ✅ |
| 4 | Stadtwerke Baden-Baden: Leitfaden zum Aufbau von Ladeinfrastruktur (PDF returns 404). | undated | ❌ |
| 5 | Hecht, Figgener, Sauer (2022): Analysis of EV charging station usage and profitability in Germany. iScience 25(12), 105634. https://doi.org/10.1016/j.isci.2022.105634 — page numbers here refer to the arXiv PDF: https://arxiv.org/pdf/2206.09582 | 2022 | ✅ |
| 6 | ACE: Ladepreise. https://www.ace.de/elektromobilitaet/laden-wallbox/ladepreise/ | 8 Dec 2026 | no longer used |
| 7 | mobiflip: Neuer Ladepreis-Index deckt große Unterschiede beim Schnellladen auf. https://www.mobiflip.de/?p=494156 | 7 Nov 2026 | ✅ |
| 8 | Lichtblick Ladesäulencheck 2026, via elektroauto-news.net. https://www.elektroauto-news.net/news/ladesaeulencheck-2026-ladestrom-preise-lichtblick | 1 Dec 2026 | ✅ |
| 9 | BDEW: Strompreisanalyse Oktober 2026. https://www.bdew.de/media/documents/BDEW_Strompreisanalyse_102026_1.pdf | Oct 2026 | ✅ |
| 10 | Vattenfall: Industriestrompreis 2026. https://www.vattenfall.de/geschaeftskunden/ves/magazin/energie/industriestrompreis | 2026 | ✅ |
| 11 | strom.preisvergleich.de: Industrie- und Gewerbestrom 2026. https://strom.preisvergleich.de/news/41407/industrie-gewerbestrom-2026/ | 21 May 2026 | no longer used |
| 12 | Wissenschaftliche Dienste des Bundestages: WD 5-30000-0015-0013, Förderung von öffentlichen AC-Ladepunkten. https://www.bundestag.de/resource/blob/1225210/WD-5-0015-0013_ac-ladepunkte.pdf | 14 Oct 2026 | ✅ |
| 13 | dvlp.energy: Baukostenzuschüsse 2026: Veränderungen im Überblick. https://www.dvlp.energy/en/blog/baukostenzuschusse-2026-veranderungen-im-uberblick | 6 Feb 2026 | partly |
| 14 | Bundesnetzagentur: Monitoringbericht 2026, press release. https://www.bundesnetzagentur.de/SharedDocs/Pressemitteilungen/DE/2026/20261125_Monitoringbericht.html | 25 Nov 2026 | ✅ |
| 15 | Projektträger Jülich: Förderaufruf öffentlich zugängliche Ladeinfrastruktur für schwere Nutzfahrzeuge (05/2026). https://www.ptj.de/lw_resource/datapool/systemfiles/cbox/24556/live/lw_bekdoc/foerderaufruf_oelis_2026-05.pdf | May 2026 | ✅ |
