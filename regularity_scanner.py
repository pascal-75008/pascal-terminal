"""
Pascal Terminal — Scanner de régularité (R² log-linéaire)

Méthode (reprise de l'infographie « Les 50 trajectoires les plus régulières ») :
  - cours MENSUELS ajustés des dividendes (Yahoo Finance, adjclose), devise locale ;
  - régression linéaire de ln(cours) sur le temps, sur 15 ans et sur 20 ans ;
  - R² min = le plus faible des deux R² ; CAGR = croissance annuelle de la droite de tendance.
Ajout propre au terminal :
  - écart à la tendance = position du dernier cours par rapport à la droite 20 ans
    (négatif = sous la tendance historique, positif = au-dessus).

Indicateur purement rétrospectif : une trajectoire régulière passée ne garantit rien pour l'avenir.
"""
import json, math, os, time, datetime
import requests

OUT = "docs/regularity.json"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36", "Accept": "application/json"}

# Classement de référence — infographie du 20/12/2026 (cours mensuels déc. 2006 – nov. 2026, source Yahoo Finance).
# (rang, société, pays, ticker(s) Yahoo en devise locale, CAGR 20 ans %, R² min)
# Plusieurs tickers = essais successifs (changement de symbole possible).
TOP50 = [
    (1, "Terna", "IT", ["TRN.MI"], 13.0, 0.982),
    (2, "TransDigm", "US", ["TDG"], 29.2, 0.979),
    (3, "Lagercrantz", "SE", ["LAGR-B.ST"], 31.5, 0.979),
    (4, "Costco", "US", ["COST"], 20.2, 0.977),
    (5, "Diploma", "GB", ["DPLM.L"], 22.0, 0.975),
    (6, "Air Liquide", "FR", ["AI.PA"], 11.4, 0.974),
    (7, "O'Reilly Automotive", "US", ["ORLY"], 23.8, 0.973),
    (8, "Addtech", "SE", ["ADDT-B.ST"], 26.9, 0.971),
    (9, "Hannover Rück", "DE", ["HNR1.DE"], 18.4, 0.970),
    (10, "Ametek", "US", ["AME"], 16.1, 0.970),
    (11, "Belimo", "CH", ["BEAN.SW"], 19.1, 0.969),
    (12, "TJX Companies", "US", ["TJX"], 18.7, 0.968),
    (13, "Analog Devices", "US", ["ADI"], 17.0, 0.968),
    (14, "Marsh McLennan", "US", ["MRSH", "MMC"], 16.4, 0.967),
    (15, "Waste Management", "US", ["WM"], 15.7, 0.967),
    (16, "Atlas Copco", "SE", ["ATCO-A.ST"], 18.0, 0.967),
    (17, "Lotus Bakeries", "BE", ["LOTB.BR"], 26.0, 0.967),
    (18, "W. R. Berkley", "US", ["WRB"], 15.5, 0.965),
    (19, "Cintas", "US", ["CTAS"], 24.5, 0.965),
    (20, "Investor AB", "SE", ["INVE-B.ST"], 17.9, 0.965),
    (21, "ASML", "NL", ["ASML.AS"], 26.2, 0.964),
    (22, "ADP", "US", ["ADP"], 16.2, 0.963),
    (23, "Yum! Brands", "US", ["YUM"], 13.4, 0.962),
    (24, "Arthur J. Gallagher", "US", ["AJG"], 18.7, 0.962),
    (25, "Apple", "US", ["AAPL"], 27.0, 0.962),
    (26, "BE Semiconductor", "NL", ["BESI.AS"], 37.4, 0.961),
    (27, "Mastercard", "US", ["MA"], 23.8, 0.961),
    (28, "Alphabet", "US", ["GOOGL"], 19.2, 0.959),
    (29, "Aon", "US", ["AON"], 15.8, 0.957),
    (30, "McDonald's", "US", ["MCD"], 13.8, 0.957),
    (31, "Republic Services", "US", ["RSG"], 15.9, 0.956),
    (32, "AstraZeneca", "GB", ["AZN.L"], 10.3, 0.956),
    (33, "Chubb", "US", ["CB"], 12.6, 0.955),
    (34, "Southern Company", "US", ["SO"], 10.1, 0.955),
    (35, "Darden Restaurants", "US", ["DRI"], 15.1, 0.955),
    (36, "Illinois Tool Works", "US", ["ITW"], 14.5, 0.955),
    (37, "Progressive", "US", ["PGR"], 20.3, 0.955),
    (38, "Berkshire Hathaway", "US", ["BRK-B"], 11.7, 0.953),
    (39, "Monolithic Power", "US", ["MPWR"], 29.5, 0.952),
    (40, "Sherwin-Williams", "US", ["SHW"], 20.4, 0.950),
    (41, "BlackRock", "US", ["BLK"], 14.2, 0.949),
    (42, "DTE Energy", "US", ["DTE"], 12.5, 0.949),
    (43, "Texas Pacific Land", "US", ["TPL"], 33.1, 0.949),
    (44, "AutoZone", "US", ["AZO"], 20.0, 0.948),
    (45, "Amer. Electric Power", "US", ["AEP"], 11.2, 0.948),
    (46, "Munich Re", "DE", ["MUV2.DE"], 13.8, 0.948),
    (47, "Amphenol", "US", ["APH"], 19.8, 0.948),
    (48, "Raymond James", "US", ["RJF"], 15.2, 0.948),
    (49, "Old Dominion", "US", ["ODFL"], 26.8, 0.948),
    (50, "Alliant Energy", "US", ["LNT"], 12.6, 0.947),
]

