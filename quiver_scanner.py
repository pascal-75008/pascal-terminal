"""
Quiver Quantitative Scanner — Pascal Terminal
Appels directs à l'API Quiver pour insider trades, dark pool, congress, trump trades.
Utilisé par briefing_engine_v2.py chaque samedi matin.
"""
import os, json, time, datetime, requests

QUIVER_BASE = "https://api.quiverquant.com/beta"

# Positions à surveiller (tickers US uniquement — Quiver = SEC data)
WATCH_TICKERS = [
    "NOW", "PLTR", "GOOGL", "CRWD", "PANW",
    "AMD", "MSFT", "META", "AMZN", "AVGO",
    "TSM", "SPOT", "NET", "NVDA", "AAPL"
]

# Seuils d'alerte dark pool
DPI_ALERT = 0.50      # >50% = signal short fort
DPI_EXTREME = 0.60    # >60% = signal short extrême

# Noms lisibles pour affichage
TICKER_NAMES = {
    "NOW": "ServiceNow", "PLTR": "Palantir", "GOOGL": "Alphabet",
    "CRWD": "CrowdStrike", "PANW": "Palo Alto", "AMD": "AMD",
    "MSFT": "Microsoft", "META": "Meta", "AMZN": "Amazon",
    "AVGO": "Broadcom", "TSM": "TSMC", "SPOT": "Spotify",
    "NET": "Cloudflare", "NVDA": "Nvidia", "AAPL": "Apple"
}


def _headers(token: str) -> dict:
    return {
        "Authorization": f"Token {token}",
        "Accept": "application/json",
        "User-Agent": "PascalTerminal/2.0"
    }


def _get(url: str, token: str, params: dict = None) -> list | dict | None:
    try:
        r = requests.get(url, headers=_headers(token), params=params, timeout=20)
        if r.status_code == 200:
            return r.json()
        print(f"    Quiver {r.status_code}: {url}")
        return None
    except Exception as e:
        print(f"    Quiver erreur: {e}")
        return None


def _date_since(days: int) -> str:
    return (datetime.date.today() - datetime.timedelta(days=days)).isoformat()


# ─── INSIDER TRADES ────────────────────────────────────────────────────────────

def get_insider_trades(token: str, ticker: str, days: int = 30) -> list:
    """Retourne les transactions Form 4 récentes pour un ticker."""
    data = _get(f"{QUIVER_BASE}/live/insider/{ticker}", token)
    if not data:
        return []
    cutoff = _date_since(days)
    results = []
    for item in (data if isinstance(data, list) else []):
        date = item.get("Date", item.get("date", ""))
        if date >= cutoff:
            results.append({
                "date": date,
                "owner": item.get("Name", item.get("owner", "")),
                "title": item.get("Title", item.get("officer_title", "")),
                "type": item.get("Transaction", item.get("transaction_type", "")),
                "shares": item.get("Shares", item.get("shares", 0)),
                "price": item.get("Price", item.get("price", 0)),
                "direction": "BUY" if item.get("Transaction", "") in ("P", "Buy", "Purchase") else "SELL"
            })
    return sorted(results, key=lambda x: x["date"], reverse=True)


def summarize_insiders(trades: list) -> dict:
    """Résume les trades insiders : nb achats, nb ventes, signal."""
    buys = [t for t in trades if t["direction"] == "BUY"]
    sells = [t for t in trades if t["direction"] == "SELL"]

    if buys and not sells:
        signal = "🟢 ACHETEUR"
    elif len(buys) > len(sells):
        signal = "🟡 MAJORITAIREMENT ACHETEUR"
    elif sells and not buys:
        signal = "🔴 VENDEUR"
    elif len(sells) > len(buys) * 2:
        signal = "🔴 MAJORITAIREMENT VENDEUR"
    else:
        signal = "⚪ NEUTRE"

    return {
        "signal": signal,
        "buys": len(buys),
        "sells": len(sells),
        "latest": trades[0] if trades else None,
        "notable": _find_notable(trades)
    }


def _find_notable(trades: list) -> str | None:
    """Remonte le trade le plus significatif (CEO/CFO achat, volume important)."""
    for t in trades:
        title = (t.get("title") or "").upper()
        if t["direction"] == "BUY" and any(k in title for k in ["CEO", "CFO", "PRESIDENT", "CHAIR"]):
            return f"⭐ {t['owner']} ({t['title']}) ACHÈTE {t['shares']:,} actions à {t['price']}$"
    return None


