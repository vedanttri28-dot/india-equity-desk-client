"""The Guide: a typed sentence in, one fact from this desk and the page that shows it out.

  page(con, key, q, c, t)   q = the sentence; c = the company and t = the topic talked about just before, so "and its chart?" works

It works by fixed word rules on this machine. No outside service and no language model is asked, and nothing typed here is stored or passed on. When the rules do
not understand, it says so and offers the closest pages. It never gives advice of its own: a buy, wait or sell line is the one the reading page already shows.
"""
import difflib
import re
from pathlib import Path

import boat as B
import notes as N
import today as T

OWN = N.mark(Path(__file__))
WORD = "a about above after again against ago all almost along also always am an and any anything are around as ask at away back be because been before being below best better between big both but by came can cant change check come compare could day days did do does doing dont down each else end enough even every far few find first for from fund funds gave get give go goes going gone good got great had has have having he hello help her here hey hi high his hold holding holds how i if in into is it its just keep know last later least less let like list little long look looking low made make many may me mean month months more most much must my name near need never new next no not nothing now of off on one only open or other others our out over own page part past pay people per place please point portfolio put quarter quarters rather read right said same say see sell sent share shares she should show since site so some something soon start stay still stock stocks such take tell than thank thanks that the their them then there these they thing things think this those three through time to today told too took top two under until up upon us use used using very want wants was way we week weeks well went were what when where which while who whole whose why will with without word work working worst would year years yes yet you your company companies money sale term happen happened happening effect impact against today tomorrow yesterday morning".split()
STOP = set(WORD)
# first words of company names that are ordinary words: such a company needs its fuller name, or its symbol in capitals
PLAIN = set("action advanced allied amber angel asian asset automotive bank black blue campus care choice city coal computer container crystal cube diamond east eastern elevate engineers federal flair force galaxy garden gateway general glass global goodluck great gujarat happy healthcare heritage hexagon home housing india indian info karnataka laser leap lemon life marine metro metropolis midwest multi national network nexus onward oracle oriental pace park pearl persistent phoenix pine poly popular power precision prestige prince property purple quality radiant rail railtel rainbow restaurant road route safari sapphire shoppers sigma silver solar spectrum standard star state sterling sudden symphony tamil team tech techno tourism transport travel tube updater urban vintage west western westlife world meaning".split())
# topic, page, page of one company, heading, strong words, weak words, what the page holds
TOPICS = [
    ("assume", "assume", "assume/{i}", "What if sales move", r"what if .*(sales|revenues?|volumes?|prices?|costs?|margins?)|(raise|cut|increase|lift|lower|reduce)s? (the |its |their )?(prices?|costs?) by|(sales|revenues?|volumes?|prices?|costs?|materials?|margins?) .{0,30}(up|down|rises?|falls?|grows?|drops?|increases?|decreases?|goes?|cut|higher|lower|change[sd]?) .{0,12}\d|\d+(\.\d+)? ?(%|percent|per cent|pc) .{0,25}(sales|revenues?|volumes?|prices?|costs?|materials?)|(increase|decrease|raise|cut|change|move|inc|dec) .{0,12}(sales|revenues?|volumes?|margins?)|sales by|sliders?|sensitivity", r"assum\w*|what if|scenario|impact", "Move sales, prices or costs by any per cent and see what is left of the profit."),
    ("why", "moved", "file/{i}/why", "What happened, and why", r"why|what happened|happened|(fell|fallen|dropped|lost|rose|gained|moved) the most|fell|fall(ing|en)?|dropp?(ed|ing)?|crash(ed)?|jump(ed)?|surged?|rose|rising|rall(y|ied)|moved?|gain(ed|ers?)|los(t|ers?)|big moves?", r"today|yesterday|news|reason", "Every large move of the day with the reason and its source."),
    ("read", "read", "file/{i}", "Buy, wait or sell", r"buy|sell|hold|invest|recommend\w*|rating|verdict|should i|worth (buying|it)|good (stock|share|company|buy)|exit|book profits?|add more|six questions", r"cheap|expensive|opinion|call|think of", "Six questions on every share you hold or could hold, and what the answers add up to."),
    ("trade", "trade", "trade/{i}/buy", "Check a trade", r"check (a |the |my )?(trade|order|purchase|sale)|(how much|how many|quantity|size|limit).{0,25}(buy|sell|trade|shares)|trad(e|ing) (cost|size)|liquid(ity)?|bid.?ask|spread|slippage|can i (buy|sell)", r"trade|order", "A purchase or sale tested against the evidence, your limits and what the market can take."),
    ("quant", "quant", "file/{i}/quant", "Quant", r"quant\w*|sharpe|information ratio|value at risk|\bvar\b|volatil\w*|beta|kelly|monte carlo|correlat\w*|tracking error|optimi[sz]\w*|formulas?|maths?", r"risk|statistics?|odds", "What the mathematics says about a share beside your fund, drawn."),
    ("calls", "calls", "calls/{i}", "Earnings calls", r"(earnings|concall|conference|results?) calls?|concalls?|ceo|cfo|management|confiden\w*|sound(s|ed)?|tone|sure of|hesitat\w*|nervous|dodg\w*|evad\w*|transcripts?|analy[sz]er", r"said|speak\w*|boss", "How sure each chief sounds, measured against their own earlier calls."),
    ("checks", "checks", "checks/{i}", "Numbers that don't add up", r"fraud\w*|(any|some)thing wrong|wrong (in|with) (the |its |their )?(accounts?|books?|numbers?|figures?)|add up|red flags?|cook(ed|ing)?|manipulat\w*|fake|suspicious|accounting|auditors?|scam|governance|numbers dont|honest", r"trust|cash flow|receivables|related part\w*", "Eleven checks on the filed accounts, with the innocent explanations beside them."),
    ("ipo", "ipo", None, "New listings", r"(is|about|the|new|an|decode|upcoming|any) .{0,20}ipos?|ipos?|new listings?|grey market|gray market|\bgmp\b|prospectus|listing (gains?|price|day)|subscri(bed|ption)|offer for sale|going public|allot\w*|lot size", r"offers?|listing|issue", "Coming and past offers: where the money goes, who wants it and what the grey market quotes."),
    ("chart", "charts", "file/{i}/chart", "Charts", r"charts?|technicals?|rsi|macd|moving averages?|200.?day|50.?day|support|resistance|candles?|trend|breakout|volumes? (chart|traded)|52.?week", r"price history|pattern", "Prices from one month to thirty years, with averages, volume and RSI."),
    ("numbers", "file", "file/{i}/numbers", "The numbers", r"results?|profits?|margins?|earnings|sales growth|revenues?|quarter(ly)?|eps|growth|roce|return on capital|debt|cash ?flow", r"numbers|figures|sales", "Quarterly and yearly figures with the filing behind each one."),
    ("books", "file", "file/{i}/books", "Statements", r"statements?|balance sheet|profit and loss|p&l|estimates?|forecasts?|targets?|brokers?|forward", r"accounts|model", "The three statements as filed, and what brokers expect, marked as estimates."),
    ("proof", "ideas", "file/{i}/proof", "The proof", r"proofs?|justif\w*|evidence|case for|case against|valu(e|ation|ed)|p/?e\b|multiple|overvalued|undervalued|how much.*worth", r"claims?|reasons?", "Every claim with its figure, its page and a link."),
    ("factors", "drivers", "file/{i}/factors", "Outside forces", r"what (affects|moves|drives|hurts|helps)|drivers?|forces?|factors?|exposed|exposure|depends?", r"outside|macro", "Oil, the rupee, rates, metals and rules, each with what it does to your shares."),
    ("owners", "money", "file/{i}/owners", "Shareholding", r"promoters?|pledg\w*|shareholding|share ?holders?|who (owns?|holds?|has|bought|sold|is buying|is selling)|owners?|insiders?|stakes?|(which|what|other|mutual) funds (own|hold|have|bought)|holds? (it|this)", r"institutions?|foreign(ers)?", "Who holds the company, quarter by quarter, and which funds bought or sold."),
    ("papers", "library", "file/{i}/papers", "Filings", r"filings?|annual reports?|documents?|announcements?|presentations?|papers|pdf", r"reports?", "The company's own papers, with links."),
    ("screener", "sites", "file/{i}/screener", "Screener and other sites", r"screener|websites?|sites?|links?|moneycontrol|trendlyne|tickertape", r"external", "One press to this company's page on nine other sites, and 23 useful public ones."),
    ("versus", "trade/versus", "trade/versus", "Two companies side by side", r"compare|versus|\bvs\b|better than|or which|between .* and", r"either|choose", "Two companies through the same checks. The answer can also be neither."),
    ("trades", "hedging", "hedging", "Hedging: trades found for my fund", r"hedg\w*|trades? (ideas?|found|for me|for my|did)|switch(es)?|swap|which (shares?|stocks?|holdings?) (should|could) i (sell|cut|swap)|(does|is|has) (it|this|the model) (work|working|worked|any good)|(model|your) (record|track record)|edge|backtest\w*|win rate|committee", r"tested|luck(y)?|prove(n|s)?|trades?", "What to sell, what to buy instead, why, and what would prove it wrong."),
    ("list", "hedging/list", "hedging/list", "The model's list", r"(which|what) .{0,30}avoid|should i avoid|model('?s)? (list|picks?|likes?|avoids?)|avoid|picks|liked|short ?list|loved", r"model|background", "The shares our model likes and the ones it would avoid, with what happened since."),
    ("cover", "hedging/cover", "hedging/cover", "Protecting the fund", r"protect\w*( my| the| our)?( fund| portfolio| money| gains)?|cover|futures?|insur\w*|puts?|downside|hedge (my|the) fund|cushion", r"safety", "What protection would have saved, what it costs and why it can be bad."),
    ("ranks", "ranks", "ranks", "Rankings and NAV", r"rank(s|ed|ing|ings)?|navs?|net asset value|league( table)?|expense ratios?|\bter\b|\bsips?\b|rolling returns?|cagr|(which|what) (place|position) (am i|are we|is my fund)|\d+.?(day|week|month|year|yr)s? returns?|since (inception|launch)|top (performing )?funds?|best (performing )?funds?", r"returns?|performance|place", "The newest NAV of each fund and your place over a week, a year and up to ten years."),
    ("rivals", "rivals", "rivals", "You and your rivals, month by month", r"rivals?|competit\w*|peers?|other (funds|managers)|month by month|ahead|behind|beat(ing)?|benchmark|(my|the|our) fund (is )?(ahead|behind|lagging|winning|losing|doing|performing|beating)|how am i doing|how (is|has|are|did) (my|the|our) (fund|portfolio)s? \w+|performance|returns?|perform\w*|doing", r"against|compare", "Every fund of your category beside yours: fund, sector, share."),
    ("times", "times", "times", "Hits and misses", r"hits?|misses|missed|timeline|overweight|underweight|my bets|mistakes?|track record|past bets|(hurt|helped|cost|dragged) (me|us|my fund)|which .{0,20}(hurt|helped)", r"history|bets", "Every bet by month and what it earned, beside one rival."),
    ("mirror", "mirror", "mirror", "Blind spots", r"blind ?spots?|habits?|bias(es)?|about myself|dont know about|weakness\w*|do better|improve", r"mirror|pattern", "What your own trades show, measured the same way for each rival."),
    ("fund", "fund", "fund", "Portfolio", r"^(show |open |see |go to )?(me )?(my|the|our) (portfolio|holdings|fund|positions|shares|stocks|weights)$|^holdings$|what (do i|does my fund|do we) (hold|own)|largest (bet|holding|position)|biggest (bet|holding|position)|top (ten|10|holdings)|sector split", r"my (portfolio|holdings|fund|positions|shares|stocks|weights)|holdings|portfolio|weights?|allocation|positions?", "Everything the fund holds, against its benchmark and its rules."),
    ("risk", "fund/risk", "fund/risk", "Risk in the fund", r"(fund|portfolio)s? risk|risk (in|of|to) my|how (risky|safe)|risky|(market|nifty) crash\w*|stress|crash|worst case|drawdown|2008|concentrat\w*|cut risk", r"risk|danger", "Which holdings cause the straying from the benchmark, and what past shocks would do."),
    ("season", "fund/ahead", "fund/ahead", "Results season", r"results? (season|dates?|calendar|coming|next)|when (is|are|does|do) .*(results?|report)|coming results|calendar|dates?", r"upcoming|schedule", "Known results dates for your holdings, and what each usually does to the price."),
    ("try", "fund/try", "fund/try", "Try changes", r"try (a )?changes?|change (the |my |a few )?weights|rebalanc\w*|reweight|if i (sell|buy|add|cut|reduce)", r"simulate", "Type new weights and see risk, sectors and limits before and after."),
    ("draft", "book", "book", "Draft portfolio", r"draft|model portfolio|paper portfolio|build a portfolio|upload( my \w+)?|my own list|(enter|type|save|add) (in )?my( \w+)?", r"create|own list", "Your own list of shares and weights, checked like a real fund."),
    ("next", "next", "next", "What next", r"what (should i do )?next|have cash|where to (put|invest)|new ideas?|opportunit\w*|what to (buy|sell)|which (stock|share)s? .*(buy|sell)", r"cash", "Where the evidence leans most, for purchases and for sales."),
    ("ideas", "ideas", "ideas", "Ideas with proof", r"ideas?|claims?|suggest\w*", r"proof", "Shares where the proofs lean clearly one way."),
    ("gaps", "gaps", "gaps", "Gaps and stories", r"gaps?|stories|story|unusual|patterns?|pay attention|missed by|nobody|interesting|surprise me|anything new", r"odd|strange", "Things in the filings that few people have put together."),
    ("lab", "lab", "lab", "Chart lab", r"chart lab|signals?|golden cross|does .* (signal|indicator) work|indicators?", r"technical", "What 18 textbook signals did here, without a verdict on luck."),
    ("ahead", "ahead", "ahead", "What if oil moves", r"what if .*(oil|crude|brent|rupee|dollar|copper|alumini?um|rates?|yields?|market|nifty)|(oil|crude|brent|rupee|dollar|copper|alumini?um|yields?|nifty|market) .{0,30}(up|down|rises?|falls?|drops?|goes|hits|crash(es)?|crashed) .{0,12}\d|\d+ ?(%|percent) .{0,20}(oil|crude|brent|rupee|copper|market|nifty)|predict\w*|forecast .*(oil|economy|macro|gdp|inflation)|demand and supply", r"macro|scenario", "Move oil, the rupee, metals or the bond yield and see what past sensitivities say for your fund."),
    ("price", "markets", "file/{i}/chart", "Prices", r"(share |stock )?price (of|now|today)|(share|stock) price|(crude|brent|gold|silver|copper|nifty|sensex|dollar|bond|10.?year|yield|usd|bitcoin|natural gas|alumini?um|zinc|nasdaq|s&p|dow|vix)\b.{0,14}(price|now|today|level|yield|rate)?|where is|market (today|now)|markets?|commodit\w*|indices|index|currenc\w*", r"quote|level|price", "Prices of indices, commodities, currencies and shares."),
    ("day", "today", "today", "My day", r"my day|before the open|after the close|briefing|catch me up|summary|agenda|meeting", r"morning|start", "What to know before the open, during the session and after the close."),
    ("macro", "home", "home", "Macro news", r"macro( news)?|headlines|economy|world news|geopolit\w*|news", r"happening", "All macro headlines, and the ones that touch your fund."),
    ("alerts", "alerts", "alerts", "Alerts", r"alerts?|notif\w*|warn\w*|remind\w*", r"watch", "What changed in the shares and forces you follow."),
    ("sales", "sales", "sales", "Vehicle sales", r"(vehicle|car|cars|suv|truck|tractor|scooter|bike|two.?wheeler|ev|auto|motorcycle|bus|passenger|commercial) (sales|registrations?|demand|market share)|fada|vahan|market share|registrations?|how many (cars|trucks|tractors|scooters|bikes)", r"cars|trucks|tractors|scooters|monthly", "Vehicles sold to customers, by maker, beside the same months a year before."),
    ("supply", "supply", "supply", "Supply chain", r"supply chain|suppliers?|customers?|buys from|sells to|value chain|raw materials?", r"chain", "Who buys from whom, from the official supply and use tables."),
    ("sectors", "sectors", "sectors", "Sectors", r"sectors?|industr(y|ies)", r"segment", "Each sector: how it moves and what pushes it."),
    ("links", "links", "links", "Transmission", r"transmission|world map|knock.?on|chain reaction|what affects what", r"map", "How one force reaches one industry, drawn."),
    ("news", "news", "news", "News flow", r"news ?flow|exchange filings today|all news|press", r"feed", "Every headline and filing as it arrives."),
    ("houses", "houses", "houses", "Fund houses", r"fund houses?|amcs?|hdfc mf|icici pru|skill map|which (fund|house) is best|best funds?|mutual funds?", r"houses?|managers?", "Every fund house, what it owns and how its bets did."),
    ("money", "money", "money", "Smart money", r"smart money|(what|which|did|have|are|were) .{0,24}(funds?|others|managers|houses) .{0,8}(buy|buying|bought|sell|selling|sold)|fund managers? (buy|sell)\w*|bulk deals?|block deals?", r"institutions", "What funds bought and sold, month by month."),
    ("boat", "boat", "boat", "Same boat", r"same boat|similar funds?|overlap|look alike|alike", r"common", "Funds whose portfolios look most like yours."),
    ("screen", "screen", "screen", "Find companies", r"find (me )?(companies|stocks|shares)|filter|screen(ing)? (for|stocks)|companies with|stocks with|list of (stocks|companies)", r"filter", "Set the figures you want and get the companies that have them."),
    ("stocks", "stocks", "stocks", "All stocks", r"all (stocks|shares|companies)|nifty 500 list", r"universe", "Every company we cover."),
    ("library", "library", "library", "Library", r"library|search (for )?(a )?word|find (a )?(word|phrase|article)|articles?|who said|mention\w*", r"search", "Type a word and get the pages of calls, reports and articles that hold it."),
    ("sources", "sources", "sources", "Sources", r"sources?|where (does|do|is) .*(data|figures|numbers) (come )?from|data from|how (old|fresh)", r"data", "Where every figure comes from, and how old it is."),
    ("excel", "excel", "excel", "Excel", r"excel|spreadsheets?|download|export|csv", r"file", "Any table as an Excel file."),
    ("skill", "houses/skill", "houses/skill", "Skill map", r"skill( map)?|who is good|best manager", r"skill", "How often each manager's largest bets paid, over a stated past period."),
    ("journal", "trade/journal", "trade/journal", "Trade journal", r"journal|diary|write down|my notes|why i bought", r"notes?", "Your own reasons for each trade, kept for later."),
]
FORCE = {"oil": r"oil|crude|brent|petrol|diesel|jet fuel", "gulf": r"gulf|hormuz|iran|red sea|shipping|middle east|war", "rupee": r"rupee|dollar|usd|currency", "metals": r"metals?|copper|alumini?um|steel|zinc", "rates": r"(interest |repo )?rates?|rbi|bonds?|yields?|emi", "magnets": r"magnets?|rare earths?|china", "electric": r"electric|evs?|batter(y|ies)|charging", "rules": r"emission|cafe|bharat ncap|scrappage|safety rules?|ethanol|e20", "rain": r"rain|monsoon|rural|farm(ers?)?|crops?", "taxcut": r"gst|tax cut", "tariffs": r"tariffs?|trump|class 8|exports? to (the )?us"}
PRICE = [("m:NIFTY50", r"nifty( 50)?|market"), ("m:BRENT_FUT", r"brent|crude|oil"), ("m:GOLD_FUT", r"gold"), ("m:SILVER_FUT", r"silver"), ("m:COPPER_FUT", r"copper"), ("m:USDINR", r"rupee|dollar|usd"), ("m:SENSEX", r"sensex")]
ALIAS = {"indigo": "INDIGO", "interglobe": "INDIGO", "mahindra": "M&M", "m and m": "M&M", "m&m": "M&M", "maruti": "MARUTI", "suzuki": "MARUTI", "maruti suzuki": "MARUTI", "tvs": "TVSMOTOR", "bajaj": "BAJAJ-AUTO", "bajaj auto": "BAJAJ-AUTO", "royal enfield": "EICHERMOT", "eicher": "EICHERMOT", "ola": "OLAELEC", "hero": "HEROMOTOCO", "zomato": "ETERNAL", "swiggy": "SWIGGY", "adani ports": "ADANIPORTS", "concor": "CONCOR", "ashok": "ASHOKLEY", "hyundai": "HYUNDAI", "ather": "ATHERENERG", "jlr": "TMPV", "jaguar": "TMPV", "tata motors cars": "TMPV", "tata motors trucks": "TMCV", "tata motors": None, "tata": None, "tcs": "TCS", "ril": "RELIANCE", "ola electric": "OLAELEC", "reliance": "RELIANCE", "hdfc bank": "HDFCBANK", "icici bank": "ICICIBANK", "sbi": "SBIN", "airtel": "BHARTIARTL"}
GO = re.compile(r"^(please )?(can you |could you )?(open|show me|show|take me to|go to|bring up|goto|get me|pull up|where is|where are|where can i (find|see)|find)\b")


