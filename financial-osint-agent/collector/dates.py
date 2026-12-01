from datetime import datetime

MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet",
        "août", "septembre", "octobre", "novembre", "décembre"]

def date_fr(v, heure=False):
    """Accepte une date, un datetime ou une chaîne ISO (AAAA-MM-JJ...). Renvoie '24 novembre 2026'."""
    if not v:
        return "date inconnue"
    try:
        if isinstance(v, str):
            d = datetime.fromisoformat(v.strip()[:19])
        elif isinstance(v, datetime):
            d = v
        else:
            d = datetime(v.year, v.month, v.day)
    except (ValueError, AttributeError):
        return str(v)
    txt = f"{d.day}{'er' if d.day == 1 else ''} {MOIS[d.month - 1]} {d.year}"
    return txt + (f" à {d:%H:%M}" if heure else "")
