import json
from datetime import date, timedelta
from collector.http import get

URL = ("https://bodacc-datadila.opendatasoft.com/api/explore/v2.1/"
       "catalog/datasets/annonces-commerciales/records")

def get_annonces(siren: str, limit: int = 100):
    params = {"where": f'registre:"{siren}"',
              "order_by": "dateparution desc", "limit": limit}
    rows = get(URL, params=params, timeout=20).json().get("results", [])
    return [a for a in rows
            if any(siren in (s or "").replace(" ", "") for s in (a.get("registre") or []))]

def _txt(a):
    return json.dumps(a, ensure_ascii=False).lower()

def analyse(annonces, ref=None):
    ref = ref or date.today()
    collectives = [a for a in annonces
                   if "collective" in (a.get("familleavis") or "").lower()
                   or "collective" in (a.get("familleavis_lib") or "").lower()]
    liquidation = any("liquidation" in _txt(a) for a in collectives)
    limite = (ref - timedelta(days=1095)).isoformat()
    mots = ("dirigeant", "gérant", "gerant", "président", "president",
            "directeur général", "administrateur")
    changements = [a for a in annonces
                   if "modification" in (a.get("familleavis_lib") or "").lower()
                   and (a.get("dateparution") or "") >= limite
                   and any(m in _txt(a) for m in mots)]
    return {"procedure_collective": len(collectives) > 0,
            "liquidation": liquidation,
            "nb_changements_dirigeants": len(changements)}
