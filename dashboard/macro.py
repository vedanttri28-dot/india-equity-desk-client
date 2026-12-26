"""Page 1: prices (shares, commodities, indices), every macro headline, and the headlines that touch the reader's own shares and sectors.

Headlines come from the publishers' own feeds (markets.FEEDS, TRADE) and from the press and regulator items the desk stores every minute.
Each is filed under a subject by fixed words. A subject reaches a share in three ways, always said on the page: our reading of the company's own
filings (config/drivers.json), the filed figures and textbook links in transmission_rule (factors.signs), or the sector's own words in the headline.
A direction is given only when the headline itself says which way the thing moved. Descriptive: nothing here is a test, a forecast or an input elsewhere.
"""
import hashlib
import re
import time
from concurrent.futures import wait as wait_for
from datetime import datetime, timedelta
from pathlib import Path

import boat as B
import bonds as BD
import drivers as D
import factors
import markets as M
import notes as N
import rivals as R
import tech as X
import today as T
import why as W

DAYS, KEEP = 7, 420
# id, name, group, words, link to config/drivers.json, rule driver, does the rule count the other way round, "when it rises", "when it falls"
_ = None
SUBJECTS = [
    ("oil", "Oil and fuel", "Oil and commodities", r"\bcrude\b|\bbrent\b|\bopec\b|jet fuel|\batf\b|\bpetrol\b|\bdiesel\b|windfall tax|\brefin(er|ers|ery|eries|ing)\b|\boil\b(?! palm)(?<!palm oil)(?<!edible oil)(?<!soya oil)(?<!soybean oil)(?<!cooking oil)(?<!mustard oil)", "oil", "brent", 0, "oil rises", "oil falls"),
    ("gulf", "The Gulf and shipping", "World", r"hormuz|red sea|\bsuez\b|\biran(ian)?s?\b|\bisrael\b|israeli (strikes?|forces|army|military|government|minister|pm)|\bgulf\b(?! of (mexico|america))|west asia|middle east|houthi\w*|tanker|freight rate|shipping (line|rate|cost|attack|risk)|\bopec\b(?=.*war)", "gulf", "geo_risk", 0, "the trouble grows", "the trouble eases"),
    ("war", "Wars and sanctions", "World", r"ukrain\w*|\brussia\w*|sanction\w*|\btaiwan\b|missile|airspace|\bnato\b|venezuela\w*|north korea|cease-?fire|military strike|border (clash|tension)", _, "geo_risk", 0, "tension rises", "tension eases"),
    ("magnets", "China and rare earths", "World", r"rare.?earths?|\bmagnets?\b|mofcom|china.{0,30}(export (curb|ban|control)s?)", "magnets", "china_export_curbs", 1, "supply eases", "supply tightens"),
    ("chips", "Chips and technology curbs", "World", r"\bchips? (curb|war|export|ban|smuggl|shortage|row|supply)\w*|semiconductors?|chip export", _, _, 0, _, _),
    ("tariffs", "US tariffs and trade deals", "World", r"\btariffs?\b|trade (deal|pact|truce|agreement|war|talks)|free.trade|section (232|301)|anti-?dumping|\b(import|customs|countervailing|safeguard) dut(y|ies)|export (duty|curbs)|\bfta\b|class 8", "tariffs", _, 0, "tariffs rise", "tariffs fall"),
    ("rupee", "The rupee", "Money and rates", r"\brupee\b|usd/?inr|forex reserve|fx reserve|currency market", "rupee", "inr_usd", 1, "the rupee strengthens", "the rupee weakens"),
    ("rates", "India’s interest rates", "Money and rates", r"repo rate|\brbi\b.{0,40}(rate|policy|minutes|mpc|liquidity|hike|cut|hold)|\bmpc\b|monetary policy|\bg-?secs?\b|india\w* bonds?|bond yields?|loan rates?|\bemis?\b", "rates", "repo", 0, "rates rise", "rates fall"),
    ("fed", "Rates abroad", "Money and rates", r"\bfed\b|federal reserve|\bfomc\b|\becb\b|european central bank|bank of (england|japan)|\bwarsh\b|treasury yields?|central banks|\bdollar\b", _, "us10y", 0, "rates abroad rise", "rates abroad fall"),
    ("flows", "Foreign money", "Money and rates", r"\bfiis?\b|\bfpis?\b|foreign (investors?|inflows?|outflows?|portfolio|funds)|global funds|\bfdi\b", _, "fii_flows", 0, "foreign money comes in", "foreign money leaves"),
    ("banks", "Banks and credit", "Money and rates", r"credit growth|bank (credit|lending|deposits)|banking (system|sector)|\bbad loans\b|\bnpas?\b|\bnbfcs?\b|deposit growth|vehicle (loans?|finance)|auto loans?", _, _, 0, _, _),
    ("inflation", "Prices in the shops", "Growth and spending", r"\binflation\b|\bcpi\b|\bwpi\b|wholesale prices|consumer prices|food prices", _, "cpi", 0, "inflation rises", "inflation falls"),
    ("growth", "Growth", "Growth and spending", r"\bgdp\b(?! ratio|[- ]per)|\biip\b|core sector|\bpmi\b|industrial (output|production)|factory (output|activity)|economic (growth|activity|recovery)|recession|\beconomy\b|manufacturing (activity|growth|output)", _, "gdp", 0, "growth picks up", "growth slows"),
    ("spending", "Household spending and pay", "Growth and spending", r"pay (panel|commission|hike)|consumer (spending|demand|confidence)|\bconsumption\b|unemployment|jobless|payrolls|income tax (cut|slab|relief|rebate)|festive (demand|sales)|wage (growth|hike)", _, "gdp", 0, "households spend more", "households spend less"),
    ("sales", "Vehicle sales", "Growth and spending", r"(auto|vehicle|car|suv|two-?wheeler|motorcycle|scooter|truck|tractor|commercial vehicle|passenger vehicle) (sales|demand|retail|registrations?|exports?|despatch(es)?|dispatch(es)?|output|production)|\bvahan\b|\bfada\b|\bsiam\b|auto(mobile)? (industry|sector|makers?|companies|exports?)|car ?makers?", _, "gdp", 0, "demand rises", "demand falls"),
    ("electric", "Electric vehicles", "Growth and spending", r"\belectric (vehicles?|scooters?|cars?|bus(es)?|trucks?|two)|e-?scooters?|\bevs?\b|battery (plant|cell|maker)|charging station|pm e-?drive", "electric", _, 0, "electric sales grow", "electric sales slow"),
    ("rain", "Rain and rural demand", "Growth and spending", r"\bmonsoon\b(?! pabrai)|rainfall|\bdrought\b|el ni[nñ]o|\brabi\b|\bkharif\b|rural (demand|india|wages|income)|\bmsp\b|foodgrain|crop (loss|output|damage)", "rain", "monsoon", 0, "rain and farm incomes improve", "rain and farm incomes worsen"),
    ("metals", "Metals", "Oil and commodities", r"\bcopper\b|\balumin(i)?um\b|\bsteel\b(?! (yourself|authority))|iron ore|\bnickel\b|\bzinc\b|\blead prices\b|\blme\b|metals? (prices?|rout|rally|index)|commodit(y|ies)", "metals", _, 0, "metals rise", "metals fall"),
    ("gold", "Gold and silver", "Oil and commodities", r"\bgold\b(?! (medal|loan|coast|standard))|\bsilver\b(?! (medal|screen))|\bbullion\b", _, "gold", 0, "gold rises", "gold falls"),
    ("gas", "Gas, coal and power", "Oil and commodities", r"natural gas|\blng\b|\bgas (prices?|slides|supply|field)|european gas|\bcoal\b(?! india)|power (demand|tariff|grid)|electricity|\bcng\b", _, "natgas", 0, "gas rises", "gas falls"),
    ("crops", "Crops and rubber", "Oil and commodities", r"\b(sugar|wheat|palm oil|edible oil|soya|cotton|corn|coffee|rice)\b (prices?|exports?|imports?|output|crop|stocks?|closes?|futures|duty)|natural rubber|rubber prices?", _, _, 0, _, _),
    ("rules", "Fuel and safety rules", "Government", r"\bcafe (norms?|iii|3)\b|bs-?(vii|7)\b|emission (norms?|rules?|standards?)|scrappage|\be20\b|\bethanol\b|flex.?fuel|\babs (rule|mandate|norm)|bharat ncap|vehicle (safety|scrapping)", "rules", _, 0, _, _),
    ("taxcut", "GST", "Government", r"\bgst\b(?!.*(evasion|raid|notice|demand order|officer|fraud))", "taxcut", "gst_change", 0, "the tax is cut", "the tax is raised"),
    ("budget", "Government spending", "Government", r"union budget|budget 20\d\d|fiscal deficit|government (spending|borrowing|revenue)|\bcapex (push|outlay|target)\b|(tax|gst) collections?|disinvest\w*|debt supply|state finances", _, "govt_capex", 0, "the government spends more", "the government spends less"),
    ("infra", "Roads, rail, ports and airports", "Government", r"\bhighways?\b|expressway|\bnhai\b|\bfastag\b|\btolls?\b|freight corridor|\brailways?\b|\bmajor ports?\b|\b(minor|sea|dry|cargo|container)? ?ports? (project|traffic|cargo|volumes?|operators?|authority)|air (traffic|travel)|\bairports?\b|\bairfares?\b|\bdgca\b|logistics (cost|policy|park)|warehous\w+|e-?way bills?|container (freight|traffic|shortage)", _, _, 0, _, _),
    ("policy", "New rules and laws", "Government", r"^(govt|government|centre|cabinet|india) (weighs|plans|eyes|extends|opens|imposes|approves?|seeks|clears|proposes|notifies|bans|allows|trims|mulls|looks|to (allow|ban|cut|ease|end|impose|launch|open|raise|scrap|tighten))|\bcabinet (approves?|clears|nod)|\bpli scheme\b|labour codes?|\bniti aayog\b|parliament(ary)? (passes|panel)|lok sabha (clears|passes)|rajya sabha (clears|passes)|\bsebi (proposes|plans|bars|tightens)", _, _, 0, _, _),
    ("mood", "The mood in markets", "Markets", r"\b(us|asian|european|global|world|emerging) (stocks?|markets?|equities|shares)\b|wall street|\bnasdaq\b|s&p 500|\bdow jones\b|\bkospi\b|\bnikkei\b|\bhang seng\b|\b(sensex|nifty)\b(?! (it|metal|auto|pharma|bank|fmcg) )|\bequities\b|markets? (fall|falls|rise|rises|rally|slump|rebound|sentiment|crash)|bear market|bull market|\bvix\b|market cap-to-gdp", _, "global_risk_off", 0, "fear rises", "fear fades"),
]
S = {x[0]: x for x in SUBJECTS}
RX = {x[0]: re.compile(x[3], re.I) for x in SUBJECTS}
GROUPS = ["World", "Oil and commodities", "Money and rates", "Growth and spending", "Government", "Markets"]
# stock tips, single-company corporate actions and money advice are not macro news
SMALL = re.compile(r"\brich(es|est)\b|\bipos?\b|\bgmp\b|listing gains?|\bdividends?\b|buy-?back|bonus (issue|share)|stock split|record date|target price|price target|broker.?s call|\bbuy or sell\b|should (you|investors)|stocks? (to|picks?)\b|top picks|\bshares? (of|price|jump|surge|fall|rise|slip|gain|drop|tank|rall|soar|decline|react|crash|down|up|hit|settle|close|end|retreat|zoom|plunge)|share price|stock (surg|jump|crash|rocket|fall|rall|ris|price|in focus|slip|drop|tank|zoom)|stocks (surg|flashing|that)|52-week|multibagger|upper circuit|lower circuit|\bq[1-4] (results?|profit|earnings)|net profit|block deals?|\bbags?\b.{0,40}\border|crore order|personal loan|credit card|\bfd rates?\b|mutual funds?|\bsips?\b|retire(ment|d)?\b|astrolog|horoscope|bank holiday|holiday list|trading hours|market open on|net worth|salary|box office|\bvideo$|quiz|bitcoin|crypto|smallcap|midcap|\bstake\b|cyberattack|cyber-attack|ncl[at]t?\b|warren buffett|relief fund|market holiday|\bprays?\b|in (pictures|photos)|(stock|commodity) markets? closed|holiday today|\bplots?\b|purity|goldsense|shares? pop|\bhero\b(?! motocorp)|check (fuel )?rates in|\btop \d+ [\w ]*(cars?|suvs?|bikes?|scooters?)\b|ski resort|on-the-spot fine|ticket checker|\bposters?\b|shoot \w+-year-old|speaks out over", re.I)
FOREIGN = re.compile(r"\b(fed|ecb|european|us|u\.s\.|american?|uk|britain|bank of|japan\w*|china\w*|chinese|turkey|euro)\b", re.I)
HOME = re.compile(r"\b(india\w*|rbi|mpc|repo|crore|lakh|rupee|nifty|sensex|sebi|malhotra|bharat)\b", re.I)
AHEAD = re.compile(r"\b(may|could|might|likely|forecasts?|outlook|expect\w*|will|if|bets?|ahead of|to (rise|fall|reach|hit|stay|hover)|by 20\d\d|in 20(2[7-9]|3\d)|next year|why|how|can|calls? for|urges?|demands?|unlikely|link|sees|weighs|mulls)\b|\?", re.I)
UP = re.compile(r"\b(ris(e|es|ing)|rose|surg\w+|jump\w*|climb\w*|gains?|gained|gaining|spik\w+|soar\w*|rall(y|ies|ied)|higher|hik(e|es|ed)|rais(e|es|ed|ing)|strengthen\w*|firms? up|rebound\w*|recover(s|ed|y)?|(?<!from )record high|accelerat\w+|picks? up|grow(s|n|ing)?|grew|top(s|ped)|eight-week high|expand\w*)\b", re.I)
DOWN = re.compile(r"\b(falls?|fell|falling|fallen|drop(s|ped|ping)?|slips?|slipped|slid(e|es|ing)?|slump\w*|eas(e|es|ed|ing)|cuts?|lower(s|ed)?|declin\w+|weak(ens?|ened|er|ening)?|plung\w+|sinks?|sank|cool(s|ed|ing)?|dips?|dipped|retreat\w*|slow(s|ed|er|ing)?|loss(es)?|lost|tumbl\w+|trim(s|med)?|shrink\w*|contract(ed|ing)|contracts(?! (for|with|worth|to))|rout|lows?|down)\b", re.I)
OWN = {      # subjects whose direction is not a price: words that push it up, words that push it down
    "gulf": (r"attack\w*|strikes?\b|struck|seiz\w*|escalat\w*|closure|blockade|mines\b|hits?\b|threat(s|ens|ened)? (of|to)|lying|erratic", r"cease-?fire|truce|\beas(e|es|ing)\b|reced\w*|resum\w*|reopen\w*|rules? out|no immediate|little sign|offset|peace"),
    "war": (r"attack\w*|strikes?\b|invad\w*|escalat\w*|sanctions?\b(?! relief)|missile|closure|clash", r"cease-?fire|truce|peace|lifts?\b|eas(e|es|ing)\b|relief"),
    "magnets": (r"truce|resum\w*|eas(e|es|ing)\b|approv\w*|relax\w*|new sources|lifts?\b", r"curbs?|bans?\b|restrict\w*|controls?|snags?|shortage|scarc\w*|weapon"),
    "tariffs": (r"impos\w*|announces? \d+%|hik(e|es|ed)|raises?|threat\w*|slaps?|new dut(y|ies)", r"\brelief\b|cuts?\b|truce|lower\w*|remov\w*|scrap(s|ped)|sign(s|ed)?\b|duty-free|exempt\w*"),
    "rain": (r"above.normal|good (rain|monsoon)|surplus|bumper|record (sowing|output|crop)|revive\w*|normal monsoon", r"drought|deficit|deficien\w*|below.normal|el ni|loss\w*|damage|failed"),
    "taxcut": (r"\bcuts?\b|lower\w*|reduc\w*|exempt\w*|slash\w*", r"\bhik(e|es|ed)|rais(e|es|ed)|higher"),
    "flows": (r"inflows?|absorb|pour\w*|buy(ers|ing)?\b|return\b", r"outflows?|sell(ing|-off|ers)?\b|pull\w*|exit\w*|cash out|dump\w*"),
    "mood": (r"\bfall\w*|\bfell|slump\w*|drop\w*|crash\w*|slip\w*|sour\w*|sell-?off|caution", r"rebound\w*|ris(e|es|ing)|gain\w*|rall\w*|higher|boost|snap"),
}
OWN = {k: (re.compile(a, re.I), re.compile(b, re.I)) for k, (a, b) in OWN.items()}
ENDED = re.compile(r"\b(cease-?fire|truce|peace (deal|talks))\b[^,;:]{0,20}\b((ends?|ended|breaks? down|broken|over)(?=\s*(as|after|when|with|amid|in|on|[,;:.]|$))|collaps\w*|expir\w*|violat\w*|shattered)", re.I)      # a truce that is over is the opposite of a truce
STUCK = re.compile(r"\bno (serious|clear|sign|progress|breakthrough|real|major)\b|\bfail(s|ed)? to\b", re.I)
CUT = re.compile(r"\b(?:as|while|after|amid|but|on|and|despite|since|because|over|with)\b|[;:,?!–—|]", re.I)
# the words a headline uses for a part of the industry (names as in rivals.segments)
SEG = {
    "Cars and SUVs": r"\b(car|suv) (sales|market|prices?|buyers?|loans?|exports?|imports?|industry|demand|dealers?|makers?|launch\w*|segment)|\b(small|electric|chinese|imported|hybrid|petrol|diesel) (cars|suvs)\b|carmakers?|passenger vehicles?|auto(mobile)? (industry|sector|makers?|exports?|sales)",
    "Two and three wheelers": r"two-?wheelers?|motorcycles?|scooters?|three-?wheelers?|\be-?bikes?\b",
    "Trucks and buses": r"\btrucks?\b|commercial vehicles?|\bbuses\b|\blorr(y|ies)\b",
    "Tractors": r"\btractors?\b|farm (equipment|machinery)", "Auto parts": r"auto (parts?|components?|ancillar\w+)|component makers?",
    "Tyres": r"\btyres?\b|\btires?\b|natural rubber|rubber prices?", "Airlines": r"\bairlines?\b|\bairfares?\b|air (traffic|travel)|aviation|\bdgca\b|jet fuel|\bflights?\b|airspace",
    "Airports": r"\bairports?\b", "Ports": r"\bports? (project|traffic|cargo|volumes?|operators?|authority)|\b(minor|major|sea) ports?\b|container (freight|traffic|terminal)|transshipment",
    "Shipping": r"\btankers?\b|freight rates?|shipping (line|rate|cost|industry)|\bvessels?\b", "Shipbuilding": r"ship ?build\w*|shipyards?|\bbuild (\w+ )?(cargo )?(ships|vessels)",
    "Logistics": r"\blogistics\b|warehous\w+|freight (corridor|rate)|\btruckers?\b|e-?way bills?|express parcel|courier", "Rail": r"\brailways?\b|\bwagons?\b|freight corridor",
    "Online shopping": r"quick.commerce|e-?commerce|food delivery|online (shopping|retail)|gig workers?|10-minute", "Aerospace and defence": r"\bdefen[cs]e (order|spending|budget|export|ministry|deal)|aircraft manufactur\w*",
    "Travel": r"\btourism\b|\btravel (demand|agents?)\b|\bvisas\b|visa (rules?|waivers?|on arrival|applications?|fees?|curbs?)|visa-free", "Dealers": r"\bdealers?hips?\b|\bdealers\b",
}
WIDE = {      # rule sectors for funds outside transport (sector_member names)
    "banks": r"\bbanks\b|bank (credit|lending|deposits)|banking (sector|system)", "nbfc": r"\bnbfcs?\b|vehicle (loans?|finance)", "it_services": r"\bit (services|sector|firms|stocks)\b|outsourcing|offshoring|\bh-?1b\b",
    "pharma": r"\bpharma\w*|drug ?makers?|\busfda\b", "metals": r"steel ?makers?|metal (stocks|makers)|\bsteel (prices?|imports?|output)", "oil_marketing": r"\bomcs?\b|oil psus?|fuel retailers?|refiners?", "upstream_oil": r"oil (output|producers?|exploration)",
    "city_gas": r"\bcng\b|city gas|\bpng\b", "cement": r"\bcement\b", "real_estate": r"\brealty\b|housing (sales|demand)|home (sales|prices)|real estate", "power": r"power (demand|tariff|sector)|electricity|\bsolar\b|renewables?",
    "hotels": r"\bhotels?\b|hospitality", "capital_goods": r"capital goods|capex (push|outlay|cycle)", "chemicals": r"\bchemicals?\b(?! weapon)", "consumer_durables": r"consumer durables?|\bacs\b|appliances?", "paints": r"\bpaints?\b(?= (makers?|companies|stocks))",
    "defence": r"\bdefen[cs]e (order|spending|budget|export|ministry|deal)", "insurance": r"\binsurers?\b|insurance (sector|premium)", "railways": r"\brailways?\b|\bwagons?\b", "fertilisers": r"fertili[sz]ers?", "jewellery": r"jewell?er\w*", "textiles": r"\btextiles?\b|garments?|apparel export",
    "electronics_mfg": r"electronics (manufactur|export|maker)\w*|semiconductors?", "infra_construction": r"\bhighways?\b|expressway|\bnhai\b", "fmcg": r"\bfmcg\b|consumer staples", "capital_markets": r"\bdemat\b|stock exchanges|trading (volumes|curbs)",
}
SEG, WIDE = ({k: re.compile(v, re.I) for k, v in d.items()} for d in (SEG, WIDE))
COMMON = {"Eternal": r"\b(Eternal|Zomato|Blinkit)\b", "Mahindra & Mahindra": r"\b(Mahindra & Mahindra|M&M)\b", "Tata Motors cars": r"\bTata Motors( PV)?\b(?! CV)|\bJLR\b|\bJaguar Land Rover\b", "Tata Motors trucks": r"\bTata Motors( CV)?\b(?! PV)",
          "Hyundai Motor India": r"\bHyundai Motor India\b|\bHyundai India\b", "Maruti Suzuki": r"\bMaruti( Suzuki)?\b", "Eicher Motors": r"\bEicher( Motors)?\b|\bRoyal Enfield\b", "Hero MotoCorp": r"\bHero MotoCorp\b", "Container Corporation": r"\bConcor\b|\bContainer Corporation\b", "Motherson": r"\bMotherson\b(?! Wiring| Sumi Wiring)"}


