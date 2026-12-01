# Financial OSINT Agent

Outil de screening d'entreprises françaises à partir de données publiques ouvertes.
Saisie d'un SIREN ou d'un nom, collecte automatique, score de risque explicable, rapport PDF.

**Démo :** https://financial-agent-osint-fr.streamlit.app/

## Fonctionnalités

- Recherche par SIREN ou par nom d'entreprise
- Score de risque de 0 à 100, avec le détail des signaux déclenchés (barème dans `scoring/risk_engine.py`)
- Timeline des annonces BODACC, réseau des dirigeants, autres mandats des dirigeants
- Données financières publiées (CA, résultat net, EBE quand disponible)
- Presse (Google Actualités), du plus récent au plus ancien
- Contrôle du registre national des gels d'avoirs, avec filtrage des homonymes par année de naissance
- Rapport PDF, avec un lien de vérification pour chaque donnée
- Assistant intégré (sans IA générative, gratuit) et option d'assistant IA avec clé personnelle

## Sources

- API Recherche d'Entreprises (INSEE / INPI)
- BODACC (DILA)
- Registre national des gels (DG Trésor)
- Ratios financiers BCE / INPI (data.economie.gouv.fr)
- Google Actualités (flux RSS)

## Limites

- Données publiques, parfois anciennes ou incomplètes (beaucoup de PME ne publient pas leurs comptes).
- Le score est indicatif : ce sont des points d'attention à vérifier, pas une prédiction de défaillance.
- Les correspondances au registre des gels peuvent être des homonymies.
- Le repérage de la presse négative se fait par mots-clés dans les titres.
- Ne constitue pas un contrôle de conformité réglementaire ni un conseil juridique.

## Lancer en local

    pip install -r requirements.txt
    streamlit run app.py

## Structure

- `collector/` : collecte des sources
- `scoring/` : barème de risque
- `reporting/` : rapport PDF
- `assistant/` : assistant sur le dossier
- `app.py` : interface Streamlit