# ─── DARK POOL ──────────────────────────────────────────────────────────────────

def get_dark_pool(token: str, ticker: str, days: int = 14) -> list:
    """Retourne les données dark pool récentes."""
    data = _get(f"{QUIVER_BASE}/live/darkpool/{ticker}", token)
    if not data:
        return []
    cutoff = _date_since(days)
    results = []
    for item in (data if isinstance(data, list) else []):
        date = item.get("Date", item.get("date", ""))
        if date >= cutoff:
            dpi = item.get("PercShort", item.get("dpi", 0)) or 0
            results.append({
                "date": date,
                "dpi": round(float(dpi), 3),
                "dp_short": item.get("Short", item.get("dp_short", 0)),
                "dp_total": item.get("Total", item.get("dp_total", 0))
            })
    return sorted(results, key=lambda x: x["date"], reverse=True)


def summarize_dark_pool(dp_data: list) -> dict:
    """Résume la pression dark pool."""
    if not dp_data:
        return {"signal": "⚪ DONNÉES INDISPONIBLES", "dpi_latest": None, "dpi_avg": None}

    latest_dpi = dp_data[0]["dpi"] if dp_data else 0
    avg_dpi = sum(d["dpi"] for d in dp_data) / len(dp_data) if dp_data else 0

    if latest_dpi >= DPI_EXTREME:
        signal = f"🔴 SHORT EXTRÊME ({latest_dpi:.0%})"
    elif latest_dpi >= DPI_ALERT:
        signal = f"🟠 SHORT FORT ({latest_dpi:.0%})"
    elif latest_dpi >= 0.35:
        signal = f"🟡 PRESSION MODÉRÉE ({latest_dpi:.0%})"
    else:
        signal = f"🟢 PRESSION FAIBLE ({latest_dpi:.0%})"

    trend = ""
    if len(dp_data) >= 3:
        if dp_data[0]["dpi"] > dp_data[2]["dpi"] * 1.1:
            trend = " ↑ EN HAUSSE"
        elif dp_data[0]["dpi"] < dp_data[2]["dpi"] * 0.9:
            trend = " ↓ EN BAISSE"

    return {
        "signal": signal + trend,
        "dpi_latest": latest_dpi,
        "dpi_avg": round(avg_dpi, 3)
    }


# ─── CONGRESS TRADES ────────────────────────────────────────────────────────────

def get_congress_trades(token: str, ticker: str, days: int = 60) -> list:
    """Retourne les trades Congress récents pour un ticker."""
    data = _get(f"{QUIVER_BASE}/live/congress/{ticker}", token)
    if not data:
        return []
    cutoff = _date_since(days)
    results = []
    for item in (data if isinstance(data, list) else []):
        date = item.get("TransactionDate", item.get("traded", "")) or ""
        if date >= cutoff:
            results.append({
                "date": date,
                "representative": item.get("Representative", item.get("representative", "")),
                "party": item.get("Party", item.get("party", "")),
                "chamber": item.get("Chamber", item.get("chamber", "")),
                "transaction": item.get("Transaction", item.get("transaction", "")),
                "amount": item.get("Range", item.get("amount", ""))
            })
    return sorted(results, key=lambda x: x["date"], reverse=True)


def summarize_congress(trades: list) -> dict:
    """Résume les trades Congress : sentiment politique."""
    if not trades:
        return {"signal": "⚪ AUCUN TRADE RÉCENT", "buys": 0, "sells": 0}

    buys = [t for t in trades if "purchase" in t["transaction"].lower() or "buy" in t["transaction"].lower()]
    sells = [t for t in trades if "sale" in t["transaction"].lower() or "sell" in t["transaction"].lower()]

    if len(buys) > len(sells):
        signal = f"🟢 CONGRESS ACHETEUR ({len(buys)} achats vs {len(sells)} ventes)"
    elif len(sells) > len(buys):
        signal = f"🔴 CONGRESS VENDEUR ({len(sells)} ventes vs {len(buys)} achats)"
    else:
        signal = f"⚪ CONGRESS NEUTRE ({len(buys)} achats, {len(sells)} ventes)"

    return {"signal": signal, "buys": len(buys), "sells": len(sells), "trades": trades[:5]}