def about(text):
    """The subjects of a headline, the one named first at the front: [(id, match)]. Empty when it is not macro news."""
    if SMALL.search(text) or W.HIDE.search(text):
        return []
    hit = {k: m for k, rx in RX.items() if (m := rx.search(text))}
    if "rates" in hit and FOREIGN.search(text) and not HOME.search(text):       # another country's rate decision is not the RBI's
        hit.setdefault("fed", hit["rates"])
        del hit["rates"]
    if "inflation" in hit and FOREIGN.search(text) and not HOME.search(text):   # nor is its inflation India's
        hit.setdefault("fed", hit["inflation"])
        del hit["inflation"]
    if "fed" in hit and "rupee" in hit and not re.search(r"\b(fed|ecb|federal reserve)\b", text, re.I):      # 'rupee against the dollar' is about the rupee
        del hit["fed"]
    if "tariffs" in hit and re.search(r"telecom|airtel|\bjio\b|mobile (tariff|plan)|power tariff|electricity", text, re.I):
        del hit["tariffs"]
    if "gulf" in hit and "war" in hit and not re.search(r"hormuz|red sea|iran|israel|gulf|west asia|middle east|houthi", text, re.I):
        del hit["gulf"]
    if "flows" in hit and FOREIGN.search(text) and not HOME.search(text):
        del hit["flows"]
    if "gold" in hit and "metals" in hit and not re.search(r"copper|alumin|steel|iron ore|zinc|nickel", text, re.I):
        del hit["metals"]
    if "growth" in hit and len(hit) > 1 and hit["growth"].group(0).lower() == "economy":
        del hit["growth"]
    if "rain" in hit and re.search(r"\b(dead|killed|dies)\b", text, re.I) and not HOME.search(text):      # a flood abroad is not India's monsoon
        del hit["rain"]
    if len(hit) > 1:
        hit.pop("policy", None)
        hit.pop("mood", None) if len(hit) > 2 else None
    return sorted(hit.items(), key=lambda x: x[1].start())[:3]


