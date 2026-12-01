from collector.http import get

RATIOS = "https://data.economie.gouv.fr/api/explore/v2.1/catalog/datasets/ratios_inpi_bce/records"

def _num(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None

def _cherche(rec, exclus=("marge", "taux", "ratio", "poids", "capacite")):
    """Renvoie (ca, ebe, resultat_net, annee) d'un enregistrement, quels que soient les noms exacts."""
    ca = ebe = rn = None
    for k, v in rec.items():
        kl, v = k.lower(), _num(v)
        if v is None or any(x in kl for x in exclus):
            continue
        if ca is None and (kl in ("ca", "chiffre_d_affaires", "chiffre_affaires") or "chiffre_d_affaires" in kl):
            ca = v
        elif ebe is None and (kl.startswith("ebe") or "ebitda" in kl or "excedent_brut" in kl):
            ebe = v
        elif rn is None and "resultat_net" in kl:
            rn = v
    annee = None
    for k, v in rec.items():
        if "cloture" in k.lower() and isinstance(v, str) and v[:4].isdigit():
            annee = int(v[:4]); break
    return ca, ebe, rn, annee

def _depuis_entreprise(c):
    rows = {}
    for an, d in (c.get("finances") or {}).items():
        try:
            rows[int(an)] = {"annee": int(an), "ca": _num(d.get("ca")), "ebe": None,
                             "resultat_net": _num(d.get("resultat_net")),
                             "source": "Recherche d'Entreprises"}
        except (ValueError, AttributeError):
            pass
    return rows

def _depuis_ratios(siren):
    rows = {}
    r = get(RATIOS, params={"where": f'siren="{siren}"', "limit": 50}, timeout=20).json()
    for rec in r.get("results", []):
        ca, ebe, rn, an = _cherche(rec)
        if an is None or all(x is None for x in (ca, ebe, rn)):
            continue
        rows.setdefault(an, {"annee": an, "ca": ca, "ebe": ebe, "resultat_net": rn,
                             "source": "Ratios BCE/INPI"})
    return rows

def indicateurs(rows):
    prev = None
    for r in rows:
        ca, rn, ebe = r.get("ca"), r.get("resultat_net"), r.get("ebe")
        r["marge_nette"] = round(rn / ca * 100, 1) if ca and rn is not None else None
        r["marge_ebe"] = round(ebe / ca * 100, 1) if ca and ebe is not None else None
        r["croissance_ca"] = (round((ca - prev) / abs(prev) * 100, 1)
                              if ca is not None and prev not in (None, 0) else None)
        prev = ca if ca is not None else prev
    return rows

def get_finances(c):
    """Fusionne les deux sources. Ne lève jamais d'exception : renvoie aussi un message d'état."""
    rows, note = _depuis_entreprise(c), None
    try:
        for an, r in _depuis_ratios(c["siren"]).items():
            base = rows.setdefault(an, {"annee": an, "ca": None, "ebe": None,
                                        "resultat_net": None, "source": r["source"]})
            for champ in ("ca", "ebe", "resultat_net"):
                if base.get(champ) is None and r.get(champ) is not None:
                    base[champ] = r[champ]
    except Exception as e:
        note = f"Ratios BCE/INPI indisponibles ({type(e).__name__})"
    return {"rows": indicateurs(sorted(rows.values(), key=lambda x: x["annee"])), "note": note}