HOW = [(r"\bhow (do|can|to) ?i? ?(change|switch|pick|choose) (my |the |a |another )?(fund|manager|house)s?\b", "Press Change fund at the top of any page, or type it here, for example: switch to HDFC transportation.", [["fund", "Portfolio page"]]), (r"\b(dark|light|night) (mode|theme)|\btheme\b", "The gear at the top right holds the light and dark look.", []), (r"^(go |how do i go )?back$|\bgo back\b", "The two arrows beside the site's name take you back and forward.", []), (r"\bprint\b", "Press Ctrl and P to print the page you are on. Tables can also be saved for Excel.", [["excel", "Excel"]]),
       (r"\b(log ?in|sign ?(in|up)|password|register)\b", "Nothing here needs a sign-in to look around. Saving your own lists online needs the code you were given.", [["book", "Draft portfolio"]]), (r"\b(slow|not working|broken|error|bug)\b", "Press the reload button of your browser first. If a panel still shows an error, it names the panel that failed.", [["stuck", "Common questions"]]),
       (r"\b(fiis?|fpis?|foreign (money|flows?|investors?|funds)|diis?)\b", "FLOWS", [["home/t/flows", "Foreign money"], ["drivers/f/rates", "Bonds and rates"]])]


def clean(q):
    q = re.sub(r"\b(?!(?:what|that|it|who|today|model|let|here|there|how|where|when|he|she)')(\w{3,})'s\b", r"\1", (q or "").replace("’", "'").replace("₹", " rs "), flags=re.I).replace("'", "")      # "Eicher's plan" names Eicher
    return re.sub(r"\s+", " ", re.sub(r"[^\w&%./+\-| ]", " ", q)).strip()[:240]