def way(k, text, m):
    """+1 when the headline says the subject rose (in the sense of SUBJECTS), -1 when it says it fell, 0 when it does not settle it."""
    if not S[k][7]:
        return 0
    cuts = [c.span() for c in CUT.finditer(text) if c.end() <= m.start() or c.start() >= m.end()]
    a, z = max((e for _, e in cuts if e <= m.start()), default=0), min((s for s, _ in cuts if s >= m.end()), default=len(text))
    near = text[a:z]
    if AHEAD.search(near) or re.search(r"\bfails?\b|\bdenies\b|\brules? out\b(?!.*immediate)", near, re.I) and k == "tariffs":
        return 0
    if k in ("rates", "fed") and (r := bool(re.search(r"rate hikes?|(hik|rais)(e|es|ed|ing) (interest |policy |repo )?rates?", text, re.I)) - bool(re.search(r"rate cuts?|(cut|cuts|cutting|lowers?|lowered) (interest |policy |repo )?rates?", text, re.I))):
        return 0 if re.search(r"\b(bets?|poised|outlook|may|could|might|expect\w*|likely|odds|hopes?|will|if|why|how)\b|\?", text, re.I) else r
    if k in ("war", "gulf", "tariffs", "magnets"):
        if ENDED.search(text):
            return -1 if k == "magnets" else 1
        if STUCK.search(text):
            return 0
    if k == "fed" and re.search(r"inflation|cpi|prices", m.group(0), re.I):
        return 0                                                                # what another country's prices did is not yet what its rates did
    if k in OWN:
        up, down = (bool(r.search(text if k in ("gulf", "magnets") else near)) for r in OWN[k])
    else:
        up, down = bool(UP.search(near)), bool(DOWN.search(near))
    r = up - down
    if k == "fed" and re.search(r"dollar", m.group(0), re.I) or k == "gas" and not re.search(r"gas|lng", m.group(0), re.I) or k == "oil" and re.search(r"refin|windfall", m.group(0), re.I):
        return 0                                                                # a firm dollar is not a rate decision, and coal at the power plants is not a price
    if k in ("oil", "gas", "metals", "gold") and re.search(r"\b(stocks|inventor\w+|revenues?|imports?|exports?|output|sales|profits?|investments?|expand\w*|demand|discover\w*)\b", near, re.I):
        return 0                                                                # about how much there is of it or who sells it, not about its price
    if k == "rates" and re.search(r"bonds", m.group(0), re.I) and "yield" not in near.lower():
        return -r                                                               # bonds lose when rates rise
    return r


