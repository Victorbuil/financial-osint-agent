import feedparser
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from urllib.parse import quote
from collector.http import get
from collector.dates import date_fr

PARIS = ZoneInfo("Europe/Paris")

NEG = ["fraude", "escroquerie", "condamn", "blanchiment", "enquête", "enquete",
       "perquisition", "redressement", "liquidation", "sanction", "mise en examen",
       "litige", "amende", "faillite", "corruption", "plainte"]

def _date(e):
    p = e.get("published_parsed")
    if not p:
        return None
    return datetime(*p[:6], tzinfo=timezone.utc).astimezone(PARIS)

def get_news(nom: str, n: int = 20):
    """Lit tout le flux, trie du plus récent au plus ancien, garde les n premiers."""
    url = f'https://news.google.com/rss/search?q={quote(chr(34) + nom + chr(34))}&hl=fr&gl=FR&ceid=FR:fr'
    feed = feedparser.parse(get(url, timeout=20).content)
    arts = []
    for e in feed.entries:
        titre = e.get("title", "")
        dt = _date(e)
        arts.append({"titre": titre, "lien": e.get("link"),
                     "ts": dt.timestamp() if dt else 0,
                     "date": date_fr(dt) if dt else "date inconnue",
                     "source": e.get("source", {}).get("title", ""),
                     "negatif": any(k in titre.lower() for k in NEG)})
    arts.sort(key=lambda a: a["ts"], reverse=True)      # articles sans date : à la fin
    return arts[:n]
