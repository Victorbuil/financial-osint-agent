import os
import streamlit as st
import plotly.graph_objects as go
import networkx as nx
from urllib.parse import quote
from pyvis.network import Network
import streamlit.components.v1 as components

from collector.sirene import get_company, libelle_effectif, rechercher
from collector.bodacc import get_annonces, analyse
from collector.sanctions import load_registre, screen
from collector.news import get_news
from collector.finances import get_finances
from collector.mandats import autres_mandats
from collector.liens import lien_entreprise, liens_finances, liens_rapport
from collector.dates import date_fr
from scoring.risk_engine import compute, extraire_features
from reporting.report_generator import build_text, build_pdf
from assistant.llm import PROVIDERS, chat, LLMError
from assistant.dossier import SYSTEM_PROMPT, construire_dossier
from assistant.local import repondre

st.set_page_config(page_title="Financial OSINT Agent", layout="wide")
st.title("🕵️ Financial OSINT Agent — entreprises françaises")
st.caption("Sources : Recherche d'Entreprises (INSEE/INPI), BODACC (DILA), "
           "registre national des gels (DG Trésor), Google Actualités.")

LIEN = lambda titre: st.column_config.LinkColumn(titre, display_text="Ouvrir ↗")

# ---------- barre latérale : assistant ----------
MODE_LOCAL = "Assistant intégré (gratuit, sans clé)"
with st.sidebar:
    st.header("🤖 Assistant")
    prov = st.selectbox("Mode", [MODE_LOCAL] + list(PROVIDERS))
    modele, cle = "", ""
    if prov == MODE_LOCAL:
        st.caption("Gratuit et sans clé : répond aux questions sur le tableau de bord à partir des données "
                   "collectées, sans rien envoyer à un tiers. Il comprend un nombre limité de sujets. "
                   "Pour des questions libres, choisis un assistant IA.")
    else:
        cfg = PROVIDERS[prov]
        modele = st.text_input("Modèle", value=cfg["model"], key=f"modele_{prov}")
        cle_env = os.environ.get(cfg["env"], "")
        cle_saisie = st.text_input("Clé API", type="password", key=f"cle_{prov}",
                                   placeholder="Clé déjà configurée" if cle_env else "Colle ta clé ici")
        cle = cle_saisie or cle_env
        st.caption(cfg["aide"])
        st.caption("La clé reste dans ta session et n'est jamais enregistrée. Le dossier de l'entreprise "
                   "analysée (données publiques) est envoyé au fournisseur choisi.")
    st.divider()
    if st.button("🔄 Relancer l'analyse", use_container_width=True):
        st.cache_data.clear()
        st.session_state["analyse_siren"] = None

# ---------- cache ----------
@st.cache_resource(ttl=86400, show_spinner="Chargement du registre national des gels…")
def registre():
    return load_registre()

@st.cache_data(ttl=3600, show_spinner=False)
def company(siren):
    return get_company(siren)

@st.cache_data(ttl=3600, show_spinner=False)
def annonces_bodacc(siren):
    return get_annonces(siren)

@st.cache_data(ttl=1800, show_spinner=False)
def actualites(nom):
    return get_news(nom)

@st.cache_data(ttl=600, show_spinner=False)
def recherche(q):
    return rechercher(q)

# ---------- utilitaires ----------
def cibles_gels(c):
    out = [{"nom": c["nom_complet"], "annee": None, "type": "morale"}]
    for d in c.get("dirigeants", []) or []:
        if d.get("type_dirigeant") == "personne morale":
            if d.get("denomination"):
                out.append({"nom": d["denomination"], "annee": None, "type": "morale"})
        else:
            p = (d.get("prenoms") or "").split(",")[0].strip()
            nom = f"{p} {d.get('nom', '')}".strip()
            try:
                annee = int(d.get("annee_de_naissance"))
            except (TypeError, ValueError):
                annee = None
            if nom:
                out.append({"nom": nom, "annee": annee, "type": "physique"})
    return out