# Correspondances entre un ticker du TOP50 et les tickers du portefeuille (cotation différente)
HELD_ALIASES = {"ASML.AS": {"ASML"}, "GOOGL": {"GOOGL", "GOOG"}}


def fetch_monthly(ticker):
    """Cours mensuels ajustés sur 20 ans → liste de (timestamp, adjclose)."""
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker}?interval=1mo&range=20y&events=div,splits"
    try:
        r = requests.get(url, headers=UA, timeout=20)
        if r.status_code != 200:
            return None
        res = r.json()["chart"]["result"][0]
        ts = res.get("timestamp") or []
        ind = res["indicators"]
        adj = (ind.get("adjclose") or [{}])[0].get("adjclose") or ind["quote"][0].get("close") or []
        pts = [(t, c) for t, c in zip(ts, adj) if c and c > 0]
        return pts or None
    except Exception:
        return None


def loglin(points):
    """Régression ln(cours) ~ temps (mois). Retourne (r2, cagr_pct, ecart_pct_dernier_point)."""
    n = len(points)
    if n < 24:
        return None
    xs = list(range(n))
    ys = [math.log(c) for _, c in points]
    mx, my = sum(xs) / n, sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    syy = sum((y - my) ** 2 for y in ys)
    if sxx == 0 or syy == 0:
        return None
    b = sxy / sxx
    a = my - b * mx
    r2 = (sxy * sxy) / (sxx * syy)
    cagr = (math.exp(12 * b) - 1) * 100
    ecart = (math.exp(ys[-1] - (a + b * xs[-1])) - 1) * 100
    return r2, cagr, ecart


def analyse(points):
    """R² 15 et 20 ans, R² min, CAGR et écart à la tendance (droite 20 ans)."""
    if not points or len(points) < 180:
        return None
    p20 = points[-240:]
    p15 = points[-180:]
    f20, f15 = loglin(p20), loglin(p15)
    if not f20 or not f15:
        return None
    return {
        "r2_20": round(f20[0], 3),
        "r2_15": round(f15[0], 3),
        "r2_min": round(min(f20[0], f15[0]), 3),
        "cagr_20": round(f20[1], 1),
        "cagr_15": round(f15[1], 1),
        "ecart_tendance_pct": round(f20[2], 1),
        "annees_historique": round(len(p20) / 12, 1),
    }


def held_tickers(portfolio):
    return {p["ticker"] for p in portfolio if p.get("ticker")}


def is_held(ticker, held):
    return ticker in held or bool(HELD_ALIASES.get(ticker, set()) & held)