def vocab():
    """Every word the topic rules listen for, so a slip of the finger can be put right."""
    out = set()
    for *_, strong, weak, _ in TOPICS:
        for a in re.split(r"[|()]", re.sub(r"\\[bdw]\*?|\\.|\[[^\]]*\]|\{[^}]*\}|[?*+.]", " ", strong + "|" + weak)):
            out |= {w for w in a.lower().split() if len(w) > 3 and w.isalpha()}
    for r in FORCE.values():
        out |= {w for w in re.findall(r"[a-z]{4,}", r)}
    return out | {"competitors", "management", "recommend", "volatility", "correlation", "valuation", "sensitivity", "governance", "competition", "manipulation", "suspicious", "protection", "opportunity", "commodities", "industries", "subscription", "prospectus", "portfolio", "performance", "improve", "increase", "decrease", "percent", "sharpe", "tractors", "scooters", "hedging", "insurance", "switch", "motorcycle", "quarterly", "statement", "balance", "transmission", "calculate", "analysis", "technical"}


VOC = vocab()


def firms(con, key):
    """alias in small letters -> [isin, ...]; companies of the fund's category win when several share a name."""
    import front as F

    def build():
        rows, A = F.names(con, key)["rows"], {}
        sym = {r[0]: r for r in rows if r[0]}
        first = {}
        known = {clean(r[1]).lower() for r in rows if r[0] and " " not in r[0]}
        for s, n, i, seg, mine in rows:
            n = clean(n).lower()
            if s and (sym[s][2] != i or " " in s and n in known):              # an old code of the same company
                continue
            w = n.split()
            for a in {n, " ".join(w[:2]), " ".join(w[:3])}:
                if len(a) > 3 and a not in STOP or len(a) == 3 and a == n and a not in STOP | VOC | {"bse", "mcx"}:      # ITC; the two exchanges are usually meant as exchanges
                    A.setdefault(a, []).append((mine, i))
            if w and len(w[0]) > 3 and w[0] not in STOP | VOC | PLAIN:
                first.setdefault(w[0], []).append((mine, i))
        for a, L in first.items():
            m = [x for x in L if x[0]]
            if len(L) == 1 or len(m) == 1:
                A.setdefault(a, []).append((m or L)[0])
        out = {a: ([i for m, i in L if m] or [i for _, i in L]) for a, L in A.items()}
        for a, s in ALIAS.items():
            if s is None:
                out[a] = [i for x, i in ((r, r[2]) for r in rows) if x[4] and clean(x[1]).lower().startswith(a)] or out.get(a, [])
            elif s in sym:
                out[a] = [sym[s][2]]
        return {"by": {a: list(dict.fromkeys(L)) for a, L in out.items() if L}, "sym": {s: r[2] for s, r in sym.items()}, "row": {r[2]: r for r in rows}, "w": sorted({w for a, L in out.items() if any(r in L for r in [x[2] for x in rows if x[4]]) for w in a.split() if len(w) > 3} - STOP)}
    return B.mem(("guidefirms", OWN, key), build)


def mend(q, F):
    """Puts slips right, a word at a time, and says which. Ordinary words are left alone."""
    out, fixed = [], []
    known = STOP | VOC | set(F["w"])
    allw = {w for a in F["by"] for w in a.split()}
    for w in q.split():
        l = w.lower()
        if len(l) < 4 or not l.isalpha() or l in known or l in allw or l.upper() in F["sym"] or l.rstrip("s") in known or l + "s" in known:
            out.append(w)
            continue
        near = lambda W: [x for x in difflib.get_close_matches(l, W, 3, .8) if x[0] == l[0]]                # a slip rarely hits the first letter; "meaning" is not "earning"
        m = near(F["w"]) or near(sorted(VOC | {x for x in STOP if len(x) > 4}))
        out.append(m[0] if m else w)
        if m:
            fixed.append([w, m[0]])
    return " ".join(out), fixed


def find_firms(q, F):
    """Companies named in the sentence, in order, and the sentence without them. A symbol that is also an ordinary word counts only in capitals."""
    low, hits = " " + q.lower() + " ", []
    for a in sorted(F["by"], key=len, reverse=True):
        k = low.find(" " + a + " ")
        if k >= 0:
            hits.append((k, F["by"][a], a))
            low = low[:k] + " " + "\x00" * len(a) + " " + low[k + len(a) + 2:]
    for m in re.finditer(r"(?<![\w&-])[\w&-]{2,14}(?![\w&-])", q):
        s = m[0].upper()
        if s in F["sym"] and low[m.start() + 1] != "\x00" and (m[0].isupper() and not q.isupper() and m[0].lower() not in VOC or len(s) > 3 and m[0].lower() not in STOP | VOC):
            hits.append((m.start(), [F["sym"][s]], m[0].lower()))
            low = low[:m.start() + 1] + "\x00" * len(s) + low[m.start() + 1 + len(s):]
    return sorted(hits), re.sub(r"\s+", " ", low.replace("\x00", "")).strip()


