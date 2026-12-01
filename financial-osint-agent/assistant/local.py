import re, unicodedata
from collector.dates import date_fr
from collector.liens import lien_entreprise, liens_finances
from collector.sirene import libelle_effectif
from scoring.risk_engine import POIDS
from assistant.dossier import _detail

REGISTRE = "https://gels-avoirs.dgtresor.gouv.fr/"

def _n(s):
    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    return re.sub(r"[^a-z0-9 ]", " ", s)

def _m(v):
    return "n.d." if v is None else f"{v / 1e6:,.1f} M€".replace(",", " ")

def _p(v):
    return "n.d." if v is None else f"{v:+.1f} %"

def _collectives(A):
    return [a for a in A["annonces"]
            if "collective" in (a.get("familleavis") or "").lower()
            or "collective" in (a.get("familleavis_lib") or "").lower()]

def _lien_annonce(a, siren):
    return a.get("url_complete") or f"https://www.bodacc.fr/pages/annonces-commerciales-liste/?q={siren}"

# ---------------------------------------------------------------- réponses
def _identite(A, siren):
    c = A["c"]
    etat = "cessée" if c.get("etat_administratif") == "C" else "active"
    code = c.get("tranche_effectif_salarie")
    L = [f"**{c.get('nom_complet')}** (SIREN {c['siren']}), entreprise {etat}.",
         f"- Création : {date_fr(c.get('date_creation'))}",
         f"- Activité (NAF) : {c.get('activite_principale')}",
         f"- Effectif : {libelle_effectif(code)}"
         + (" (fréquent pour une société de sièges sociaux ou une holding)" if code == "NN" else ""),
         f"- Établissements : {c.get('nombre_etablissements_ouverts')} ouverts sur {c.get('nombre_etablissements')}",
         f"- Source : [Fiche officielle]({lien_entreprise(siren)})"]
    return "\n".join(L)

def _resume(A, siren):
    c, res = A["c"], A["res"]
    etat = "cessée" if c.get("etat_administratif") == "C" else "active"
    L = [f"**{c.get('nom_complet')}** (SIREN {c['siren']}) : entreprise {etat}, créée le "
         f"{date_fr(c.get('date_creation'))}, activité {c.get('activite_principale')}. "
         f"Score de risque **{res['score']}/100 ({res['niveau']})**."]
    if res["details"]:
        top = sorted(res["details"], key=lambda x: -x[1])[:4]
        L.append("Principaux facteurs : " + " ; ".join(f"{lib} (+{p})" for lib, p, _ in top) + ".")
    else:
        L.append("Aucun facteur de risque déclenché.")
    coll = _collectives(A)
    L.append(f"- BODACC : {len(A['annonces'])} annonce(s)"
             + (f", dont {len(coll)} relevant des procédures collectives." if coll else ", aucune procédure collective."))
    L.append("- Gels d'avoirs : " + (f"{len(A['hits'])} correspondance(s) à vérifier." if A["hits"] else "aucune correspondance."))
    neg = [a for a in A["news"] if a["negatif"]]
    L.append(f"- Presse : {len(A['news'])} article(s), dont {len(neg)} à tonalité négative (repérage par mots-clés).")
    rows = A["fin"]["rows"]
    if rows:
        d = rows[-1]
        L.append(f"- Finances ({d['annee']}) : CA {_m(d['ca'])}, résultat net {_m(d['resultat_net'])}.")
    else:
        L.append("- Finances : aucun compte publié dans les sources ouvertes.")
    L.append(f"- Source : [Fiche officielle]({lien_entreprise(siren)})")
    return "\n".join(L)

def _score(A, siren):
    res = A["res"]
    L = [f"Le score est de **{res['score']}/100** (niveau **{res['niveau']}**).",
         "Il additionne des points pour chaque signal détecté, plafonné à 100. Seuils : moins de 20 faible, "
         "moins de 50 modéré, moins de 80 élevé, 80 et plus critique."]
    if res["details"]:
        L.append("Signaux déclenchés :")
        L += [f"- {lib} : +{p} points (axe {axe})" for lib, p, axe in res["details"]]
    else:
        L.append("Aucun signal n'est déclenché pour cette entreprise.")
    declenches = {d[0] for d in res["details"]}
    autres = [v[2] for v in POIDS.values() if v[2] not in declenches]
    if autres:
        L.append("Signaux du barème non déclenchés : " + " ; ".join(autres[:8]) + ("..." if len(autres) > 8 else "") + ".")
    L.append("Le barème est indicatif : ce sont des points d'attention, pas une prédiction de défaillance.")
    return "\n".join(L)