def touching(text):
    """Parts of the industry a headline names."""
    return [k for k, r in SEG.items() if r.search(text)], [k for k, r in WIDE.items() if r.search(text)]


def key_of(h):
    return re.sub(r"\W+", "", h.lower())[:48]


def press(con):
    """Every headline we can reach, newest first: the publishers' feeds and what the desk stored in the last days. Returns (rows, feeds still on their way)."""
    jobs = [(u, n, 300) for n, us in M.FEEDS.items() for u in us] + [(u, n, 900) for n, us in M.TRADE.items() for u in us]
    todo = [M.POOL.submit(M.feed, *j) for j in jobs]
    since = (T.now() - timedelta(days=DAYS)).isoformat()
    ours = [{"headline": h, "url": u, "source": s, "at": a} for h, u, s, a in con.execute("SELECT headline, source_url, source, announced_at FROM news_item WHERE source_type != 'exchange' AND announced_at >= ? ORDER BY announced_at DESC", (since,))]
    wait_for(todo, timeout=3.0)
    rows, seen = [], set()
    for x in sorted([r for f in todo if f.done() for r in f.result()] + ours, key=lambda r: r["at"] or "", reverse=True):
        t = W.clean(x["headline"] or "").strip()
        k = key_of(t)
        if len(t) > 14 and x["at"] and since <= x["at"] <= (T.now() + timedelta(minutes=20)).isoformat() and k not in seen and not W.HIDE.search(f"{t} {x['source']} {x['url']}"):
            seen.add(k)
            rows.append({"id": hashlib.sha1(k.encode()).hexdigest()[:10], "text": t[:220], "url": x["url"] if (x["url"] or "").startswith("http") else None, "source": re.sub(r"^(ET|Mint) Markets$", lambda m: {"ET": "Economic Times", "Mint": "Mint"}[m.group(1)], x["source"] or ""), "at": x["at"][:16]})
    return rows, sum(not f.done() for f in todo)