def graphe(c, profondeur=2):
    G = nx.Graph()
    liens, vus = [], set()

    def ajouter(ligne):
        cle = (ligne["Type"], ligne["Nom"], ligne["Rattaché à"])
        if cle not in vus:
            vus.add(cle)
            liens.append(ligne)

    def add(comp, niv):
        nom = comp.get("nom_complet", comp["siren"])
        G.add_node(nom, color="#1565c0", size=28, title=f"{nom} - SIREN {comp['siren']}")
        if niv == 1:
            ajouter({"Type": "Société analysée", "Nom": nom, "Rôle": "—",
                     "Rattaché à": "—", "Source": lien_entreprise(comp["siren"])})
        for d in comp.get("dirigeants", []) or []:
            qualite = d.get("qualite", "")
            if d.get("type_dirigeant") == "personne morale":
                lbl = d.get("denomination") or d.get("siren") or "?"
                siren_d = d.get("siren")
                G.add_node(lbl, color="#6a1b9a", size=22, title=f"{lbl} - {qualite}")
                G.add_edge(nom, lbl, title=qualite)
                ajouter({"Type": "Société dirigeante", "Nom": lbl, "Rôle": qualite,
                         "Rattaché à": nom, "Source": lien_entreprise(siren_d or comp["siren"])})
                if niv < profondeur and siren_d:
                    try:
                        sub = company(siren_d)
                        if sub:
                            add(sub, niv + 1)
                    except Exception:
                        pass
            else:
                p = (d.get("prenoms") or "").split(",")[0].strip()
                lbl = f"{p} {d.get('nom', '')}".strip()
                G.add_node(lbl, color="#00897b", size=16, title=f"{lbl} - {qualite}")
                G.add_edge(nom, lbl, title=qualite)
                ajouter({"Type": "Dirigeant", "Nom": lbl, "Rôle": qualite,
                         "Rattaché à": nom, "Source": lien_entreprise(comp["siren"])})
    add(c, 1)
    net = Network(height="500px", width="100%", notebook=False)
    net.from_nx(G)
    return net.generate_html(), liens

@st.cache_data(ttl=3600, show_spinner=False)
def graphe_cache(siren):
    return graphe(company(siren))

def analyser(siren):
    """Collecte complète. Appelée une seule fois par entreprise (résultat gardé en session)."""
    erreurs = []

    def safe(label, fn, *args, default=None):
        try:
            return fn(*args)
        except Exception as e:
            erreurs.append(f"{label} ({type(e).__name__})")
            return default

    try:
        c = company(siren)
    except Exception as e:
        return {"fatal": f"Impossible de joindre l'API Recherche d'Entreprises ({type(e).__name__}). "
                         "Réessaie dans quelques instants."}
    if not c:
        return {"fatal": "SIREN introuvable (ou entreprise non diffusible)."}
    annonces = safe("BODACC", annonces_bodacc, siren, default=[])
    flags = analyse(annonces)
    reg = safe("Registre des gels", registre, default={"date": None, "entries": []})
    hits = screen(cibles_gels(c), reg)
    news = safe("Presse", actualites, c["nom_complet"], default=[])
    fin = get_finances(c)
    if fin["note"]:
        erreurs.append(fin["note"])
    mandats = safe("Autres mandats des dirigeants", autres_mandats, c,
                   default={"rows": [], "tronque": False})
    res = compute(extraire_features(c, annonces, hits, news, fin["rows"], mandats["rows"]))
    return {"c": c, "annonces": annonces, "flags": flags, "reg_date": reg.get("date"), "hits": hits,
            "news": news, "fin": fin, "mandats": mandats, "res": res, "erreurs": erreurs}

# ---------- saisie ----------
saisie = st.text_input("SIREN ou nom d'entreprise", placeholder="Ex. : Danone, ou 552100554").strip()
if st.button("Analyser"):
    chiffres = saisie.replace(" ", "")
    st.session_state["candidats"] = None
    if chiffres.isdigit() and len(chiffres) == 9:
        st.session_state["siren"] = chiffres
    elif chiffres.isdigit():
        st.error("Un SIREN contient exactement 9 chiffres.")
    elif len(saisie) < 3:
        st.error("Saisis un nom d'entreprise (3 caractères minimum) ou un SIREN à 9 chiffres.")
    else:
        try:
            st.session_state["candidats"] = recherche(saisie)
            st.session_state["siren"] = None
        except Exception as e:
            st.error(f"Recherche impossible ({type(e).__name__}). Réessaie dans un instant.")

