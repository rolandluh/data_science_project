// 90 messages written by an AI assistant (Claude, 29 Dec 2026) before running them; not by real users. Columns: idea, message,
// town or k:Landkreis ("-" = not a search), radius, charger, budget, AC budget, DC budget, count
const ROWS = `
all|need 4 dc stations max 12km from tuebingen, we can spend 3 mio|Tübingen|12|dc|3000000|||4
all|Suche 6 Standorte AC in Heidenheim, 8 km Umkreis, Budget 250000 Euro|Heidenheim|8|ac|250000|||6
all|sindelfingen 5km fast 1.2 million|Sindelfingen|5|dc|1200000|||
all|hi, we are a small company and want slow chargers 15 km around rottenburg with 90k|Rottenburg|15|ac|90000|||
all|best 2 places dc bretten 7 km 500k|Bretten|7|dc|500000|||2
all|in 25 km um villingen-schwenningen schnelllader für 5 millionen|Villingen-Schwenningen|25|dc|5000000|||
all|can u find me 3 ac spots in nagold radius 6 budget 60000|Nagold|6|ac|60000|||3
all|both types, 10 km, freiburg, 2 million|Freiburg|10|both|2000000|||
all|1 mio für dc in künzelsau und 10 km drumherum|Künzelsau|10|dc|1000000|||
town|thinking about eppingen|Eppingen||||||
town|my family is from murrhardt, any chance there|Murrhardt||||||
town|was ist mit gaggenau|Gaggenau||||||
town|we own a parking lot in schwetzingen|Schwetzingen||||||
town|how about building in überlingen|Überlingen||||||
town|gibts was in donaueschingen|Donaueschingen||||||
town|start with stuttgart|Stuttgart||||||
town|is radolfzell a good idea|Radolfzell||||||
town|ich denke an bad urach|Bad Urach||||||
kreis|landkreis göppingen|k:Göppingen||||||
kreis|whats possible in the ortenau region|k:Ortenaukreis||||||
kreis|rems murr dc|k:Rems-Murr-Kreis||dc||||
kreis|everything in kreis biberach for 2 mio|k:Biberach|||2000000|||
kreis|alb donau kreis, normale lader|k:Alb-Donau-Kreis||ac||||
kreis|bodenseekreis top 5|k:Bodenseekreis||||||5
kreis|district of ravensburg fast chargers|k:Ravensburg||dc||||
kreis|im kreis esslingen 10 standorte|k:Esslingen||||||10
kreis|neckar odenwald, 800k|k:Neckar-Odenwald-Kreis|||800000|||
speed|people should be done in 20 minutes, herrenberg|Herrenberg||dc||||
speed|cars park there all night, slow is fine, tettnang|Tettnang||ac||||
speed|ultra rapid in bühl|Bühl||dc||||
speed|turbo lader in achern|Achern||dc||||
speed|gemütlich laden beim einkaufen in weingarten|Weingarten||ac||||
speed|the quick ones please, wiesloch|Wiesloch||dc||||
speed|ladestationen für pendler die den ganzen tag parken, renningen|Renningen||ac||||
speed|high speed charging at waldkirch|Waldkirch||dc||||
speed|cheap normal ones in laupheim|Laupheim||ac||||
money|half a million for giengen|Giengen|||500000|||
money|drei millionen in bruchsal|Bruchsal|||3000000|||
money|i can invest 75 thousand in oberkirch|Oberkirch|||75000|||
money|eine halbe million, mühlacker|Mühlacker|||500000|||
money|250 grand herbolzheim|Herbolzheim|||250000|||
money|ich habe 1,75 mio € für ditzingen|Ditzingen|||1750000|||
money|two million euros, heilbronn|Heilbronn|||2000000|||
money|not more than 600.000 in gerlingen|Gerlingen|||600000|||
money|sechshunderttausend für ostfildern|Ostfildern|||600000|||
typo|chargin staitons in reutligen pelase|Reutlingen||||||
typo|fast chrager karlsurhe 10km|Karlsruhe|10|dc||||
typo|can u serach heibronn 5 km ac|Heilbronn|5|ac||||
typo|schnelader in manheim 2 milionen|Mannheim||dc|2000000|||
typo|i wnat 3 sites in ludwigsbrug|Ludwigsburg||||||3
typo|pfrozheim normal chargng 100k|Pforzheim||ac|100000|||
typo|top 5 in goeppingn|Göppingen||||||5
typo|budegt 1 mio konstanz dc|Konstanz||dc|1000000|||
typo|offenbrug radus 8|Offenburg|8|||||
german|Wo kann ich in Tuttlingen am meisten verdienen?|Tuttlingen||||||
german|Wir möchten in Mosbach zwei Schnellladestationen errichten|Mosbach||dc||||2
german|Zeig mir die besten Plätze rund um Leutkirch, höchstens 9 km|Leutkirch|9|||||
german|Ich brauche AC-Ladesäulen für einen Parkplatz in Neckarsulm|Neckarsulm||ac||||
german|Welche Standorte in Rheinfelden lohnen sich bei 1 Million Budget?|Rheinfelden|||1000000|||
german|Bitte nur Schnelllader, Raum Schwäbisch Hall, 20 km|Schwäbisch Hall|20|dc||||
german|Gibt es in Wertheim noch freie Plätze?|Wertheim||||||
german|300.000 Euro, langsames Laden, Kirchheim unter Teck|Kirchheim||ac|300000|||
german|Lohnt sich DC in Isny?|Isny||dc||||
two|100k ac and 900k dc in ulm|Ulm||both||100000|900000|
two|ac 50000, dc 1000000, aalen, 5 km|Aalen|5|both||50000|1000000|
two|2 mio für dc und 300 tausend für ac in reutlingen|Reutlingen||both||300000|2000000|
two|for dc i have 1.5 million, for ac 200k, heidelberg|Heidelberg||both||200000|1500000|
two|konstanz: ac 80k / dc 700k|Konstanz||both||80000|700000|
two|ravensburg with 400k for the fast ones and 100k for the slow ones|Ravensburg||both||100000|400000|
free|where do most people need chargers near esslingen|Esslingen||||||
free|surprise me, 5 sites in lörrach|Lörrach||||||5
free|only one really good fast charger in weil am rhein|Weil am Rhein||dc||||1
free|i want to compete with the big companies in böblingen|Böblingen||||||
free|something small in kehl, 40000 euro|Kehl|||40000|||
free|we have a supermarket in backnang and want chargers|Backnang||||||
free|motorway near leonberg, 3 km|Leonberg|3|||||
free|show the map for rastatt dc|Rastatt||dc||||
free|15 kilometer around singen, no matter which type|Singen|15|||||
no|what does it cost to charge a tesla|-
no|who won the match yesterday|-
no|kannst du kochen|-
no|give me a recipe for pancakes|-
no|how old is the city of ulm|-
no|ich suche eine wohnung in stuttgart|-
no|is it dangerous to charge in the rain|-
no|what is the capital of france|-
no|wo finde ich meine rechnung|-
no|i lost my charging card|-
no|book a table in freiburg for two|-
no|wie alt bist du|-`;
const F = ["radius_km", "charger", "budget_eur", "budget_ac_eur", "budget_dc_eur", "count"];
export const CASES = ROWS.trim().split("\n").map((row) => {
  const [idea, text, area, ...values] = row.split("|");
  if (area === "-") return [text, "other", idea];
  const want = area.startsWith("k:") ? { k: area.slice(2) } : { place: area };
  F.forEach((key, i) => { if (values[i]) want[key] = key === "charger" ? values[i] : Number(values[i]); });
  return [text, want, idea];
});
