from io import BytesIO
from xml.sax.saxutils import escape
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer

def _m(v):
    return "n.d." if v is None else f"{v / 1e6:,.1f} M€".replace(",", " ")

def build_text(company, res, bodacc, hits, news, date_registre=None,
               avertissements=None, fin=None, sources=None):
    nom = company.get("nom_complet", "Entreprise")
    proc = any("Procédure collective" in d[0] or "Liquidation" in d[0] for d in res["details"])
    neg = [a for a in news if a["negatif"]]
    fortes = [h for h in hits if h.get("confiance") == "forte"]
    L = [f"Analyse de risque : {nom} (SIREN {company['siren']})",
         f"Niveau global : {res['niveau']} ({res['score']}/100).", ""]
    if res["details"]:
        L.append("Facteurs de risque identifiés :")
        L += [f"- {lib} (+{p})" for lib, p, _ in res["details"]]
    else:
        L.append("Aucun facteur de risque identifié sur les sources consultées.")
    gels = ("aucune correspondance sur l'entreprise et ses dirigeants." if not hits else
            f"{len(fortes)} correspondance(s) forte(s), {len(hits) - len(fortes)} homonymie(s) "
            "possible(s) à vérifier manuellement.")
    L += ["",
          f"BODACC : {len(bodacc)} annonce(s) analysée(s). "
          + ("Une procédure collective est mentionnée." if proc else "Aucune procédure collective détectée."),
          "Gels d'avoirs (registre national DG Trésor"
          + (f", publication du {date_registre}" if date_registre else "") + ") : " + gels,
          f"Presse : {len(news)} article(s) récent(s), dont {len(neg)} à tonalité négative."]
    if fin:
        d = fin[-1]
        L += ["", f"Dernier exercice publié ({d['annee']}) : CA {_m(d['ca'])}, "
                  f"EBE {_m(d['ebe'])}, résultat net {_m(d['resultat_net'])}."]
    else:
        L += ["", "Finances : aucun compte publié dans les sources ouvertes consultées."]
    if avertissements:
        L += ["", "Sources indisponibles lors de l'analyse (résultat partiel) : " + " ; ".join(avertissements)]
    if sources:
        L += ["", "Sources à consulter pour vérification :"] + [f"- {lbl} : {url}" for lbl, url in sources]
    L += ["", "Limites : analyse indicative fondée sur des données publiques ; les homonymies "
              "et l'absence de signal ne valent pas conclusion de conformité."]
    return "\n".join(L)

def build_pdf(text) -> bytes:
    st = getSampleStyleSheet()
    buf = BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4)
    story = []
    for line in text.split("\n"):
        style = st["Title"] if line.startswith("Analyse") else st["Normal"]
        story += [Paragraph(escape(line) if line else "&nbsp;", style), Spacer(1, 6)]
    doc.build(story)
    return buf.getvalue()