def names_rx(con, U):
    out = []
    for i, u in U.items():
        n = u[0]
        rx = COMMON.get(n) or (rf"\b{re.escape(n)}\b" if len(n) >= 4 and (" " in n or n not in ("Bosch",)) or n == "Bosch" else None)
        if rx:
            out.append((re.compile(rx), i))
    return out


def shares_of(con, key, more=()):
    """isin -> [name, segment, benchmark weight, own weight, rivals holding it, symbol]: the category plus any share the reader typed in."""
    import front
    U = dict(front.universe(con, key))
    f, sg = B.facts(con), R.segments(con)
    for i in more:
        if i not in U and i in f:
            U[i] = [N.person(i, con), sg.get(i, ""), 0, 0, 0, f[i].get("symbol") or ""]
    return U


def reach(con, U):
    """subject -> isin -> [side, reason, kind, url, page]: which shares feel it, which way when it rises, and what that rests on."""
    sg, sy, F = factors.signs(con), N.ids(con), {g["id"]: g for g in D.read()}
    out = {}
    for k, _n, _g, _w, force, drv, flip, up, _d in SUBJECTS:
        m = {}
        if drv:
            for i in U:
                e = sg.get(i, {}).get(drv)
                if e:
                    m[i] = [-e["dir"] if flip else e["dir"], e["why"][:1].upper() + e["why"][1:], "Filed figure" if e["ev"] == "Filed" else "Rule of thumb", e["url"], e["page"]]
        if force and force != "taxcut":                                         # that page counts the size of last year's base, not the tax itself
            for s, side, say in F[force]["shares"]:
                i = sy.get(s, (None,))[0]
                if i in U:
                    m[i] = [{"rise": 1, "fall": -1}.get(side, 0), say, "Our reading of its filings", None, None]
        out[k] = m
    return out