candidats = st.session_state.get("candidats")
if candidats is not None:
    if not candidats:
        st.warning("Aucune entreprise trouvée. Essaie un autre nom ou un SIREN.")
    else:
        idx = st.selectbox(
            "Plusieurs entreprises correspondent, choisis la bonne :", range(len(candidats)),
            format_func=lambda i: (f"{candidats[i]['nom']} - {candidats[i]['cp']} {candidats[i]['ville']} "
                                   f"(SIREN {candidats[i]['siren']}, NAF {candidats[i]['naf']}"
                                   f"{', cessée' if candidats[i]['etat'] == 'C' else ''})"))
        if st.button("Analyser cette entreprise"):
            st.session_state["siren"] = candidats[idx]["siren"]
            st.session_state["candidats"] = None
            st.rerun()

siren = st.session_state.get("siren")
if siren:
    if st.session_state.get("analyse_siren") != siren:
        with st.spinner("Collecte OSINT en cours…"):
            st.session_state["analyse"] = analyser(siren)
        st.session_state["analyse_siren"] = siren
        st.session_state["chat"] = []
    A = st.session_state["analyse"]
    if A.get("fatal"):
        st.error(A["fatal"])
        st.stop()

    c, annonces, flags, hits = A["c"], A["annonces"], A["flags"], A["hits"]
    news, fin, mandats, res, erreurs = A["news"], A["fin"], A["mandats"], A["res"], A["erreurs"]

    if erreurs:
        st.warning("Sources indisponibles, le score est partiel : " + " ; ".join(erreurs))

    col1, col2, col3 = st.columns(3)
    with col1:
        st.subheader("Profil")
        st.write(f"**{c['nom_complet']}**")
        st.write(f"SIREN : {c['siren']}")
        st.write(f"Création : {date_fr(c.get('date_creation'))}")
        st.write(f"Activité (NAF) : {c.get('activite_principale')}")
        st.write(f"Effectif : {libelle_effectif(c.get('tranche_effectif_salarie'))}")
    with col2:
        st.subheader("Risque")
        fig = go.Figure(go.Indicator(
            mode="gauge+number", value=res["score"], title={"text": res["niveau"]},
            gauge={"axis": {"range": [0, 100]}, "bar": {"color": res["couleur"]},
                   "steps": [{"range": [0, 20], "color": "#c8e6c9"},
                             {"range": [20, 50], "color": "#fff9c4"},
                             {"range": [50, 80], "color": "#ffe0b2"},
                             {"range": [80, 100], "color": "#ffcdd2"}]}))
        fig.update_layout(height=260, margin=dict(t=40, b=0))
        st.plotly_chart(fig, use_container_width=True)
    with col3:
        st.subheader("Alertes")
        st.write(("⚠️" if hits else "✅") + " Gel d'avoirs (registre DG Trésor)")
        st.write(("⚠️" if flags["procedure_collective"] else "✅") + " Procédure collective")
        st.write(("⚠️" if any(a["negatif"] for a in news) else "✅") + " Presse négative")

    t1, t2, t3, t4, t5, t6 = st.tabs(["Radar", "Timeline", "Réseau", "Actualités", "Rapport", "Finances"])

    with t1:
        axes = res["axes"]
        k, v = list(axes.keys()), list(axes.values())
        r = go.Figure(go.Scatterpolar(r=v + [v[0]], theta=k + [k[0]], fill="toself"))
        r.update_layout(polar=dict(radialaxis=dict(range=[0, 100])), showlegend=False)
        st.plotly_chart(r, use_container_width=True)
        if res["details"]:
            st.table([{"Facteur": l, "Points": p} for l, p, _ in res["details"]])

    with t2:
        evts = [{"_tri": c.get("date_creation") or "", "Date": date_fr(c.get("date_creation")),
                 "Événement": "Création de l'entreprise", "Source": lien_entreprise(siren)}]
        for a_ in annonces:
            evts.append({"_tri": a_.get("dateparution") or "",
                         "Date": date_fr(a_.get("dateparution")),
                         "Événement": f"{a_.get('familleavis_lib', '')} : {a_.get('typeavis_lib', '')}",
                         "Source": a_.get("url_complete")
                                   or f"https://www.bodacc.fr/pages/annonces-commerciales-liste/?q={siren}"})
        evts.sort(key=lambda e: e["_tri"], reverse=True)
        st.dataframe([{k_: v_ for k_, v_ in e.items() if k_ != "_tri"} for e in evts],
                     hide_index=True, use_container_width=True,
                     column_config={"Source": LIEN("Source")})
        st.caption("Du plus récent au plus ancien. Chaque annonce renvoie à sa publication officielle au BODACC (DILA).")

    with t3:
        html_graphe, liens = graphe_cache(siren)
        components.html(html_graphe, height=520)
        st.markdown("**Sources et vérification** : chaque ligne renvoie à la fiche officielle de la société concernée.")
        st.dataframe(liens, hide_index=True, use_container_width=True,
                     column_config={"Source": LIEN("Source")})
        st.caption("Dirigeants : données du RNE via l'API Recherche d'Entreprises. "
                   "Le lien d'un dirigeant mène à la fiche de la société où il apparaît.")
        st.markdown("**Autres mandats des dirigeants** (même nom, prénom et année de naissance)")
        if mandats["rows"]:
            nb_c = sum(1 for m_ in mandats["rows"] if m_["etat"] == "C")
            st.caption(f"{len(mandats['rows'])} société(s) liée(s), dont {nb_c} cessée(s). "
                       "Une société cessée n'est pas un signal négatif en soi : à interpréter.")
            st.dataframe([{"Dirigeant": m_["dirigeant"], "Société": m_["societe"], "Rôle": m_["qualite"],
                           "État": "Cessée" if m_["etat"] == "C" else "Active", "Source": m_["lien"]}
                          for m_ in mandats["rows"]], hide_index=True, use_container_width=True,
                         column_config={"Source": LIEN("Source")})
            if mandats.get("tronque"):
                st.caption("Résultats limités à 25 sociétés par dirigeant : décompte minimal.")
        else:
            st.caption("Aucun autre mandat retrouvé (ou dirigeants sans année de naissance renseignée).")

    with t4:
        q = quote('"' + c["nom_complet"] + '"')
        st.link_button("🔎 Voir tous les résultats sur Google Actualités",
                       f"https://news.google.com/search?q={q}&hl=fr&gl=FR&ceid=FR:fr")
        if news:
            st.caption(f"{len(news)} article(s), du plus récent au plus ancien.")
        else:
            st.info("Aucun article trouvé (ou source indisponible).")
        for a in news:
            st.markdown(f"{'🔴' if a['negatif'] else '⚪'} [{a['titre']}]({a['lien']})  \n"
                        f"*{a['source']} — {a['date']}*")

    with t5:
        txt = build_text(c, res, annonces, hits, news,
                         date_fr(A["reg_date"]) if A.get("reg_date") else None,
                         erreurs, fin["rows"], liens_rapport(siren))
        st.text(txt)
        if hits:
            st.warning("Vérifier l'identité avant toute conclusion : "
                       "« forte » = nom et année de naissance concordent ; "
                       "« faible » = nom proche, année de naissance inconnue d'un côté.")
            st.dataframe([{**h, "lien": "https://gels-avoirs.dgtresor.gouv.fr/"} for h in hits],
                         hide_index=True, use_container_width=True,
                         column_config={"lien": st.column_config.LinkColumn("Registre", display_text="Consulter ↗")})
            st.caption("Pas de lien direct par entrée : le lien ouvre le registre officiel, "
                       "où l'on retrouve la personne ou l'entité via son nom ou son IdRegistre.")
        st.download_button("📄 Télécharger le PDF", data=build_pdf(txt),
                           file_name=f"rapport_{siren}.pdf", mime="application/pdf")

    with t6:
        rows = fin["rows"]
        if not rows:
            st.info("Aucun compte publié pour cette entreprise (comptes confidentiels, non déposés "
                    "ou source indisponible). C'est fréquent pour les PME : à interpréter avec prudence.")
        else:
            def mm(v):
                return "n.d." if v is None else f"{v / 1e6:,.1f} M€".replace(",", " ")
            def pp(v):
                return "n.d." if v is None else f"{v:+.1f} %"
            st.table([{"Exercice": r_["annee"], "CA": mm(r_["ca"]), "EBE (≈ EBITDA)": mm(r_["ebe"]),
                       "Résultat net": mm(r_["resultat_net"]), "Croissance CA": pp(r_["croissance_ca"]),
                       "Marge nette": pp(r_["marge_nette"]).replace("+", ""),
                       "Source": r_.get("source", "")} for r_ in rows])
            g = go.Figure()
            for cle_, nom_ in (("ca", "CA"), ("ebe", "EBE"), ("resultat_net", "Résultat net")):
                pts = [(r_["annee"], r_[cle_] / 1e6) for r_ in rows if r_.get(cle_) is not None]
                if pts:
                    g.add_bar(x=[a for a, _ in pts], y=[val for _, val in pts], name=nom_)
            g.update_layout(barmode="group", yaxis_title="M€", xaxis=dict(type="category"),
                            height=360, margin=dict(t=20))
            st.plotly_chart(g, use_container_width=True)
            if all(r_.get("ebe") is None for r_ in rows):
                st.caption("EBE non disponible dans les sources ouvertes pour cette entreprise.")
            st.caption("Sources : Recherche d'Entreprises (INPI/RNE), ratios BCE/INPI. "
                       "Dernier exercice publié, parfois ancien.")
        st.markdown("**Vérifier les sources**")
        for lbl, url in liens_finances(siren):
            st.markdown(f"- [{lbl}]({url})")

    # ---------- assistant ----------
    st.divider()
    st.subheader("💬 Assistant")
    st.caption("Pose des questions sur ce dossier : l'assistant ne voit que les données collectées ci-dessus "
               "et cite ses sources. Ses réponses restent à vérifier.")
    historique = st.session_state.setdefault("chat", [])
    for m_ in historique:
        with st.chat_message(m_["role"]):
            st.markdown(m_["content"])

    rapides = {"📋 Résumer le dossier": "Fais un résumé structuré de ce dossier en 6 à 8 lignes.",
               "⚠️ Points d'attention": "Quels sont les principaux points d'attention de ce dossier, et pourquoi ?",
               "🔎 À vérifier en priorité": "Que dois-je vérifier en priorité, et où (liens du dossier) ?",
               "🧮 Expliquer le score": "Explique comment le score de ce dossier a été calculé."}
    cols = st.columns(len(rapides))
    question_rapide = None
    for col_, (lbl, q_) in zip(cols, rapides.items()):
        if col_.button(lbl, use_container_width=True):
            question_rapide = q_
    question = st.chat_input("Pose une question sur cette entreprise…") or question_rapide

    if question:
        with st.chat_message("user"):
            st.markdown(question)
        with st.chat_message("assistant"):
            reponse = None
            if prov == MODE_LOCAL:
                reponse = repondre(question, A, siren)
                st.markdown(reponse)
            elif not cle:
                st.warning("Renseigne une clé API dans la barre latérale, ou choisis « Assistant intégré » (gratuit).")
            elif not modele.strip():
                st.warning("Indique un nom de modèle dans la barre latérale.")
            else:
                with st.spinner("Réflexion…"):
                    try:
                        systeme = (SYSTEM_PROMPT + "\n\n<dossier>\n"
                                   + construire_dossier(A, siren) + "\n</dossier>")
                        reponse = chat(prov, cle, modele.strip(), systeme,
                                       historique + [{"role": "user", "content": question}])
                        st.markdown(reponse)
                    except LLMError as e:
                        st.error(str(e))
            if reponse:
                historique.append({"role": "user", "content": question})
                historique.append({"role": "assistant", "content": reponse})
