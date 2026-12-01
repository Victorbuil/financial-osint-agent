import time, unicodedata
from collector.http import get
from collector.sirene import URL
from collector.liens import lien_entreprise

def _n(s):
    s = unicodedata.normalize("NFKD", s or "")
    return "".join(ch for ch in s if not unicodedata.combining(ch)).upper().strip()

def autres_mandats(c, max_dirigeants=5):
    """Autres sociétés où apparaît chaque dirigeant (nom + prénom + année de naissance identiques)."""
    rows, vus, tronque = [], 0, False
    for d in c.get("dirigeants") or []:
        if d.get("type_dirigeant") != "personne physique":
            continue
        nom = (d.get("nom") or "").strip()
        prenom = (d.get("prenoms") or "").split(",")[0].strip()
        annee = str(d.get("annee_de_naissance") or "")
        if not (nom and prenom and annee):
            continue                       # sans année de naissance : trop d'homonymes
        vus += 1
        if vus > max_dirigeants:
            break
        time.sleep(0.2)                    # l'API tolère ~7 requêtes/seconde
        r = get(URL, params={"nom_personne": nom, "prenoms_personne": prenom,
                             "type_personne": "dirigeant", "per_page": 25}, timeout=20).json()
        res = r.get("results", [])
        tronque = tronque or len(res) >= 25
        for e in res:
            if e.get("siren") == c["siren"]:
                continue
            for dd in e.get("dirigeants") or []:
                if (dd.get("type_dirigeant") == "personne physique"
                        and _n(dd.get("nom")) == _n(nom)
                        and _n((dd.get("prenoms") or "").split(",")[0]) == _n(prenom)
                        and str(dd.get("annee_de_naissance")) == annee):
                    rows.append({"dirigeant": f"{prenom} {nom}", "siren": e["siren"],
                                 "societe": e.get("nom_complet"), "etat": e.get("etat_administratif"),
                                 "qualite": dd.get("qualite"), "lien": lien_entreprise(e["siren"])})
                    break
    return {"rows": rows, "tronque": tronque}