def _alertes(A, siren):
    res = A["res"]
    if not res["details"]:
        return ("Aucun point d'attention n'est déclenché sur les sources consultées. "
                "Ce n'est pas une garantie : les données publiques sont parfois incomplètes.")
    L = ["Points d'attention relevés, du plus pesant au plus léger :"]
    L += [f"- {lib} (+{p}, axe {axe})" for lib, p, axe in sorted(res["details"], key=lambda x: -x[1])]
    L.append("Ce sont des éléments à vérifier, jamais des conclusions. Demande « que vérifier en priorité » "
             "pour obtenir les liens de contrôle.")
    return "\n".join(L)

def _verifier(A, siren):
    L, n = ["Voici ce que je vérifierais en priorité, avec les liens :"], 0
    if A["hits"]:
        n += 1
        L.append(f"{n}. **Gels d'avoirs** : contrôler l'identité des {len(A['hits'])} correspondance(s) "
                 f"sur le [registre officiel]({REGISTRE}) (nom et année de naissance).")
    coll = _collectives(A)
    if coll:
        n += 1
        L.append(f"{n}. **Procédure collective** : lire les annonces BODACC : "
                 + ", ".join(f"[{date_fr(a.get('dateparution'))}]({_lien_annonce(a, siren)})" for a in coll[:3]) + ".")
    neg = [a for a in A["news"] if a["negatif"]]
    if neg:
        n += 1
        L.append(f"{n}. **Presse à tonalité négative** : lire "
                 + ", ".join(f"[{a['source'] or 'article'} ({a['date']})]({a['lien']})" for a in neg[:3])
                 + ", et confirmer qu'il s'agit bien de la même entreprise.")
    if not A["fin"]["rows"]:
        n += 1
        L.append(f"{n}. **Comptes** : aucun compte dans les sources ouvertes ; consulter "
                 f"[l'INPI]({liens_finances(siren)[1][1]}).")
    cess = [m for m in A["mandats"]["rows"] if m["etat"] == "C"]
    if cess:
        n += 1
        L.append(f"{n}. **Autres mandats** : {len(cess)} société(s) cessée(s) liée(s) aux dirigeants : "
                 + ", ".join(f"[{m['societe']}]({m['lien']})" for m in cess[:3]) + ".")
    n += 1
    L.append(f"{n}. **Identité** : croiser avec la [fiche officielle]({lien_entreprise(siren)}).")
    L.append("Ces vérifications sont des pistes de contrôle, pas une conclusion.")
    return "\n".join(L)

def _gels(A, siren):
    pub = f" (publication du {date_fr(A['reg_date'])})" if A.get("reg_date") else ""
    indispo = any("Registre" in e for e in A["erreurs"])
    if indispo:
        return f"Le registre national des gels n'était pas disponible lors de l'analyse : [consulter le registre]({REGISTRE})."
    if not A["hits"]:
        return (f"Aucune correspondance dans le registre national des gels{pub} pour l'entreprise et ses dirigeants. "
                f"L'absence de correspondance ne vaut pas conformité. [Registre officiel]({REGISTRE})")
    L = [f"{len(A['hits'])} correspondance(s) dans le registre national des gels{pub} :"]
    for h in A["hits"]:
        L.append(f"- {h['correspondance']} ({h['nature']}), confiance **{h['confiance']}**, "
                 f"IdRegistre {h['id_registre']}, recherché : {h['recherche']}")
    L.append("« forte » : nom et année de naissance concordent ; « faible » : nom proche, homonymie possible. "
             f"Vérifier l'identité sur le [registre officiel]({REGISTRE}).")
    return "\n".join(L)

