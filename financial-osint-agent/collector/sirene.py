from collector.http import get

URL = "https://recherche-entreprises.api.gouv.fr/search"

EFFECTIFS = {
    "NN": "Non renseigné / non employeur", "00": "0 salarié", "01": "1-2", "02": "3-5",
    "03": "6-9", "11": "10-19", "12": "20-49", "21": "50-99", "22": "100-199",
    "31": "200-249", "32": "250-499", "41": "500-999", "42": "1 000-1 999",
    "51": "2 000-4 999", "52": "5 000-9 999", "53": "10 000 et plus",
}

def libelle_effectif(code):
    return EFFECTIFS.get(code, "Non renseigné")

def get_company(siren: str):
    r = get(URL, params={"q": siren}, timeout=15)
    for res in r.json().get("results", []):
        if res.get("siren") == siren:
            return res
    return None

def rechercher(q: str, n: int = 10):
    """Recherche textuelle : renvoie une liste courte de candidats."""
    r = get(URL, params={"q": q, "per_page": n}, timeout=15)
    out = []
    for x in r.json().get("results", []):
        s = x.get("siege") or {}
        out.append({"siren": x.get("siren"), "nom": x.get("nom_complet"),
                    "ville": s.get("libelle_commune") or "", "cp": s.get("code_postal") or "",
                    "naf": x.get("activite_principale") or "", "etat": x.get("etat_administratif")})
    return out
