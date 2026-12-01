from urllib.parse import quote

def lien_entreprise(siren):
    return f"https://annuaire-entreprises.data.gouv.fr/entreprise/{siren}"

def liens_finances(siren):
    where = quote(f'siren="{siren}"')
    return [
        ("Fiche officielle : Annuaire des Entreprises", lien_entreprise(siren)),
        ("Comptes et actes : INPI (data.inpi.fr)", f"https://data.inpi.fr/entreprises/{siren}?q={siren}#{siren}"),
        ("Données brutes : API Recherche d'Entreprises", f"https://recherche-entreprises.api.gouv.fr/search?q={siren}"),
        ("Données brutes : ratios BCE/INPI (requête)",
         f"https://data.economie.gouv.fr/api/explore/v2.1/catalog/datasets/ratios_inpi_bce/records?where={where}"),
        ("Jeu de données : ratios BCE/INPI", "https://data.economie.gouv.fr/explore/dataset/ratios_inpi_bce/information/"),
    ]

def liens_rapport(siren):
    return liens_finances(siren) + [
        ("Registre national des gels (DG Trésor)", "https://gels-avoirs.dgtresor.gouv.fr/"),
        ("BODACC (DILA)", "https://www.bodacc.fr/"),
    ]