def offer_of(low, H):
    """The new listing a sentence names. Its first word is enough beside a word such as IPO; without one, two words, and more of them than any listed company matches."""
    import ipo
    W, best = set(low.split()), []
    for z in ipo.book()["live"]:
        N = [w for w in clean(z["name"]).lower().split() if len(w) > 2 and w not in ("india", "the", "and")]
        k = sum(w in W for w in N)
        if N and N[0] in W and N[0] not in STOP:
            best.append((k, k == len(N), z["open"] or "", z))
    k, _, _, z = max(best, key=lambda x: x[:3], default=(0, 0, 0, None))
    asked = re.search(r"\bipos?\b|grey market|\bgmp\b|prospectus|new listing|share offer", low)
    return z if k and (asked and (k > 1 or not H) or k > max([1, *(len(h[2].split()) for h in H)])) else None


RX = [(t, re.compile(rf"\b(?:{t[4]})(?!\w)"), re.compile(rf"\b(?:{t[5]})\b")) for t in TOPICS]


def score(q, co):
    """Topics the sentence points at, best first. Longer strong matches count for more."""
    out = []
    for n, (t, s, w) in enumerate(RX):
        S = {m[0].strip() for m in s.finditer(q) if m[0].strip()}
        v = sum(3 + min(3, len(x.split()) - 1) for x in S) + len({m[0] for m in w.finditer(q)})
        if v and co and t[2] and "{i}" in t[2]:
            v += 2
        if v and co and not (t[2] and "{i}" in t[2]):
            v -= 1
        if v > 0:
            out.append((v, -n, t))
    return [x[2] for x in sorted(out, key=lambda x: x[:2], reverse=True)], max([x[0] for x in out], default=0)


def fund_of(con, key, q):
    """The fund, house or manager named after 'switch to' or before 'fund'."""
    import rivals as R
    SHORT = {"absl": "aditya birla sun life", "ppfas": "parag parikh", "icici": "icici prudential", "mo": "motilal oswal", "abslmf": "aditya birla sun life", "transport": "transportation", "logistics": "logistics"}
    skip = {"fund", "funds", "the", "to", "switch", "my", "mutual", "show", "me", "plan", "scheme", "of", "manager", "change", "use", "look", "at", "mf", "please", "and", "house", "pick", "choose", "open", "fundmanager", "from", "for", "a", "different", "another", "other"}
    want = [w for x in clean(q).lower().split() for w in SHORT.get(x, x).split() if w not in skip and len(w) > 1]
    if not want:
        return None
    L = R.P.desk_list(con)
    cat = next((s["category"] for s in L["schemes"] if s["key"] == key), None)
    hit = lambda name: all(any(t.startswith(w[:12]) or len(w) > 4 and difflib.SequenceMatcher(None, t, w).ratio() >= .84 for t in name) for w in want)
    S = [(s["category"] == cat, s["held"], s["size"] or 0, s["key"], s["name"]) for s in L["schemes"] if hit(clean(s["name"]).lower().split())]
    P = [(1, 1, p["size"] or 0, p["key"], p["name"]) for p in L["people"] if len(want) > 1 and hit(clean(p["name"]).lower().split())]
    X = sorted(P, reverse=True) + sorted(S, reverse=True)
    return X and {"key": X[0][3], "name": X[0][4], "n": len(X), "more": [[x[3], x[4]] for x in X[1:4]]} or {"key": None, "name": " ".join(want)}


def pct_(q):
    """The per cent and its direction: 'sales fall 5%' -> -5."""
    m = re.search(r"([+-]?\d+(?:\.\d+)?) ?(?:%|percent|per cent|pc|pct)", q)
    if not m:
        return None
    v = float(m[1])
    return -v if v > 0 and re.search(r"\b(down|falls?|fell|drops?|dropped|decreas\w*|dec|lower|cuts?|lose|less|declines?|shrinks?|reduc\w*)\b", q) else v


def sg(v, d=1):
    return f"{'+' if v > 0 else '−' if v < 0 else ''}{abs(v):,.{d}f}"


def dot(s):
    s = s.strip()
    return s if s[-1:] in ".?!" else s + "."


def two(s, n=2):
    """The first n sentences of a longer text."""
    return " ".join(re.split(r"(?<=[.?!]) +(?=[A-Z₹])", (s or "").strip())[:n])


def beside(con, ids, names):
    """Two companies on the same few figures, the reading of this site last."""
    import company as C
    import reading as X
    U, E = C.universe(con), X.every(con)
    a, b = (U.get(i) or {} for i in ids)
    num = lambda x, u: f"{x:,.1f}{u}" if u else f"{x:,.1f}"
    out = [f"{t}: {names[0]} {num(a[k], u)}, {names[1]} {num(b[k], u)}." for t, k, u in (("Price to a year's earnings", "pe", ""), ("Sales growth in the last quarter", "yoy", "%"), ("Return on capital", "roce", "%"), ("Share price over a year", "y1", "%")) if a.get(k) is not None and b.get(k) is not None]
    w = [(E.get(i) or {}).get("word") for i in ids]
    return [" ".join(out)] + ([f"This site's six questions say: {names[0]}, {w[0].lower()}; {names[1]}, {w[1].lower()}. Prices are the last close, sales as filed."] if all(w) else []) if out else [f"{names[0]} and {names[1]} go through the same checks."]


def across(con, key, f, v):
    """What one change does to the profit of the fund's largest holdings: the sum of assume.py, nothing predicted."""
    import assume as A
    L = [(r["name"], 100 * (A.after(r, **{f: v})[2] / r["np"] - 1)) for r in A.category(con, key)["rows"] if r["w"] and r["np"] > 0][:5]
    what = {"u": f"sell {abs(v):g}% {'more' if v > 0 else 'less'} at the same prices", "p": f"{'raise' if v > 0 else 'cut'} their prices by {abs(v):g}%", "m": f"pay {abs(v):g}% {'more' if v > 0 else 'less'} for materials"}[f]
    return [f"If your largest holdings {what}, a year's net profit changes like this: " + ", ".join(f"{n} {g:+.0f}%" for n, g in L).replace("-", "\u2212") + ".", "Worked out from the last four filed quarters. Materials move with volume; staff, interest and depreciation stay. It is a sum, not a forecast."] if L else ["Here is what that does to the profit of every company you hold."]