SAME = {"brent": "BRENT_FUT", "natgas": "NATGAS_FUT", "gold": "GOLD_FUT", "copper": "COPPER_FUT", "us10y": "US10Y_YIELD", "in10y": "IN10Y_YIELD", "usdinr": "USDINR"}      # a force's own gauge -> the row of the price list with the same market


def fresh(px):
    """The price list's own figure for each force, so that one page never prints two prices for one market."""
    rows = {r["key"][2:]: r for r in px["goods"] + px["money"]}
    return {g: {"now": r["last"], "on": T.day(r["on"]), "m1": r["month"] / 100 if r.get("pts") and r["month"] is not None else r["month"]} for g, k in SAME.items() if (r := rows.get(k))}


def month(ds, x, last=None, at=None, pts=False):
    """One month, by the rule every page uses (tech.ago): from the close on the same date a month earlier."""
    if last is not None and at > ds[-1]:
        ds, x = [*ds, at], [*x, last]
    j = X.ago(ds, 1) if len(ds) > 15 else None
    if j is None or j == len(ds) - 1:
        return None
    now = x[-1] if last is None else last
    return round((now - x[j]) * 100, 1) if pts else round(100 * (now / x[j] - 1), 1)


def prices(con, U):
    """Shares, commodities, indices and money. World prices are live on the owner's PC and last closes in the clients' copy; the page prints which."""
    w = M.world(con)
    g = {}
    for r in w["rows"]:
        g.setdefault(r["group"], []).append(r)
    for L in g.values():
        for r in L:
            q = con.execute("SELECT date, max(close) FROM price_daily WHERE entity = ? AND close > 0 GROUP BY date ORDER BY date DESC LIMIT 44", (r["key"][2:],)).fetchall()[::-1]
            on = (datetime.fromisoformat(r["at"]) - timedelta(hours=10)).date().isoformat() if len(r["at"]) > 10 and r["group"] != "India" else r["at"][:10]
            r["on"], r["line"] = on, [round(c, 4) for _, c in q] + ([r["last"]] if q and on > q[-1][0] else [])
            r["month"] = month([d for d, _ in q], [c for _, c in q], r["last"], on, bool(r.get("pts"))) if q else None
    sh, n = [], ",".join("?" * len(U))
    last = {}
    for i, d, c in con.execute(f"SELECT entity, date, close FROM price_daily WHERE entity IN ({n}) AND close > 0 AND date >= ? ORDER BY date", (*U, (T.now().date() - timedelta(days=75)).isoformat())) if U else []:
        last.setdefault(i, []).append((d, c))
    gone = [i for i in U if len(last.get(i, ())) < 2]
    if gone and R.OHLC.exists():                                                # small companies outside the Nifty 500: NSE's daily file
        import sqlite3
        o = sqlite3.connect(f"file:{R.OHLC.as_posix()}?mode=ro", uri=True)
        for i in gone:
            q = o.execute("SELECT date, c FROM ohlc WHERE isin = ? AND c > 0 ORDER BY date DESC LIMIT 44", (i,)).fetchall()[::-1]
            if len(q) > 1 and all(.65 < b[1] / a[1] < 1.5 for a, b in zip(q, q[1:])):
                last[i] = q
        o.close()
    live = M.shares(con, {i: u[5] for i, u in U.items() if u[3] > 0 or u[2] >= .5 or not (u[2] or u[4])})
    for i, u in U.items():
        p = last.get(i)
        if not p or len(p) < 2:
            continue
        q = live.get(i)
        now, prev, at = (q["last"], q["prev"], q["at"]) if q else (p[-1][1], p[-2][1], p[-1][0])
        b = W.because(con, i) or {}
        sh.append({"isin": i, "name": u[0], "seg": u[1], "sym": u[5], "b": u[2], "me": u[3], "last": round(now, 2), "day": round(100 * (now / prev - 1), 2) if q or not b else b.get("day"), "month": b.get("month") if b else month([d for d, _ in p], [c for _, c in p], now, at[:10]), "at": at, "live": bool(q), "line": [round(c, 2) for _, c in p[-44:]],
                   "why": b.get("say"), "news": (b.get("why") or [None])[0]})
    ix = []
    for name in dict.fromkeys(["Nifty 50", "Nifty 500", *M.SECTORS, *M.SIZES]):
        r = con.execute("SELECT date, close FROM index_daily WHERE index_name = ? AND close > 0 ORDER BY date DESC LIMIT 44", (name,)).fetchall()
        if len(r) > 21:
            ix.append({"key": "x:" + name, "name": name, "last": r[0][1], "chg": round(100 * (r[0][1] / r[1][1] - 1), 2), "month": month([x[0] for x in r[::-1]], [x[1] for x in r[::-1]]), "at": r[0][0], "line": [x[1] for x in r[::-1]]})
    return {"shares": sh, "goods": g.get("Energy", []) + g.get("Metals", []) + g.get("Crops", []), "india": g.get("India", []), "nse": ix, "world": g.get("Americas", []) + g.get("Europe", []) + g.get("Asia", []), "money": g.get("Currencies", []) + g.get("Rates", []), "at": w["at"], "live": M.LIVE.every < 1e8}