def run_regularity_scan(portfolio):
    held = held_tickers(portfolio)
    top = []
    for rank, name, country, tickers, cagr_ref, r2_ref in TOP50:
        row = {"rank": rank, "name": name, "country": country, "ticker": tickers[0],
               "ref_cagr_20": cagr_ref, "ref_r2_min": r2_ref, "live": None}
        for t in tickers:
            pts = fetch_monthly(t)
            if pts:
                row["ticker"] = t
                row["live"] = analyse(pts)
                break
            time.sleep(0.3)
        row["held"] = is_held(row["ticker"], held)
        top.append(row)
        time.sleep(0.4)

    # Régularité des lignes du portefeuille (tickers Yahoo uniquement, dédoublonnés)
    seen, mine = set(), []
    for p in portfolio:
        t = p.get("ticker")
        if not t or t in seen:
            continue
        seen.add(t)
        stats = analyse(fetch_monthly(t))
        mine.append({"ticker": t, "name": p.get("name"), "broker": p.get("broker"),
                     "live": stats, "eligible": bool(stats and stats["r2_min"] >= 0.947
                                                     and stats["cagr_15"] > 10 and stats["cagr_20"] > 10)})
        time.sleep(0.4)

    ok = sum(1 for r in top if r["live"])
    result = {
        "generated_at": datetime.datetime.now().isoformat(),
        "method": "R² de la droite de tendance de ln(cours mensuels ajustés), 15 et 20 ans ; R² min = le plus faible des deux. "
                  "Écart à la tendance = dernier cours vs droite 20 ans.",
        "reference": "Infographie « Les 50 trajectoires les plus régulières » (S&P 500, Nasdaq 100, Stoxx 600, SBF 120), "
                     "cours déc. 2006 – nov. 2026, seuil R² ≥ 0,947 et CAGR > 10 % sur 15 et 20 ans.",
        "live_count": ok,
        "top50": top,
        "portfolio": mine,
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, separators=(",", ":"))
    return result


def _val(row, key, ref_key=None):
    live = row.get("live") or {}
    if key in live:
        return live[key]
    return row.get(ref_key) if ref_key else None


def format_for_claude(data):
    """Bloc texte compact injecté dans le prompt du briefing."""
    if not data or not data.get("top50"):
        return ""
    lines = ["UNIVERS « TRAJECTOIRES RÉGULIÈRES » (R² log-linéaire 15/20 ans, données rétrospectives, non prédictives):",
             "rang | société (ticker) | CAGR 20a | R² min | écart vs tendance | détenu"]
    for r in data["top50"]:
        ec = _val(r, "ecart_tendance_pct")
        lines.append(f"{r['rank']:02d} | {r['name']} ({r['ticker']}) | {_val(r, 'cagr_20', 'ref_cagr_20'):+.1f}% | "
                     f"{_val(r, 'r2_min', 'ref_r2_min'):.3f} | {('%+.0f%%' % ec) if ec is not None else 'n.d.'} | "
                     f"{'OUI' if r.get('held') else '-'}")
    mine = [m for m in data.get("portfolio", []) if m.get("live")]
    if mine:
        mine.sort(key=lambda m: m["live"]["r2_min"], reverse=True)
        lines.append("\nRÉGULARITÉ DES LIGNES DU PORTEFEUILLE (R² min | CAGR 20a | écart vs tendance):")
        for m in mine:
            s = m["live"]
            lines.append(f"- {m['name']} ({m['ticker']}): {s['r2_min']:.3f} | {s['cagr_20']:+.1f}% | {s['ecart_tendance_pct']:+.0f}%")
    return "\n".join(lines)


def seed_from_reference(portfolio, path=OUT):
    """Écrit un regularity.json basé sur les seules valeurs de l'infographie (sans appel réseau)."""
    held = held_tickers(portfolio)
    top = [{"rank": rk, "name": n, "country": c, "ticker": t[0], "ref_cagr_20": cg, "ref_r2_min": r2,
            "live": None, "held": is_held(t[0], held)} for rk, n, c, t, cg, r2 in TOP50]
    data = {"generated_at": None, "live_count": 0, "top50": top, "portfolio": [],
            "method": "Valeurs de référence de l'infographie — recalcul automatique au prochain briefing.",
            "reference": "Infographie « Les 50 trajectoires les plus régulières », cours déc. 2006 – nov. 2026."}
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
    return data