def _bodacc(A, siren):
    ann = A["annonces"]
    if not ann:
        return "Aucune annonce BODACC pour cette entreprise dans les données collectées."
    coll = _collectives(A)
    L = [f"{len(ann)} annonce(s) au BODACC, dont {len(coll)} relevant des procédures collectives."]
    if coll:
        L.append("Procédures collectives :")
        for a in coll[:5]:
            L.append(f"- {date_fr(a.get('dateparution'))} : {a.get('typeavis_lib', '')} - "
                     f"{_detail(a)[:140]} [annonce]({_lien_annonce(a, siren)})")
    L.append("Annonces les plus récentes :")
    for a in ann[:5]:
        L.append(f"- {date_fr(a.get('dateparution'))} : {a.get('familleavis_lib', '')} ({a.get('typeavis_lib', '')}) "
                 f"[annonce]({_lien_annonce(a, siren)})")
    return "\n".join(L)

def _presse(A, siren):
    news = A["news"]
    if not news:
        return "Aucun article trouvé (ou source indisponible)."
    neg = [a for a in news if a["negatif"]]
    L = [f"{len(news)} article(s), du plus récent au plus ancien ; {len(neg)} à tonalité négative "
         "(repérage approximatif par mots-clés dans les titres)."]
    if neg:
        L.append("À tonalité négative :")
        L += [f"- {a['date']} | {a['source']} : [{a['titre']}]({a['lien']})" for a in neg[:4]]
    L.append("Les plus récents :")
    L += [f"- {a['date']} | {a['source']} : [{a['titre']}]({a['lien']})" for a in news[:5]]
    return "\n".join(L)

def _finances(A, siren):
    rows = A["fin"]["rows"]
    if not rows:
        return ("Aucun compte publié dans les sources ouvertes (comptes confidentiels, non déposés ou source "
                f"indisponible, fréquent pour les PME). Vérifier sur [l'INPI]({liens_finances(siren)[1][1]}).")
    L = ["Comptes publiés :"]
    for r in rows[-5:]:
        L.append(f"- {r['annee']} : CA {_m(r['ca'])}, EBE {_m(r['ebe'])}, résultat net {_m(r['resultat_net'])}, "
                 f"croissance du CA {_p(r['croissance_ca'])} ({r.get('source', '')})")
    sig = [lib for lib, _, axe in A["res"]["details"] if axe == "Financier"]
    if sig:
        L.append("Signaux financiers déclenchés : " + " ; ".join(sig) + ".")
    if all(r.get("ebe") is None for r in rows):
        L.append("L'EBE (≈ EBITDA) n'est pas disponible dans les sources ouvertes pour cette entreprise.")
    L.append(f"Sources : [Fiche officielle]({lien_entreprise(siren)}), [INPI]({liens_finances(siren)[1][1]}).")
    return "\n".join(L)

def _dirigeants(A, siren):
    c = A["c"]
    ds = c.get("dirigeants") or []
    L = []
    if ds:
        L.append(f"{len(ds)} dirigeant(s) déclaré(s) au RNE :")
        for d in ds[:12]:
            if d.get("type_dirigeant") == "personne morale":
                nom = d.get("denomination") or "?"
            else:
                nom = f"{(d.get('prenoms') or '').split(',')[0].strip()} {d.get('nom', '')}".strip()
            L.append(f"- {nom} ({d.get('qualite', 'qualité inconnue')})")
    else:
        L.append("Aucun dirigeant renseigné dans les données collectées.")
    m = A["mandats"]["rows"]
    if m:
        cess = sum(1 for x in m if x["etat"] == "C")
        L.append(f"Autres mandats retrouvés (même nom, prénom et année de naissance) : {len(m)}, dont {cess} cessée(s). "
                 "Une société cessée n'est pas un signal négatif en soi.")
        L += [f"- {x['dirigeant']} : [{x['societe']}]({x['lien']}) ({'cessée' if x['etat'] == 'C' else 'active'})"
              for x in m[:8]]
    else:
        L.append("Aucun autre mandat retrouvé.")
    L.append(f"Source : [Fiche officielle]({lien_entreprise(siren)})")
    return "\n".join(L)

def _actionnaires(A, siren):
    return ("Les actionnaires, le capital et les bénéficiaires effectifs ne figurent pas dans les données collectées. "
            f"Pistes : la [fiche officielle]({lien_entreprise(siren)}) et [l'INPI]({liens_finances(siren)[1][1]}).")