OWN_MARK = N.mark(Path(__file__))                                              # a change to the word rules here makes this page read again, and nothing else on the desk (so macro.py is not in boat.CODE)


def india(con):
    """India's rates, foreign money and official numbers, without the long histories (more.py f_bonds has those)."""
    r = BD.rates(con)
    if r["found"]:
        r = {k: v for k, v in r.items() if k not in ("wx", "wy", "miss")} | {"pay": r["pay"] and {k: v for k, v in r["pay"].items() if k not in ("x", "e", "b")}}
    return {"rates": r, "flows": BD.flows(con), "eco": B.mem(("eco", BD.OWN, N.wave(con)), lambda: BD.economy(con))}


def board(con, key, more=()):
    """Everything page 1 shows, in the reader's order: prices, all macro news, the news that touches the fund."""
    B.fresh(con)
    U = shares_of(con, key, more)
    r, nx = B.mem(("mreach", key, tuple(more), OWN_MARK, N.mark(D.FILE), N.wave(con)), lambda: reach(con, U)), names_rx(con, U)
    by, seg = {}, {}
    for i, u in U.items():
        seg.setdefault(u[1], []).append(i)
    import explore
    mem = {s: [i for i in L if i in U] for s, L in explore.members(con).items()}
    rows, late = press(con)
    news, used, told = [], {}, B.mem(("mtold", key, tuple(more), OWN_MARK), dict)
    for x in rows:
        t = x["text"]
        if t in told:                                                          # read once; the words of a headline do not change
            if told[t]:
                x = {**x, **told[t]}
                if len(news) < KEEP or len(news) < 700 and (x["named"] or x["seg"]):
                    news.append(x)
            continue
        ab = about(t)
        named = [i for rx, i in nx if rx.search(t)] if not W.JUNK.search(t) and not re.search(r"\bvs\b|stocks? (to|hitting|that)|stocks? in (focus|news)|among \d+ stocks|dividend|bullish|bearish|top picks|stock picks|recommends", t, re.I) else []
        s1, s2 = touching(t) if not SMALL.search(t) else ([], [])
        parts = [s for s in s1 if s in seg]
        wide = [s for s in s2 if mem.get(s) and not any(set(mem[s]) & set(seg[p]) for p in parts)]
        told[t] = {"subj": [[k, way(k, t, m)] for k, m in ab], "seg": parts, "wide": wide, "named": named, "macro": bool(ab)} if ab or named or parts else None
        if not told[t]:
            continue
        x = {**x, **told[t]}
        if len(news) < KEEP or len(news) < 700 and (named or parts):             # older ones only when they are about the reader's own shares
            news.append(x)
    for x in news:
        for k, _w in x["subj"]:
            used[k] = used.get(k, 0) + 1
    g1, px = {}, prices(con, U)
    now = fresh(px)
    F = {g["id"]: g for g in D.read()}
    for k in used:
        s = "in10y" if k == "rates" else S[k][4] and F[S[k][4]]["series"]              # the bond yield moves every day, the RBI's rate a few times a year
        q = D.gauge(con, s) if s else D.gauge(con, {"gold": "gold", "gas": "natgas", "fed": "us10y"}[k]) if k in ("gold", "gas", "fed") else None
        q = q and {**q, **now.get(q["id"], {})}
        g1[k] = {"name": S[k][1], "group": S[k][2], "force": S[k][4], "up": S[k][7], "down": S[k][8], "n": used[k], "line": F[S[k][4]]["line"] if S[k][4] else None, "gauge": q, "shares": r[k]}
    v = R.versus(con, key)
    return {"found": True, "prices": px, "fresh": now, "bench": R.P.LEVEL.get(v["bench"]["name"], v["bench"]["name"]), "news": news, "subjects": g1, "groups": [g for g in GROUPS if any(v["group"] == g for v in g1.values())], "ind": india(con), "wide": {s: [T.SECTORS.get(s, T.clean(s)), mem[s]] for s in {w for x in news for w in x["wide"]}},
            "people": {i: [u[0], u[1], u[2], u[3], u[5]] for i, u in U.items()}, "late": late, "days": DAYS, "at": T.now().isoformat(timespec="minutes"), "papers": sorted({x["source"] for x in news}),
            "src": {"px": ["Shares and Indian indices", "NSE closing prices" + ("; today's share prices from Yahoo Finance, up to 15 minutes late" if any(s["live"] for s in px["shares"]) else ""), "https://www.nseindia.com/all-reports", "filed"], "out": ["Commodities, currencies and world indices", "Yahoo Finance, up to 15 minutes late" if M.LIVE.every < 1e8 else "Yahoo Finance, last close", "https://finance.yahoo.com", "outside"]}}