def firm_fact(con, key, i, name, t, q):
    """One or two sentences about one company, taken from the page the reader is sent to. Returns (sentences, address, slider settings)."""
    import front as F
    import reading as X
    if t == "assume":
        import assume as A
        o, v = A.page(con, key, i).get("one"), pct_(q)
        if not o or o.get("why"):
            return [f"There is no full year of accounts for {name} to work with."], None, None
        z = o.get("z")
        o = {**o, "s": o["sales"], "z": [z["mat"], z["staff"], z["other"]] if z else None}
        f = "m" if re.search(r"material|commodit|input|steel|copper", q) else "w" if re.search(r"\b(costs?|wages?|staff)\b", q) else "p" if re.search(r"\bprices?\b", q) and not re.search(r"sales|volume|revenue", q) else "u"
        v = v if v is not None and -40 <= v <= 40 else 10
        s1, _, n1 = A.after(o, **{f: v})
        what = {"u": "sells {} at the same prices", "p": "{} prices", "m": "pays {} for all its materials", "w": "has {} other costs"}[f].format({"u": f"{abs(v):g}% {'more' if v > 0 else 'less'}", "p": f"{'raises' if v > 0 else 'cuts'} its", "m": f"{abs(v):g}% {'more' if v > 0 else 'less'}", "w": f"{abs(v):g}% {'higher' if v > 0 else 'lower'}"}[f]) + (f" by {abs(v):g}%" if f == "p" else "")
        said = [f"If {name} {what}, {f"a year's sales go from ₹{o['s']:,.0f} crore to ₹{s1:,.0f} crore and" if round(s1) != round(o['s']) else "a year's"} net profit{'' if round(s1) != round(o['s']) else ' goes'} from ₹{o['np']:,.0f} crore to ₹{n1:,.0f} crore" + (f", {sg(100 * (n1 / o['np'] - 1), 0)}%." if o["np"] > 0 else "."), "Materials move with volume; staff, interest and depreciation stay where they are. You can move every part yourself."]
        return said, None, {"as.u": 0, "as.p": 0, "as.m": 0, "as.w": 0, f"as.{f}": v}
    if t == "held":
        h = (F.what(con, key, i) or {}).get("held") or {}
        riv = [x for x in h.get("riv") or [] if x[1]]
        return [f"You hold {h['me']:.2f}% of the fund in {name}, and the benchmark {h['b']:.2f}%." if h.get("me") else f"You do not hold {name}" + (f". The benchmark holds {h['b']:.2f}%." if h.get("b") else ", and neither does your benchmark."), "Your rivals: " + ", ".join(f"{a} {b:.1f}%" for a, b in riv) + "." if riv else ""], f"file/{i}/owners", None
    if t == "season":
        d = con.execute("SELECT min(event_date) FROM catalyst_calendar WHERE isin = ? AND kind = 'results' AND event_date >= ?", (i, T.now().date().isoformat())).fetchone()[0]
        return [f"{name} has told the exchange that its board meets on results on {T.day(d)}." if d else f"{name} has not told the exchange a date for its next results yet."], f"file/{i}/numbers", None
    if t == "cash":
        import proof as Q
        p = next((p for p in Q.page(con, key, i).get("parts") or [] if p["id"] == "cash"), None)
        V = vendor(con, i, "Cash from Operating Activity", 2)
        L = [f"{name}'s operations {'brought in' if V[0][1] >= 0 else 'used up'} ₹{abs(V[0][1]):,.0f} crore of cash in the year to {T.day(V[0][0])}, against {'−' if V[1][1] < 0 else ''}₹{abs(V[1][1]):,.0f} crore the year before."] if len(V) > 1 else []
        L += [z for z in p["points"] if z.startswith("After what it spent")] if p else []
        return L or [f"We hold too few yearly accounts of {name}."], f"file/{i}/proof", None
    if t in ("why", "macro", "news"):
        n = (F.what(con, key, i) or {}).get("now") or {}
        w = (n.get("why") or [None])[0]
        return [n["say"], f"{w['label']}, {w['when']}: {dot(w['text'])}"] if n.get("say") and w else [n["say"], "Nothing was filed or printed that explains it."] if n.get("say") else [], None, None
    if t in ("read", "proof", "next", "ideas"):
        r = X.one(con, key, i)
        if not r.get("line"):
            return [f"There is no reading on {name}: {r['why']}"] if r.get("why") else [], None, None
        s = next((s for s in r["six"] if s["key"] == ("price" if t == "proof" else "business")), None)
        if t == "proof" and s and re.search(r"p/?e\b|valu|multiple|worth|expensive|cheap", q):
            return [s["text"]], None, None
        return [f"{r['word']}. {r['line']}", s["text"] if s else ""], None, None
    if t == "price":
        n = (F.what(con, key, i) or {}).get("now") or {}
        return [f"{name} closed at ₹{n['close']:,.0f} on {T.day(n['on'])}, {sg(n['day'])}% on the day and {sg(n['month'])}% over a month."] if n.get("close") and n.get("month") is not None else [], None, None
    if t == "factors":
        L = (F.what(con, key, i) or {}).get("drivers") or []
        k = next((k for k, rx in FORCE.items() if re.search(rf"\b(?:{rx})\b", q)), None)
        x = [d for d in L if d["id"] == k]
        W = {"rise": "It gains when this rises", "fall": "It gains when this falls", "up": "It gains when this rises", "down": "It gains when this falls"}
        return [f"{d['name']}: {d['say'][:1].lower() + d['say'][1:].rstrip('.')}. {W[d['side']]}." if d["side"] in W else f"{d['name']}: {d['say'].rstrip('.')}." for d in (x or L[:2])] or [f"We hold no link between {name} and that force."], None, None
    if t == "numbers":
        s = next((s for s in X.one(con, key, i).get("six", []) if s["key"] == "business"), None)
        return [s["text"]] if s else [], None, None
    if t == "chart":
        s = next((s for s in X.one(con, key, i).get("six", []) if s["key"] == "chart"), None)
        return [s["text"]] if s else [], None, None
    if t == "owners" and re.search(r"promoter|pledg", q):
        r = con.execute("SELECT promoter_holding_pct, shp_quarter, pct_promoter_shares_pledged FROM pledge_snapshot WHERE isin = ? AND promoter_holding_pct IS NOT NULL ORDER BY announced_at DESC LIMIT 1", (i,)).fetchone()
        if r and r[0] < .05:
            return [f"{name} has no promoter: the whole company is held by institutions and the public ({T.day(r[1])})."], None, None
        return ([f"Promoters held {r[0]:.1f}% of {name} on {T.day(r[1])}." + (f" {r[2]:.1f}% of those shares were pledged." if r[2] else " None of it was pledged." if r[2] == 0 else "")] if r else [f"Promoters held {v[0][1]:.1f}% of {name} on {T.day(v[0][0])}." if (v := vendor(con, i, "Promoters")) else f"{name} files no promoter holding."]), None, None
    if t == "owners":
        s = next((s for s in X.one(con, key, i).get("six", []) if s["key"] == "managers"), None)
        h = (F.what(con, key, i) or {}).get("held") or {}
        return [s["text"] if s else "", f"You hold {h['me']:.2f}%, the benchmark {h['b']:.2f}%." if h.get("me") is not None and h.get("b") is not None else ""], None, None
    if t == "calls":
        import calls
        o = calls.page(con, key, i).get("one")
        return [two(o["say"], 3)] if o and o.get("say") else [f"We hold no call of {name} that can be measured."], None, None
    if t == "checks":
        import checks
        o = checks.page(con, key, i).get("one")
        if not o:
            return [f"We hold too few yearly accounts of {name} to check."], None, None
        H = [x for x in o["list"] if x.get("hit")]
        return [f"{len(H)} of {o['of']} checks are lit for {name}. A light is a question to ask, not proof of anything wrong." if H else f"None of the {o['of']} checks is lit for {name}.", H[0]["t"] if H else ""], None, None
    if t == "quant":
        import quant
        o = quant.page(con, key, i, chart=False)
        W = {"for": "The mathematics leans for it", "against": "The mathematics leans against it", "split": "The mathematics does not lean either way"}
        return [W.get(o.get("verdict"), "Six measures of the share beside your fund") + ".", two(o["votes"][0][2], 1) if o.get("votes") else ""], None, None
    return [], None, None


def did(x):
    """What a rival did in one share: X sold all, N bought for the first time, else more or less of it."""
    return "sold all of" if x[3] == "X" else "newly bought" if x[3] == "N" else "bought more" if x[6] > 0 else "sold some"


def vendor(con, i, line, n=1):
    """The newest yearly or quarterly figures of one line on the company's saved Screener page: [(period end, value)]."""
    return con.execute("SELECT period_end, value FROM vendor_fundamentals_snapshot WHERE isin = ? AND line_item = ? AND value IS NOT NULL AND snapshot_date = (SELECT max(snapshot_date) FROM vendor_fundamentals_snapshot WHERE isin = ? AND line_item = ?) ORDER BY period_end DESC LIMIT ?", (i, line, i, line, n)).fetchall()