def _sources(A, siren):
    L = ["Sources et liens de vérification :", f"- [Fiche officielle]({lien_entreprise(siren)})"]
    L += [f"- [{lbl}]({url})" for lbl, url in liens_finances(siren)[1:]]
    L += [f"- [Registre national des gels (DG Trésor)]({REGISTRE})", "- [BODACC (DILA)](https://www.bodacc.fr/)"]
    return "\n".join(L)

def _limites(A, siren):
    return ("Limites à garder en tête :\n"
            "- Données publiques, parfois anciennes ou incomplètes (comptes absents pour beaucoup de PME).\n"
            "- Le score est indicatif : ce sont des points d'attention, pas une prédiction.\n"
            "- Les correspondances au registre des gels peuvent être des homonymies.\n"
            "- Le repérage de la presse négative se fait par mots-clés dans les titres.\n"
            "- Une cessation d'activité n'est pas un signal négatif en soi.")

# ---------------------------------------------------------------- aiguillage
# mot finissant par $ : mot entier ; sinon : début de mot
INTENTS = [
    ("resume", ["resum", "synthes", "dossier", "apercu", "en bref", "presente"], _resume),
    ("score", ["scor", "niveau", "calcul", "bareme", "poids", "points"], _score),
    ("alertes", ["attention", "alerte", "risque", "probleme", "inquiet", "suspect", "signal", "danger"], _alertes),
    ("verifier", ["verifi", "priorit", "controle", "croiser", "que faire", "a faire"], _verifier),
    ("gels", ["gel", "sanction", "registre", "avoirs", "embargo", "tresor"], _gels),
    ("bodacc", ["bodacc", "annonce", "procedure", "liquidation", "redressement", "sauvegarde",
                "judiciaire", "radiation", "jugement", "faillite"], _bodacc),
    ("presse", ["presse", "actualit", "article", "news", "media"], _presse),
    ("finances", ["financ", "chiffre d", "ca$", "ebe", "ebitda", "resultat", "benefice", "perte",
                  "bilan", "compte", "marge", "croissance", "rentab"], _finances),
    ("dirigeants", ["dirig", "president", "gerant", "mandat", "administrateur", "directeur", "pdg"], _dirigeants),
    ("actionnaires", ["actionnair", "capital", "associe", "beneficiaire", "detient", "proprietaire"], _actionnaires),
    ("identite", ["creation", "cree", "date", "age", "ancien", "effectif", "salarie", "etablissement",
                  "naf", "activite", "secteur"], _identite),
    ("sources", ["source", "lien", "url", "ou verifier"], _sources),
    ("limites", ["limite", "fiable", "confiance", "precis", "valide"], _limites),
]

FALLBACK = ("Je n'ai pas identifié le sujet de ta question. Je peux répondre sur : le **résumé** du dossier, le "
            "**score**, les **points d'attention**, les **vérifications à faire**, les **gels d'avoirs**, le "
            "**BODACC** (procédures collectives), la **presse**, les **finances**, les **dirigeants et mandats**, "
            "l'**identité** de l'entreprise, les **sources** et les **limites**.\n\n"
            "Pour des questions libres, choisis un assistant IA dans la barre latérale.")

def _match(kw, q):
    exact = kw.endswith("$")
    k = _n(kw.rstrip("$")).strip()
    return re.search(r"\b" + re.escape(k) + (r"\b" if exact else ""), q) is not None

def repondre(question, A, siren):
    q = _n(question)
    trouves = []
    for i, (nom, kws, fn) in enumerate(INTENTS):
        n = sum(1 for kw in kws if _match(kw, q))
        if n:
            trouves.append((-n, i, nom, fn))
    if not trouves:
        return FALLBACK
    trouves.sort()
    if any(t[2] == "resume" for t in trouves):
        choisis = [t for t in trouves if t[2] == "resume"][:1]
    else:
        choisis = trouves[:2]
    corps = "\n\n".join(fn(A, siren) for _, _, _, fn in choisis)
    return corps + "\n\n*Réponse composée à partir des données du tableau de bord, sans IA générative.*"