# ─── TRUMP TRADES ────────────────────────────────────────────────────────────────

def get_trump_trades(token: str, days: int = 90) -> list:
    """Retourne tous les trades Trump récents."""
    data = _get(f"{QUIVER_BASE}/live/trumptrades", token)
    if not data:
        return []
    cutoff = _date_since(days)
    results = []
    for item in (data if isinstance(data, list) else []):
        date = item.get("TransactionDate", item.get("traded", "")) or ""
        if date >= cutoff:
            results.append({
                "ticker": item.get("Ticker", item.get("ticker", "")),
                "company": item.get("Company", item.get("company", "")),
                "transaction": item.get("Transaction", item.get("transaction", "")),
                "amount": item.get("Range", item.get("amount", "")),
                "date": date,
                "excess_return": item.get("ExcessReturn", item.get("excess_return", 0))
            })
    return sorted(results, key=lambda x: x["date"], reverse=True)


def filter_trump_for_portfolio(trump_trades: list, tickers: list) -> list:
    """Filtre les trades Trump qui concernent directement le portefeuille."""
    portfolio_tickers = set(t.upper() for t in tickers)
    return [t for t in trump_trades if t.get("ticker", "").upper() in portfolio_tickers]


def summarize_trump(trump_trades: list) -> dict:
    """Résume les secteurs favorisés/défavorisés par Trump."""
    buys = [t for t in trump_trades if "purchase" in t["transaction"].lower() or "buy" in t["transaction"].lower()]
    sells = [t for t in trump_trades if "sale" in t["transaction"].lower() or "sell" in t["transaction"].lower()]

    # Top secteurs achetés (par nombre de transactions)
    buy_tickers = [t["ticker"] for t in buys[:10]]
    sell_tickers = [t["ticker"] for t in sells[:10]]

    return {
        "total_trades": len(trump_trades),
        "buys": len(buys),
        "sells": len(sells),
        "top_buys": buy_tickers[:5],
        "top_sells": sell_tickers[:5],
        "portfolio_overlap": []  # rempli par filter_trump_for_portfolio
    }


# ─── SCAN COMPLET ───────────────────────────────────────────────────────────────

def run_full_scan(token: str, tickers: list = None) -> dict:
    """
    Lance le scan Quiver complet sur tous les tickers.
    Retourne un dict structuré prêt pour injection dans le brief Claude.
    """
    if not token:
        print("    ⚠️  QUIVER_TOKEN manquant — scan ignoré")
        return {"error": "token_missing", "verdicts": {}}

    if tickers is None:
        tickers = WATCH_TICKERS

    print(f"    Quiver scan: {len(tickers)} tickers...")

    verdicts = {}
    alerts = []  # alertes critiques remontées en priorité

    # 1. Trump trades (1 seul appel pour tout)
    trump_all = get_trump_trades(token, days=90)
    trump_portfolio = filter_trump_for_portfolio(trump_all, tickers)
    trump_summary = summarize_trump(trump_all)
    trump_summary["portfolio_overlap"] = trump_portfolio
    time.sleep(0.5)

    # 2. Scan ticker par ticker
    for ticker in tickers:
        name = TICKER_NAMES.get(ticker, ticker)
        print(f"      → {ticker}...", end=" ")

        verdict = {"ticker": ticker, "name": name}

        # Insiders
        insider_trades = get_insider_trades(token, ticker, days=30)
        verdict["insider"] = summarize_insiders(insider_trades)
        time.sleep(0.3)

        # Dark pool
        dp_data = get_dark_pool(token, ticker, days=14)
        verdict["dark_pool"] = summarize_dark_pool(dp_data)
        time.sleep(0.3)

        # Congress
        congress = get_congress_trades(token, ticker, days=60)
        verdict["congress"] = summarize_congress(congress)
        time.sleep(0.3)

        # Score global (0-100, 50 = neutre)
        score = 50
        dp_latest = verdict["dark_pool"].get("dpi_latest") or 0
        if dp_latest >= DPI_EXTREME:
            score -= 25
        elif dp_latest >= DPI_ALERT:
            score -= 15
        elif dp_latest < 0.25:
            score += 10

        if verdict["insider"]["buys"] > verdict["insider"]["sells"]:
            score += 15
        elif verdict["insider"]["sells"] > verdict["insider"]["buys"] * 2:
            score -= 10

        if verdict["congress"]["buys"] > verdict["congress"]["sells"]:
            score += 5
        elif verdict["congress"]["sells"] > verdict["congress"]["buys"]:
            score -= 5

        verdict["score"] = max(0, min(100, score))

        if score <= 25:
            verdict["global_signal"] = "🔴 NÉGATIF"
            alerts.append(f"⚠️ {ticker} ({name}): signal global négatif (score {score}/100)")
        elif score <= 40:
            verdict["global_signal"] = "🟠 PRUDENCE"
        elif score >= 70:
            verdict["global_signal"] = "🟢 POSITIF"
        else:
            verdict["global_signal"] = "⚪ NEUTRE"

        verdicts[ticker] = verdict
        print(f"{verdict['global_signal']} (score {score})")

    # Trump overlap avec portefeuille
    for t in trump_portfolio:
        tk = t.get("ticker", "")
        if tk in verdicts:
            direction = "ACHAT" if "purchase" in t.get("transaction", "").lower() else "VENTE"
            verdicts[tk]["trump_signal"] = f"🇺🇸 Trump {direction} ({t.get('date', '')})"
            if direction == "ACHAT":
                verdicts[tk]["score"] = min(100, verdicts[tk]["score"] + 10)
            if direction == "ACHAT":
                alerts.append(f"🇺🇸 Trump ACHÈTE {tk} — signal politique favorable")

    # Classement par score
    ranked = sorted(verdicts.values(), key=lambda x: x["score"])
    top_negative = [v for v in ranked if v["score"] <= 40][:3]
    top_positive = [v for v in ranked if v["score"] >= 65][:3]

    return {
        "generated_at": datetime.datetime.now().isoformat(),
        "verdicts": verdicts,
        "alerts": alerts,
        "top_negative": [v["ticker"] for v in top_negative],
        "top_positive": [v["ticker"] for v in top_positive],
        "trump": trump_summary,
        "scan_count": len(tickers)
    }