def _selftest(con=None):
    A = lambda t: [k for k, _ in about(t)]
    Y = lambda t: {k: way(k, t, m) for k, m in about(t)}
    for t, k, w in (("Rupee falls 21 paise to close at 93.00 against US dollar", "rupee", -1), ("Rupee rises 8 paise to 92.71 against US dollar in early trade", "rupee", 1), ("Oil prices fall over 3% as Trump rules out immediate action against Iran", "oil", -1),
                    ("Oil prices fall over 3% as Trump rules out immediate action against Iran", "gulf", -1), ("Equities rebound on easing crude prices, snapping two-session losing streak", "oil", -1), ("Oil prices to fall in 2027 as Middle East exports return, Wall Street banks forecast", "oil", 0),
                    ("European Central Bank follows Fed with rate hike after surprise UK hold", "fed", 1), ("Trump announces 100% tariff on anthracite coal imports", "tariffs", 1), ("Rare-Earth stocks retreat after US-China trade truce extension", "magnets", 1),
                    ("China Eyes Rare Earth Export Ban as U.S. Chip War Escalates", "magnets", -1), ("Core sector growth slows to 4.5% in November as output of fertilizer and cement contracts", "growth", -1), ("Rupee may trade at 92-94 per dollar as strong dollar, year-end demand weigh: UBI", "rupee", 0),
                    ("India and EU fail to conclude investment pact ahead of trade deal signing in Brussels", "tariffs", 0), ("GST Council cuts rate on small cars to 18%", "taxcut", 1), ("India bonds post first weekly loss in three on oil spike", "rates", 1), ("Coal stocks at power plants rise 49% to 26 MT within two months", "gas", 0),
                    ("Gold rate down nearly 30% from record high: Experts unveil investment strategy for 2027", "gold", -1), ("FIIs sell ₹1,855 crore worth of equities on December 24; DIIs buy ₹2,211 crore", "flows", -1),
                    ("Russia-Ukraine Christmas ceasefire ends as Kyiv hit by missiles, says mayor", "war", 1), ("Kyiv attacked by missiles as Christmas ceasefire ends", "war", 1), ("Iran war live: Tehran sees no serious US moves on ceasefire talks", "gulf", 0), ("Brent futures fall after Trump announces Russia-Ukraine Christmas ceasefire", "war", -1),
                    ("Ceasefire ends two years of fighting in Ukraine", "war", -1), ("Solaris wins contract for 20 electric buses for Gdynia", "electric", 0), ("Syria’s Energy Comeback Threatens Russia’s Middle Eastern Ambitions", "gulf", 0), ("US-China truce fails to ease trade-war risks for stocks: Chip, rare-earth shares whipsaw", "magnets", 0)):
        assert Y(t).get(k) == w, (t, k, Y(t))
    for t in ("Top 20 CNG Cars Nov 2026 – Ertiga, Brezza, Nexon, Aura", "North Korea’s leader attends opening of ski resort with daughter in tow", "Railways Bill proposes ₹3,000 on-the-spot fine for linen theft", "17 dead in Ecuador after El Nino-linked floods and landslides", "Vedanta Aluminium announces share buyback at 23% premium", "Jio, Bharti Airtel look attractive at current valuations; 10% tariff hike likely: Axis Capital", "Stocks to Watch for December 23: Vedanta Aluminium, NSE, BSE", "House Q sees crude at $80", "AI stock frenzy puts Asia neck and neck with Americas for Wall Street’s hedge-fund riches", "Dr Reddy’s CEO Erez Israeli resigns, to step down on March 31, 2027", "Helios MF's Dinshaw Irani bullish on new-age companies", "Japan Stock Foreign Inflows Set for 13-Year High in 2026", "A Ukrainian soldier prays for peace on Christmas", "India to host World Travel & Tourism Council Global Summit in 2027 after 22 years", "Four IPOs list today: Carlsberg India jumps 20%"):
        assert not A(t), (t, A(t))
    assert "rates" not in A("Europe’s major central banks poised to follow the Fed with year-end rate hikes") and "rates" in A("RBI minutes show governor Malhotra made strongest case for sharper rate hike")
    assert "inflation" not in A("Core inflation accelerated to a three-year high, Fed’s preferred measure shows") and "inflation" in A("Retail inflation in India rises to 4.9% in November")
    assert touching("Two-wheeler exports hit a record")[0] == ["Two and three wheelers"] and "Cars and SUVs" not in touching("Cargo at major ports rises")[0]
    assert {x[2] for x in SUBJECTS} == set(GROUPS) and all(not x[4] or x[4] in {g["id"] for g in D.read()} for x in SUBJECTS)
    if con is None:
        return "words"
    import front
    r = board(con, front.HOME)
    P = r["prices"]
    assert r["ind"]["rates"]["now"] == next(a["last"] for a in P["money"] if a["key"] == "m:IN10Y_YIELD") and r["ind"]["eco"] and r["ind"]["flows"]      # India's yield is on the page, and it is one figure
    assert P["shares"] and P["goods"] and P["nse"] and all(p["last"] > 0 for p in P["shares"])
    assert all(x["subj"] or x["named"] or x["seg"] for x in r["news"]) and r["news"] == sorted(r["news"], key=lambda x: x["at"], reverse=True)
    m = r["subjects"].get("rupee")
    if m:                                                                       # a stronger rupee helps the importer and hurts the exporter
        sy = N.ids(con)
        assert m["shares"][sy["BOSCHLTD"][0]][0] == 1 and m["shares"][sy["BAJAJ-AUTO"][0]][0] == -1 and m["shares"][sy["INDIGO"][0]][0] == 1
    U = r["people"]
    for s in r["subjects"].values():                                            # one market, one price
        for a in P["goods"] + P["money"]:
            if s["gauge"] and SAME.get(s["gauge"]["id"]) == a["key"][2:]:
                assert s["gauge"]["now"] == a["last"], f"{a['name']} shows two prices"
    assert sum(a["chg"] == 0 for a in P["goods"]) <= len(P["goods"]) / 2, "the commodities all read 0.0% for the day"
    assert len(P["shares"]) >= .9 * len(U), "a share without a price"
    assert {i for i in ("INE002A01018",) if i in board(con, front.HOME, ("INE002A01018",))["people"]}, "a typed share outside the category is left out"
    return len(r["news"])


if __name__ == "__main__":
    import sqlite3
    con = sqlite3.connect(f"file:{(M.ROOT / 'data/research.db').as_posix()}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    t = time.time()
    print("macro ok", _selftest(con), "headlines", round(time.time() - t, 1), "s")