def fund_fact(con, key, t, q):
    """The same for a question about the fund, the market or the site."""
    import front as F
    import rivals as R
    if t == "money":
        r = F.day_(con, key)
        w = [x for x in clean(q).lower().split() if len(x) > 2 and x not in STOP]
        L = [x for x in r["rivals"] if any(p in w for p in clean(x[0]).lower().split() if len(p) > 3)][:4]
        if L:
            return [f"{L[0][0]}'s largest trades in the newest file: " + "; ".join(f"{did(x)} {x[2]}, about ₹{abs(x[6]):,.0f} crore" for x in L) + "."], "rivals"
        L = [x for x in r["rivals"]][:3]
        return [f"Among your rivals' latest trades: " + "; ".join(f"{x[0]} {did(x)} {x[2]}" for x in L) + "."] if L else [], None
    if t in ("rivals", "fund"):
        r = R.versus(con, key)
        me = next((f for f in r.get("funds", []) if f["me"]), None)
        if not me:
            return [], None
        if t == "fund":
            m = r["months"][-1]
            W = sorted(((w, r["rows"][int(n)]) for n, w in r["w"][me["key"]].get(m, {}).items()), key=lambda x: -x[0])[:3]
            return [f"{me['full']} runs ₹{me['size']:,} crore ({me['size_on']}, {me['size_src']}). Its three largest shares in the {T.day(m + '-01')[2:]} file: " + ", ".join(f"{x[1]} {w:.1f}%" for w, x in W) + "."] if W else [], None
        g = lambda f, k: (f.get("ret") or {}).get(k, (f.get("ret") or {}).get(str(k)))
        a, b = g(me, 3), g(r["bench"], 3)
        L = sorted((g(f, 3) for f in r["funds"] if g(f, 3) is not None), reverse=True)
        k = 1 + sum(x > a for x in L) if a is not None else 0
        a1, b1 = g(me, 1), g(r["bench"], 1)
        return [f"Over one year to {r['ret_on']} {me['name']} earned {a1:.1f}% and the benchmark {b1:.1f}%." if None not in (a1, b1) else "", f"Over three years it earned {a:.1f}% a year against {b:.1f}%, number {k} of {len(L)} funds in its category." if None not in (a, b) else ""], None
    if t == "list":
        import shortlist
        r = shortlist.page(con, key)
        L = [x for x in r["rows"] if x["st"] == "on"]
        s = lambda side: ", ".join(x["name"] for x in L if x["side"] == side)
        return [f"It likes {s('watch')}.", f"It would avoid {s('avoid')}."] if L else [], None
    if t == "sales":
        import sales
        r = sales.page(con, key)
        w = next((k for k in r["kinds"] if re.search({"PV": r"\bcars?\b|suv|passenger", "2W": r"two.?wheel|bikes?|scooters?|motorcycles?", "CV": r"trucks?|commercial|bus", "3W": r"three.?wheel|rickshaw", "TRAC": r"tractors?", "CE": r"construction"}.get(k["k"], "$^"), q)), None)
        return [f"{x['name']}: {x['sold']:,} sold in the three months to {r['month']}, {sg(x['grew'])}% on the same months a year before." for x in ([w] if w else r["kinds"][:3])], None
    if t in ("price", "bond"):
        if re.search(r"bond|10.?year|yield|g-?sec|repo", q):
            import bonds
            r = bonds.rates(con)
            return [f"India's 10-year yield is {r['now']:.2f}% on {r['on']}, {abs(r['y1']):.2f} points {'higher' if r['y1'] > 0 else 'lower'} than a year before.", f"The RBI's repo rate is {r['repo']['now']:.2f}%, set on {r['repo']['on']}."], "drivers/f/rates"
        P = F.page1(con, key, None)["prices"]
        if re.search(r"transport|\bauto\b|metal|\bit\b|bank|pharma|realty|energy|midcap|smallcap|next 50|500|\bvix\b", q):
            W = [w for w in q.split() if len(w) > 1 and w not in STOP | {"nifty", "index", "price", "level"}]
            z = max(P["nse"], key=lambda x: (sum(any(t.startswith(w[:9]) for t in x["name"].lower().split()) for w in W), -len(x["name"])))
            if sum(any(t.startswith(w[:9]) for t in z["name"].lower().split()) for w in W) >= 1:
                return [f"{z['name']} closed at {z['last']:,.0f} on {T.day(z['at'])}, {sg(z['chg'], 2)}% on the day and {sg(z['month'])}% over a month."], None
        A = {x["key"]: x for g in ("goods", "india", "money", "world") for x in P[g]}
        k = next((A[k] for k, rx in PRICE if re.search(rf"\b(?:{rx})\b", q) and k in A), None) or next((x for x in A.values() if x["name"].lower() in q), None)
        return ([f"{k['name']} is at {k['last']:,.{k['dp']}f}, {sg(k['chg'], 2)}% on the day and {sg(k['month'])}% over a month. Price of {T.day(k['on'])}."] if k and k.get("chg") is not None and k.get("month") is not None else []), None
    if t == "season":
        C = F.day_(con, key).get("calendar", [])
        return ["Next dates: " + "; ".join(f"{c[3]} on {c[0]} ({c[4]})" for c in C[:4]) + "."] if C else [], None
    if t in ("why", "day", "macro"):
        D = F.day_(con, key)
        L = sorted((r for r in D["rows"] if r[6] is not None and r[5]), key=lambda r: -abs(r[6]))[:3]
        return [f"On {D['on']} the largest moves among your holdings were " + ", ".join(f"{r[2]} {sg(r[6])}%" for r in L) + "."] if L else [], None
    if t in ("read", "next", "ideas"):
        r = F.readings(con, key, None)
        buy = [x["name"] for x in r["rows"] if x["case"] == "buy"][:4]
        sell = [x["name"] for x in r["rows"] if x["case"] == "sell" and x.get("me")][:3]
        return [f"The six questions lean towards buying {', '.join(buy)}." if buy else "Nothing has a case to buy today.", f"Among your holdings they lean towards selling {', '.join(sell)}." if sell else ""], None
    if t == "trades":
        import trades
        r = trades.page(con, key)
        W = {"buy": "buy", "add": "buy more of", "trim": "cut", "sell": "sell"}
        L = [f"sell {x['out']['name']} and buy {x['in']['name']}" if x["act"] == "switch" else f"{W[x['act']]} {x['name']}" for x in r.get("trades", [])]
        k = r.get("skill")
        return [f"The model found {len(L)} trades for this fund: {'; '.join(L[:4])}{' and more' if len(L) > 4 else ''}." if L else "No trade had enough separate reasons behind it this week.",
                f"On the past, the shares it ranked lowest beat the Nifty 500 {k['bands'][-1]['won']:.0f}% of the time, those it ranked highest {k['bands'][0]['won']:.0f}%. It is better at what to sell, and not proven." if k else ""], None
    if t == "calls":
        import calls
        r = calls.page(con, key)
        L = [x["name"] for x in r["rows"] if x["v"] == "less" and x["w"] > 0][:4]
        return [f"Of the companies you hold, these chiefs sounded less sure than usual on their last call: {', '.join(L)}." if L else "No chief of a company you hold sounded clearly less sure than usual."], None
    if t == "checks":
        import checks
        r = checks.page(con, key)
        L = [x for x in r["rows"] if x["w"] > .02][:3]
        return ["Most lights among your holdings: " + ", ".join(f"{x['name']} ({x['n']} of {x['of']})" for x in L) + ". A light is a question, not proof."] if L else [], None
    if t == "ranks":
        import ranks
        r = ranks.page(con, key)
        if not r["found"]:
            return [r["why"]], None
        w = [x for x in clean(q).lower().split() if len(x) > 2]
        m = next((f for f in r["funds"] if not f["me"] and any(p in w for p in f["name"].lower().split() if len(p) > 3)), r["funds"][r["me"]])
        n = {s: sum(f["ret"][s] is not None for f in r["funds"]) for s in m["rank"]}
        if re.search(r"\b(best|top|first|leading|highest)\b", q.lower()):
            lead = [(w, max((f for f in r["funds"] if f["ret"][s] is not None), key=lambda f: f["ret"][s])) + (s,) for s, w in (("3m", "three months"), ("1y", "a year"), ("3y", "three years")) if n.get(s, 0) > 1]
            return [("Among funds of your kind the first is " + T.joined([f"{f['name']} over {w} ({f['ret'][s]:+.1f}%{' a year' if s == '3y' else ''})" for w, f, s in lead]) + ".").replace("-", "−")], None
        L = [f"{ranks.nth(m['rank'][s])} of {n[s]} over {w} ({m['ret'][s]:+.1f}%{' a year' if s in ('3y', '5y') else ''})" for s, w in (("1m", "a month"), ("1y", "a year"), ("3y", "three years"), ("5y", "five years")) if m["rank"].get(s) and n[s] > 1]
        say = f"{'The' if m['me'] else m['name'] + chr(39) + 's'} NAV was ₹{m['nav']:,.4f} on {m['on']}" + (f", {m['day']:+.2f}% on the day." if m["day"] is not None else ".")
        return [say.replace("-", "−") + (f" Among funds of {'your' if m['me'] else 'the same'} kind it is {T.joined(L)}.".replace("-", "−") if L else "")], None
    if t == "ipo":
        import ipo
        r = ipo.page(con, key)
        L = [z for z in r.get("live", []) if z["state"] in ("open", "coming")]
        now, soon = ([z for z in L if z["state"] == k] for k in ("open", "coming"))
        names = lambda A: ", ".join(z["name"] for z in A[:5])
        return [(f"Open now: {names(now)}." if now else "No main-board offer is open today.") + (f" Coming: {names(soon)}, the first on {T.day(min(z['open'] for z in soon))}." if soon else " None is announced.")], None
    if t == "ahead":
        import whatif
        r = whatif.page(con, key) if hasattr(whatif, "page") else None
        me = next((f for f in (r or {}).get("funds", []) if f["me"]), None)
        n = next((n for n, x in enumerate((r or {}).get("forces", [])) if re.search({"brent": r"oil|crude|brent", "usdinr": r"rupee|dollar", "nifty500": r"market|nifty", "aluminium": r"alumini?um", "copper": r"copper", "in10y": r"yield|bond|rates?"}.get(x["id"], "$^"), q)), None)
        if not me or n is None:
            return [], None
        f, o, v = r["forces"][n], me["own"][n], pct_(q)
        if f["pt"] or v is None:
            return [], None
        if f["id"] == "usdinr" and re.search(r"\b(rupee|inr)\b", q) and not re.search(r"\b(dollar|usd)\b", q):      # the gauge is rupees for a dollar
            return [f"Over the last {r['weeks']} weeks a rupee {abs(v):g}% {'weaker' if v < 0 else 'stronger'} went with about {sg(-v * o['b'])}% in your fund, everything else held still." + ("" if o["sure"] else " That link is too weak to rely on.")], None
        return [f"Over the last {r['weeks']} weeks a move of {sg(v, 0)}% in {f['name'][:1].lower() + f['name'][1:] if f['id'] != 'nifty500' else f['name']} went with about {sg(v * o['b'])}% in your fund, everything else held still." + ("" if o["sure"] else " That link is too weak to rely on.")], None
    return [], None