def format_for_claude(scan_result: dict) -> str:
    """
    Formate le résultat du scan en texte structuré
    pour injection dans le prompt Claude.
    """
    if scan_result.get("error"):
        return "⚠️ Données Quiver indisponibles cette semaine."

    lines = ["═══ DONNÉES QUIVER QUANTITATIVE ═══\n"]

    # Alertes critiques en tête
    if scan_result.get("alerts"):
        lines.append("🚨 ALERTES:")
        for a in scan_result["alerts"]:
            lines.append(f"  {a}")
        lines.append("")

    # Trump trades
    trump = scan_result.get("trump", {})
    if trump:
        lines.append(f"🇺🇸 TRUMP TRADES ({trump.get('total_trades', 0)} récents):")
        lines.append(f"  Achète: {', '.join(trump.get('top_buys', [])[:5])}")
        lines.append(f"  Vend: {', '.join(trump.get('top_sells', [])[:5])}")
        overlap = trump.get("portfolio_overlap", [])
        if overlap:
            for t in overlap[:3]:
                lines.append(f"  → PORTEFEUILLE: Trump {t['transaction']} {t['ticker']} ({t['date']})")
        lines.append("")

    # Verdicts par ticker
    lines.append("VERDICTS PAR TITRE:")
    for ticker, v in scan_result.get("verdicts", {}).items():
        lines.append(f"\n{v['name']} ({ticker}) — {v['global_signal']} [score {v['score']}/100]")
        lines.append(f"  Insider: {v['insider']['signal']} ({v['insider']['buys']} achats, {v['insider']['sells']} ventes)")
        if v['insider'].get('notable'):
            lines.append(f"  {v['insider']['notable']}")
        lines.append(f"  Dark Pool: {v['dark_pool']['signal']}")
        lines.append(f"  Congress: {v['congress']['signal']}")
        if v.get("trump_signal"):
            lines.append(f"  {v['trump_signal']}")

    lines.append("\n═══════════════════════════════════")
    return "\n".join(lines)


if __name__ == "__main__":
    # Test local
    token = os.environ.get("QUIVER_TOKEN", "")
    if not token:
        print("QUIVER_TOKEN non défini")
    else:
        result = run_full_scan(token, ["NOW", "PLTR", "GOOGL", "AMD", "MSFT"])
        print("\n" + format_for_claude(result))
