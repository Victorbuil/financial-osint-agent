import os, re, json, time, difflib, unicodedata, tempfile
from collector.http import get

API = ("https://gels-avoirs.dgtresor.gouv.fr/ApiPublic/api/v1/publication/"
       "derniere-publication-fichier-json")
CACHE = os.path.join(tempfile.gettempdir(), "registre_gels.json")
SNAPSHOT = os.path.join(os.path.dirname(__file__), "..", "data", "registre_snapshot.json")
TTL = 24 * 3600

def _norm(s):
    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    s = re.sub(r"[^a-z0-9 ]", " ", s)
    return " ".join(sorted(s.split()))          # insensible à l'ordre NOM Prénom

def _walk(obj, keys, out):
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in keys and isinstance(v, str) and v.strip():
                out.append(v.strip())
            else:
                _walk(v, keys, out)
    elif isinstance(obj, list):
        for x in obj:
            _walk(x, keys, out)

def _annees(detail):
    """Années de naissance, lues uniquement dans DATE_DE_NAISSANCE -> Annee."""
    ans = set()
    for champ in detail if isinstance(detail, list) else []:
        if isinstance(champ, dict) and str(champ.get("TypeChamp", "")).upper() == "DATE_DE_NAISSANCE":
            vals = []
            _walk(champ.get("Valeur", []), {"Annee"}, vals)
            for v in vals:
                m = re.search(r"\b(1[89]\d{2}|20\d{2})\b", v)
                if m:
                    ans.add(int(m.group(1)))
    return sorted(ans)

def _parse(pub):
    entries = []
    for d in pub["PublicationDetail"]:
        nom = (d.get("Nom") or "").strip()
        nature = d.get("Nature") or ""
        detail = d.get("RegistreDetail", [])
        prenoms, alias = [], []
        _walk(detail, {"Prenom"}, prenoms)
        _walk(detail, {"Alias"}, alias)
        variantes = set(alias)
        if "physique" in nature.lower() and prenoms:
            variantes |= {f"{p} {nom}" for p in prenoms}
            variantes |= {f"{p.split()[0]} {nom}" for p in prenoms if p.split()}
        else:
            variantes.add(nom)
        entries.append({"id": d.get("IdRegistre"), "nature": nature, "nom": nom,
                        "variantes": [v for v in variantes if v],
                        "annees": _annees(detail)})
    return {"date": pub.get("DatePublication"), "entries": entries}

def _lire(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)

def load_registre(force=False):
    # 1) cache disque récent
    if not force and os.path.exists(CACHE) and time.time() - os.path.getmtime(CACHE) < TTL:
        return _lire(CACHE)
    # 2) téléchargement
    try:
        pub = get(API, timeout=90).json()["Publications"]
        reg = _parse(pub)
        try:
            with open(CACHE, "w", encoding="utf-8") as f:
                json.dump(reg, f, ensure_ascii=False)
        except OSError:
            pass
        return reg
    except Exception:
        # 3) cache périmé, 4) instantané du dépôt
        for path in (CACHE, SNAPSHOT):
            if os.path.exists(path):
                return _lire(path)
        raise

def screen(cibles, registre, seuil=0.93):
    """cibles : [{"nom": str, "annee": int|None, "type": "physique"|"morale"}]"""
    index = [(e, _norm(v)) for e in registre["entries"] for v in e["variantes"]]
    hits, vus = [], set()
    for cible in cibles:
        q, annee = cible["nom"], cible.get("annee")
        nq = _norm(q)
        if len(nq) < 5:
            continue
        for e, nv in index:
            if (e["id"], q) in vus:
                continue
            if abs(len(nq) - len(nv)) > 4 and nq != nv:
                continue
            exact = nq == nv
            if not exact and difflib.SequenceMatcher(None, nq, nv).ratio() < seuil:
                continue
            if cible["type"] == "physique":
                if annee and e["annees"]:
                    if annee not in e["annees"]:
                        continue                    # homonyme écarté
                    confiance = "forte"
                else:
                    confiance = "faible"
            else:
                confiance = "forte" if exact else "faible"
            vus.add((e["id"], q))
            hits.append({"recherche": q, "correspondance": e["nom"], "nature": e["nature"],
                         "id_registre": e["id"], "confiance": confiance,
                         "annees_registre": e["annees"],
                         "source": "Registre national des gels (DG Trésor)"})
    return hits
