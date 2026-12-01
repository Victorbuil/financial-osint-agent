from datetime import date
from collector.bodacc import analyse

# clé : (points, axe, libellé). Un seul endroit pour ajuster le barème.
POIDS = {
    "jeune":           (15, "Financier",  "Entreprise de moins de 3 ans"),
    "cessee":          (40, "Juridique",  "Entreprise cessée"),
    "procedure":       (40, "Juridique",  "Procédure collective au BODACC"),
    "liquidation":     (70, "Juridique",  "Liquidation mentionnée"),
    "chgt_dirigeants": (20, "Financier",  "Changements de dirigeants répétés (3 ans)"),
    "pertes_2":        (20, "Financier",  "Pertes sur deux exercices consécutifs"),
    "perte_1":         (10, "Financier",  "Résultat net négatif au dernier exercice publié"),
    "ca_baisse":       (10, "Financier",  "Chiffre d'affaires en baisse de plus de 20 %"),
    "comptes_absents": (10, "Financier",  "Aucun dépôt de comptes au BODACC (entreprise de plus de 3 ans)"),
    "etab_fermes":     (10, "Financier",  "Plus de la moitié des établissements fermés"),
    "mandats_cesses":  (15, "Juridique",  "Dirigeant lié à 3 sociétés cessées ou plus"),
    "gel_fort":        (80, "Sanctions",  "Correspondance forte au registre national des gels"),
    "gel_faible":      (30, "Sanctions",  "Homonymie possible au registre des gels (à vérifier)"),
    "presse_negative": (15, "Réputation", "Actualités négatives"),
}
# signaux recalculables à une date passée (backtest sans fuite d'information)
RECONSTRUCTIBLES = ["jeune", "chgt_dirigeants", "pertes_2", "perte_1", "ca_baisse", "comptes_absents"]

def niveau(score):
    if score < 20: return "FAIBLE", "#2e7d32"
    if score < 50: return "MODÉRÉ", "#f9a825"
    if score < 80: return "ÉLEVÉ", "#ef6c00"
    return "CRITIQUE", "#c62828"

def extraire_features(c, annonces, hits=None, news=None, fin_rows=None, mandats=None, T=None):
    """Signaux actifs. T = date de référence (backtest) ; None = analyse en direct."""
    live = T is None
    ref = T or date.today()
    if not live:
        annonces = [a for a in annonces if (a.get("dateparution") or "") < ref.isoformat()]
    flags = analyse(annonces, ref=ref)
    f = set()
    creation = (c.get("date_creation") or "")[:4]
    age = ref.year - int(creation) if creation.isdigit() else None

    if age is not None and age < 3:
        f.add("jeune")
    if live and flags["procedure_collective"]:
        f.add("procedure")
    if live and flags["liquidation"]:
        f.add("liquidation")
    if flags["nb_changements_dirigeants"] >= 3:
        f.add("chgt_dirigeants")

    rows = [r for r in (fin_rows or []) if live or r["annee"] <= ref.year - 2]
    rn = [r for r in rows if r.get("resultat_net") is not None]
    if len(rn) >= 2 and rn[-1]["resultat_net"] < 0 and rn[-2]["resultat_net"] < 0:
        f.add("pertes_2")
    elif rn and rn[-1]["resultat_net"] < 0:
        f.add("perte_1")
    ca = [r for r in rows if r.get("croissance_ca") is not None]
    if ca and ca[-1]["croissance_ca"] <= -20:
        f.add("ca_baisse")

    if age is not None and age > 3 and not any(
            "compte" in (a.get("familleavis_lib") or "").lower() for a in annonces):
        f.add("comptes_absents")

    if live:
        if c.get("etat_administratif") == "C":
            f.add("cessee")
        tot, ouv = c.get("nombre_etablissements"), c.get("nombre_etablissements_ouverts")
        if isinstance(tot, int) and isinstance(ouv, int) and tot >= 4 and ouv / tot < 0.5:
            f.add("etab_fermes")
        if sum(1 for m in (mandats or []) if m.get("etat") == "C") >= 3:
            f.add("mandats_cesses")
        if any(h.get("confiance") == "forte" for h in (hits or [])):
            f.add("gel_fort")
        elif hits:
            f.add("gel_faible")
        if any(a.get("negatif") for a in (news or [])):
            f.add("presse_negative")
    return f

def compute(features, poids=None):
    P = poids or POIDS
    items = [(P[k][2], P[k][0], P[k][1]) for k in P if k in features]
    score = min(100, sum(p for _, p, _ in items))
    axes = {a: 0 for a in ["Juridique", "Financier", "Sanctions", "Réputation"]}
    for _, p, a in items:
        axes[a] = min(100, axes[a] + p)
    lvl, color = niveau(score)
    return {"score": score, "niveau": lvl, "couleur": color, "details": items, "axes": axes}