def page(con, key, q, c=None, t=None):
    raw = clean(q)
    if not raw:
        return {"found": True, "say": [], "go": []}
    F = firms(con, key)
    text, fixed = mend(raw, F)
    H, rest = find_firms(text, F)
    low = text.lower()
    jump = bool(GO.search(low))
    if re.fullmatch(r"(hi|hello|hey|thanks|thank you|ok|okay|good morning|namaste|yo)( .{0,12})?", low):
        return {"found": True, "say": ["Ask about a company, your fund, a rival, the market or an outside force. I answer from this site and open the page."], "go": [], "c": c, "t": t}
    if re.search(r"what can (you|i)|how (do|does) (you|this|it) work|who are you|^help$", low) and not H:
        return {"found": True, "say": ["Type what you want to do in your own words. You get a short answer from the figures on this site and the page that shows it."], "go": [["stuck", "Common questions"], ["library", "Search every document"]], "c": c, "t": t}
    for rx, said, go in HOW:
        if re.search(rx, low) and not H:
            if said == "FLOWS":
                import bonds
                f = bonds.flows(con)
                w = lambda v: f"{'bought' if v > 0 else 'sold'} ₹{abs(v):,} crore of shares"
                said = f"Foreign funds {w(f['f'])} net on {T.day(f['on'])}, and Indian institutions {w(f['d'])}. In {f['month']} so far, over {f['n']} sessions, foreign funds {w(f['mf'])} net." if f else "Foreign buying and selling by day is on this page."
            return {"found": True, "say": [said], "go": go, "c": c, "t": t}
    z = offer_of(low, H)                                                       # one new listing by name
    if z:
        d, g = z["deep"] or {}, z["g"]
        say = [f"{z['name']}: {'opens ' + T.day(z['open']) if z['state'] == 'coming' else 'open until ' + T.day(z['close']) if z['state'] == 'open' else 'closed ' + T.day(z['close']) if z['state'] == 'closed' else 'listed ' + T.day(z['listed'])}, ₹{z['price']:,.0f} a share." + (f" Of ₹{d['total']:,.0f} crore, ₹{d['fresh']:,.0f} crore goes to the company and ₹{d['sale']:,.0f} crore to holders who sell." if d.get("total") else "")]
        if g:
            say.append(f"The grey market last quoted ₹{abs(g[1]):g} {'over' if g[1] >= 0 else 'under'} the price, {g[2]:g}%, on {T.day(g[0])}. That quote is unofficial and nobody checks it.")
        return {"found": True, "say": say, "go": [[f"ipo/{z['id']}", z["name"]], ["ipo", "Every offer"]], "jump": jump, "c": c, "t": "ipo"}
    # another fund
    if re.search(r"\b(switch|change|move|use|pick|choose)\b.*\b(fund|to|house|manager)\b", low) and not re.search(r"weights?|\d ?%|sales|price", low) or re.search(r"\bfunds?$", low) and not H and not re.search(r"\b(my|this|the|all|other|best|similar|which|mutual|rival)\b.{0,12}funds?$", low):
        f = fund_of(con, key, raw)
        if f and f["key"]:
            return {"found": True, "say": [f"{f['name']}" + (" is the one you are looking at." if f["key"] == key else ". Every page will follow it once you switch.")], "swap": None if f["key"] == key else [f["key"], f["name"]], "alt": f["more"], "go": [], "jump": bool(re.match(r"(please )?(switch|change)", low)) and f["key"] != key, "c": c, "t": t}
        if re.search(r"switch|change", low):
            return {"found": True, "say": [f"I found no fund called {f['name']}." if f else "Which fund? Type its name, or pick it from the list on the Portfolio page."], "go": [["fund", "Pick a fund"]], "c": c, "t": t}
    if re.search(r"\b(my|our|funds?|peers?) .{0,12}rank|\brank(s|ed|ing|ings)?\b|\bnavs?\b", low) and any(p in low for p in ("aditya", "absl", "hdfc", "icici", "bandhan", "kotak", "uti")):
        H = []                                                                  # a fund house, not the company of the same name
    many = [h for h in H if len(h[1]) > 1]
    if many and not re.search(r"compare|versus|\bvs\b", low):
        L = [F["row"][i] for i in many[0][1]][:5]
        return {"found": True, "say": [f"Which one do you mean?"], "pick": [[r[2], r[1]] for r in L], "go": [], "q": rest, "c": c, "t": t}
    ids = list(dict.fromkeys(h[1][0] for h in H))
    about = bool(re.search(r"\b(its?|this (company|stock|share|one)|that (company|stock|share|one)|the (stock|share|company)|same|their)\b|^(and|what about|how about|also)\b", rest))
    mine = bool(re.search(r"\b(my|our|fund|funds|portfolio|all|which|every|market|rivals?|sector)\b", rest))
    i = ids[0] if ids else c if c in F["row"] and not mine and (about or len(rest.split()) <= 3 and score(rest, True)[1]) else None
    L, best = score(rest or low, bool(i))
    if len(ids) >= 2:
        L = [next(x for x in TOPICS if x[0] == "versus")] + [x for x in L if x[0] != "versus"]
    own = lambda k, page_, head: (k, None, page_, head, "", "", "")
    if i and re.search(r"\b(how much|how many|what|my|our)\b.{0,30}\b(hold|own|have|weights?|position|stake)\b|\b(do|does|did) (i|we|my fund) (still |already )?(hold|own|have)\b", low) and not re.search(r"promoter|pledg", low):
        L = [own("held", "file/{i}/owners", "Who holds it")] + [x for x in L if x[0] != "owners"]
    elif i and re.search(r"next (results?|quarter|earnings)|results? (date|day|next|due|coming)|when\b.*\b(results?|report|earnings|numbers)", low):
        L = [own("season", "file/{i}/numbers", "The numbers")] + [x for x in L if x[0] not in ("season", "numbers")]
    elif i and re.search(r"cash ?flows?|\bocf\b|\bfcf\b|\bcash\b", low):
        L = [own("cash", "file/{i}/proof", "The proof")] + [x for x in L if x[0] != "proof"]
    elif not i and re.search(r"\b(hdfc|icici|aditya birla|absl|bandhan|kotak|sbi|rivals?|others?|they|competitors?)\b", low) and re.search(r"\b(buy|bought|buying|sell|sold|selling|trades?|add(ed)?|cut|exit(ed)?)\b", low) and not re.search(r"should|\bi\b|to buy|to sell", low):
        L = [next(x for x in TOPICS if x[0] == "money")] + [x for x in L if x[0] != "money"]
    elif not i and re.search(r"\brank|\bnavs?\b|\b(which|what|whose) funds?\b.{0,24}\b(best|top|first|leading|highest return)", low):
        L = [next(x for x in TOPICS if x[0] == "ranks")] + [x for x in L if x[0] != "ranks"]
    elif not i and re.search(r"\b(which|what|any|show|list)\b.{0,24}\b(stocks?|shares?|companies|holdings)\b.{0,24}\b(high|low|cheap|expensive|highest|lowest|best|most|least|above|below|over|under|more|less)\b", low) and re.search(r"p/?e\b|roe|roce|debt|margin|growth|valu|expensive|cheap|dividend|pledg|return on", low):
        L = [next(x for x in TOPICS if x[0] == "screen")] + [x for x in L if x[0] not in ("screen", "proof")]
    if not L and i:
        L = [next(x for x in TOPICS if x[0] == (t if t and (about or len(rest.split()) < 3) and any(x[0] == t and x[2] and "{i}" in x[2] for x in TOPICS) else "read"))]
    if i and not ids and L and not (L[0][2] and "{i}" in L[0][2]):               # the question moved away from the company
        i = None
    force = next((k for k, rx in FORCE.items() if re.search(rf"\b(?:{rx})\b", rest)), None)
    if force and not i and (not L or L[0][0] == "assume" and pct_(low) is None and not re.search(r"sales|revenues?|profits?|margins?|volumes?|prices?|costs?", rest) or L[0][0] in ("factors", "macro", "why", "price", "numbers", "news", "rivals", "risk", "fund", "read") and not (L[0][0] == "price" and re.search(r"price|level|\bnow\b|where is|^(show |what is |whats )?(the )?(gold|brent|crude|oil|copper|nifty|dollar|rupee)$|yield|bond", rest)) or L[0][0] == "electric"):
        import drivers as D
        g = next((g for g in D.read() if g["id"] == force), None)
        if g:
            say = [f"{g['name']}: {g['line']}"]
            if force == "rates":
                say = fund_fact(con, key, "bond", "bond")[0][::-1 if re.search(r"rbi|repo|policy|emi", rest) else 1]
            return {"found": True, "say": say, "go": [[f"drivers/f/{force}", g["name"]], ["ahead", "What if it moves"], ["home", "Macro news"]], "jump": jump, "c": c, "t": "factors", "fixed": fixed}
    if not L:
        f = fund_of(con, key, raw) if 1 < len(raw.split()) <= 5 else None         # a manager or a fund by name alone
        if f and f["key"]:
            return {"found": True, "say": [f"{f['name']}. Every page will follow it once you switch." if f["key"] != key else f"{f['name']} is the fund you are looking at."], "swap": None if f["key"] == key else [f["key"], f["name"]], "alt": f["more"], "go": [], "c": c, "t": t}
        return {"found": True, "miss": True, "say": ["I did not understand that. Try a company, a page or a question in other words, or search every document for it."], "go": [["stuck", "Common questions"], ["home", "Home"]], "search": raw, "c": c, "t": t, "fixed": fixed}
    if i and force and L[0][0] in ("read", "why", "numbers", "price"):
        L = [next(x for x in TOPICS if x[0] == "factors")] + L
    k = L[0]
    name = F["row"][i][1] if i else None
    say, where, put = [], None, None
    try:
        if k[0] == "versus":
            say = beside(con, ids[:2], [F["row"][x][1] for x in ids[:2]]) if len(ids) > 1 else []
            put = {"versus": ids[:2]} if len(ids) > 1 else None
        elif i:
            say, where, put = firm_fact(con, key, i, name, k[0], low)
        elif k[0] == "assume" and pct_(low) is not None:
            f = "m" if re.search(r"material", low) else "p" if re.search(r"\bprices?\b", low) and not re.search(r"sales|volume|revenue", low) else "u"
            put = {"as.u": 0, "as.p": 0, "as.m": 0, "as.w": 0, f"as.{f}": max(-40, min(40, pct_(low)))}
            say = across(con, key, f, put[f"as.{f}"])
        else:
            say, where = fund_fact(con, key, k[0], low)
    except (KeyError, TypeError, ValueError, IndexError, StopIteration, AttributeError) as e:   # a page without its figures still has an address
        print("guide:", k[0], type(e).__name__, e)
    say = [s for s in say if s] or [k[6] if not i else f"{name}: {k[6][:1].lower() + k[6][1:]}"]
    to = lambda x: (x[2] or x[1]).format(i=i) if i and x[2] else x[1] if "{i}" not in x[1] else x[1]
    go = [[where or to(k), k[3] + (f": {name}" if i and "{i}" in (k[2] or "") else "")]]
    for x in L[1:4]:
        go.append([to(x), x[3]])
    if i:
        for h, n in (("file/{i}/why", "What happened"), ("file/{i}/proof", "The proof"), ("trade/{i}/buy", "Check a trade")):
            go.append([h.format(i=i), n])
    seen, G = set(), []
    if i and k[0] == "read":
        go[0][1] = f"All about {name}"
    for h, n in go:
        if h not in seen:
            seen.add(h)
            G.append([h, n])
    return {"found": True, "say": say, "go": G[:4], "jump": jump, "put": put, "c": i or c, "t": k[0], "name": name, "fixed": fixed}


# what a reader types -> the page it must lead to (None = the honest 'I did not understand')
SAID = [("what is my nav", "ranks"), ("where do i rank", "ranks"), ("nav of my fund", "ranks"), ("rankings", "ranks"), ("show me the peer ranking like moneycontrol", "ranks"), ("hdfc nav", "ranks"), ("aditya birla rank", "ranks"), ("peer ranking", "ranks"), ("expense ratio", "ranks"), ("3 year return", "ranks"), ("which fund is the best performing", "ranks"), ("how is my fund doing against rivals", "rivals"), ("what did hdfc buy last month", "rivals"), ("how much maruti do i hold", "file/INE585B01010/owners"), ("do i own ntpc", "file/INE733E01010/owners"), ("which stocks have high pe in my fund", "screen"), ("which companies have low debt", "screen"), ("promoter holding of itc", "file/INE154A01025/owners"), ("when is the next result of infosys", "file/INE009A01021/numbers"), ("operating cash flow of bharat forge", "file/INE465A01025/proof"), ("monsoon impact", "drivers/f/"), ("rbi rate", "drivers/f/rates"), ("whats the pe of maruti", "file/INE585B01010/proof"), ("best stock to buy right now", "read"), ("what if rupee falls 5%", "ahead"),
        ("why did bosch fall today", "file/INE323A01026/why"), ("bosh crash", "file/INE323A01026/why"), ("should i buy maruti", "file/INE585B01010"), ("is indigo a good stock", "file/INE646L01027"), ("what if bosch sales go up 10%", "assume/INE323A01026"), ("what happens if sales fall by 5 percent", "assume"),
        ("increase revenue by 5% for eicher", "assume/INE066A01021"), ("does the ceo of tvs sound confident", "calls/INE494B01023"), ("numbers that dont add up", "checks"), ("any fraud at ola electric", "checks/"), ("ipo", "ipo"), ("grey market premium", "ipo"), ("what is the grey market premium of oswal cables", "ipo/OSWALCABLE"), ("oswal cables", "ipo/OSWALCABLE"), ("which ipo is open", "ipo"), ("is anything wrong in the accounts of adani enterprises", "checks/"), ("how do i change my fund", "fund"), ("upcoming ipos", "ipo"), ("show me my portfolio", "fund"), ("how am i doing against the benchmark", "rivals"),
        ("am i ahead of my rivals", "rivals"), ("open the library", "library"), ("price of gold", "markets"), ("indian bond yield", "drivers/f/rates"), ("what if oil goes up 10%", "ahead"), ("rupee", "drivers/f/rupee"), ("tractor sales", "sales"), ("who is the promoter of bosch", "file/INE323A01026/owners"), ("bosch rsi", "file/INE323A01026/chart"), ("compare maruti and hyundai", "trade/versus"),
        ("maruti vs mahindra", "trade/versus"), ("hedging", "hedging"), ("which stocks should i avoid", "hedging/list"), ("the committee", "hedging"), ("does the model work", "hedging"), ("which trades did you find for me", "hedging"), ("which shares should i sell", "read"), ("what does the model like", "hedging/list"), ("my blind spots", "mirror"), ("hits and misses", "times"), ("excel", "excel"), ("where does the data come from", "sources"), ("sharpe ratio of eicher", "file/INE066A01021/quant"), ("quant", "quant"),
        ("how much bosch can i buy", "trade/INE323A01026/buy"), ("i have cash where to invest", "next"), ("results dates", "fund/ahead"), ("what should i do next", "next"), ("bosch annual report", "file/INE323A01026/papers"), ("open bosch on screener", "file/INE323A01026/screener"), ("rare earth magnets", "drivers/f/magnets"), ("monsoon", "drivers/f/rain"), ("gst", "drivers/f/taxcut"), ("what moved today", "moved"),
        ("maruti margins", "file/INE585B01010/numbers"), ("who holds eicher", "file/INE066A01021/owners"), ("protect my fund", "hedging/cover"), ("marutti results", "file/INE585B01010/numbers"), ("hero motocorp technical analysis", "file/INE158A01026/chart"), ("find companies with low debt", "screen"), ("competitors", "rivals"), ("overweight and underweight", "times"),
        ("asdf qwer zxcv", None), ("what is the meaning of life", None), ("bharat forge", "file/INE465A01025"), ("which of my shares fell the most", "moved"), ("what did other funds buy last month", "money"), ("my worst mistakes", "times"), ("how risky is my portfolio", "fund/risk"), ("i want to upload my holdings", "book"), ("does indigo gain if oil falls", "file/INE646L01027/factors"), ("rbi rate hike effect on my fund", "drivers/f/rates"), ("show me something interesting", "gaps"), ("why is my fund behind", "rivals"), ("which holding hurt me most", "times"), ("raise prices by 3%", "assume"), ("what are fiis doing", "home/t/flows"), ("ril price", "file/INE002A01018/chart"), ("what if the market crashes 20%", "ahead"), ("oswal cables ipo", "ipo/OSWALCABLE")]
THEN = [("bosch", "and its chart?", "file/INE323A01026/chart"), ("why did maruti fall", "what about bosch", "file/INE323A01026/why"), ("bosch valuation", "does its ceo sound sure", "calls/INE323A01026"), ("bosch", "how is my fund doing", "rivals"), ("bosch", "show my portfolio", "fund")]


def _selftest(con=None):
    import sqlite3
    root = Path(__file__).resolve().parents[1]
    con = con or sqlite3.connect(f"file:{(root / 'data/research.db').as_posix()}?mode=ro", uri=True)
    import reading as X
    k, bad = X.HOME, []
    at = lambda r: None if r.get("miss") else r["go"][0][0] if r["go"] else "pick" if r.get("pick") else ""
    import ipo
    held = {"ipo/" + z["id"] for z in ipo.book()["live"]}
    for q, want in SAID:
        if (want or "").startswith("ipo/") and want not in held:              # an offer leaves the list a year after it lists
            continue
        r = page(con, k, q)
        g = at(r)
        if not (g == want or want and want.endswith("/") and (g or "").startswith(want)):
            bad.append((q, want, g, r.get("fixed")))
        T.assert_plain(r["say"])
        assert all(s.strip()[-1] in ".?!" for s in r["say"]), r["say"]
    A, D_ = (" ".join(page(con, k, q)["say"]) for q in ("what if rupee falls 5%", "what if dollar rises 5%"))
    assert "a rupee 5% weaker" in A and re.search(r"about ([+\u2212]?[\d.]+)%", A)[1] == re.search(r"about ([+\u2212]?[\d.]+)%", D_)[1], (A, D_)      # the same event said from either side
    for a, b, want in THEN:
        x = page(con, k, a)
        g = at(page(con, k, b, x.get("c"), x.get("t")))
        if g != want:
            bad.append((a + " > " + b, want, g))
    if bad:
        print("\n".join(map(str, bad)))
    x = page(con, k, "why did bosch fall")
    if not page(con, k, "zzz qqq", x["c"], x["t"]).get("miss"):
        bad.append(("nonsense after a company",))
    f = page(con, k, "switch to hdfc transport fund")
    if not (f.get("swap") or [""])[0].startswith("s-hdfc-hdfctransport"):
        bad.append(("switch", f))
    if not page(con, k, "tata motors").get("pick"):
        bad.append(("tata motors", "a choice of two"))
    if page(con, k, "what if bosch sales fall 5%")["put"]["as.u"] != -5:
        bad.append(("minus five",))
    assert not bad, "\n".join(map(str, bad))
    print("guide selftest ok:", len(SAID) + len(THEN), "sentences")


if __name__ == "__main__":
    _selftest()
