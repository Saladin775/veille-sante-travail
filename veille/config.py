"""Réglages de la veille : sources, catégories et filtres de pertinence.

C'est le seul fichier à modifier pour ajouter une source ou ajuster les filtres.
"""

# Catégories affichées sur le site
REGLEMENTATION = "Réglementation"
JURISPRUDENCE = "Jurisprudence"
RECOMMANDATIONS = "Recommandations et avis"
ETUDES = "Études et données"

# Flux RSS : (identifiant, nom affiché, catégorie, url, filtrer par mots-clés ?)
RSS_FEEDS = [
    ("anses", "ANSES", RECOMMANDATIONS, "https://www.anses.fr/fr/theme-sante-travail.rss", False),
    ("spf-maladies-travail", "Santé publique France", ETUDES, "https://www.santepubliquefrance.fr/rss/1048", False),
    ("spf-travailleurs", "Santé publique France", ETUDES, "https://www.santepubliquefrance.fr/rss/951", False),
    ("spf-tms", "Santé publique France", ETUDES, "https://www.santepubliquefrance.fr/rss/1049", False),
    ("spf-agents-physiques", "Santé publique France", ETUDES, "https://www.santepubliquefrance.fr/rss/1080", True),
    ("spf-chimiques", "Santé publique France", ETUDES, "https://www.santepubliquefrance.fr/rss/1081", True),
    ("spf-amiante", "Santé publique France", ETUDES, "https://www.santepubliquefrance.fr/rss/1073", False),
]

# EU-OSHA : page des publications (le flux RSS est défectueux)
EUOSHA_URL = "https://osha.europa.eu/en/publications"

# Requête PubMed : MeSH santé au travail, restreinte aux revues de référence
# pour éviter des centaines d'articles par semaine.
PUBMED_JOURNALS = [
    "Occup Environ Med",
    "Scand J Work Environ Health",
    "Am J Ind Med",
    "Int Arch Occup Environ Health",
    "J Occup Health",
    "Ann Work Expo Health",
    "Occup Med (Lond)",
    "J Occup Environ Med",
    "Saf Health Work",
    "Int J Occup Med Environ Health",
]
PUBMED_QUERY = (
    "(" + " OR ".join(f'"{j}"[ta]' for j in PUBMED_JOURNALS) + ")"
    " AND (journal article[pt] OR review[pt] OR systematic review[pt])"
    ' NOT (editorial[pt] OR letter[pt] OR comment[pt] OR "published erratum"[pt] OR "retraction of publication"[pt])'
)
PUBMED_DAYS = 3  # fenêtre de recherche, en jours (chevauchement volontaire)

# Journal officiel : un texte est retenu si son titre contient un de ces mots-clés…
JORF_KEYWORDS = [
    "santé au travail", "médecin du travail", "médecine du travail",
    "prévention et de santé au travail", "services de santé au travail",
    "accident du travail", "accidents du travail", "maladie professionnelle",
    "maladies professionnelles", "risques professionnels", "risque professionnel",
    "conditions de travail", "sécurité au travail", "santé et sécurité",
    "exposition professionnelle", "expositions professionnelles", "travailleurs exposés",
    "valeurs limites", "agents chimiques", "cancérogène", "mutagène", "reprotoxique",
    "amiante", "rayonnements ionisants", "rayonnements optiques", "champs électromagnétiques",
    "bruit", "vibrations", "équipements de protection", "pénibilité", "prévention des risques",
    "inaptitude", "aptitude médicale", "suivi individuel de l'état de santé", "visite médicale",
    "infirmier en santé au travail", "télétravail", "harcèlement", "risques psychosociaux",
    "code du travail", "quatrième partie du code du travail", "partie réglementaire du code du travail",
    "fortes chaleurs", "travail de nuit", "travailleurs handicapés", "travailleurs saisonniers",
]
# …ou si le corps du texte contient une de ces expressions (plus spécifiques, car un texte
# peut concerner la médecine du travail sans le dire dans son titre, ex. décret DMP).
JORF_BODY_KEYWORDS = [
    "médecin du travail", "médecins du travail", "médecine du travail", "santé au travail",
    "dossier médical en santé au travail", "service de prévention et de santé au travail",
    "services de prévention et de santé au travail", "infirmier en santé au travail",
    "maladie professionnelle", "maladies professionnelles", "accident du travail",
]
# …et seulement s'il est de cette nature…
JORF_NATURES = {"LOI", "ORDONNANCE", "DECRET", "ARRETE", "CIRCULAIRE", "AVIS", "DECISION", "INSTRUCTION"}
# …et ne contient aucun de ces mots (textes administratifs sans intérêt médical).
JORF_EXCLUDE = [
    "portant nomination", "portant désignation", "nommant", "mettant fin aux fonctions",
    "promotion", "tableau d'avancement", "concours", "examen professionnel", "jury",
    "délégation de signature", "portant extension", "extension d'avenant", "extension d'un avenant",
    "extension d'accord", "élargissement", "détachement", "agrément de la liste",
    "liste des personnes autorisées à exercer", "spécialités pharmaceutiques",
    "recrutement", "extension d'un accord", "dotations",
    "brevet de technicien", "certificat de spécialisation", "diplôme", "baccalauréat", "certificat d'aptitude professionnelle",
    "avis de vacance", "de finances", "organisation de la direction", "traitement automatisé de données à caractère personnel dénommé « sirh",
]

# INRS : pas de flux RSS, on lit la page des actualités
INRS_URL = "https://www.inrs.fr/actualites.html"

# Jurisprudence : archives open data de la DILA (sans clé).
JURI_MAX_AGE_DAYS = 90  # les archives contiennent parfois des décisions anciennes ajoutées tardivement
_SST = [
    "médecin du travail", "médecins du travail", "médecine du travail", "santé au travail",
    "service de prévention et de santé au travail", "inaptitude", "inapte", "visite de reprise",
    "accident du travail", "maladie professionnelle", "faute inexcusable", "obligation de sécurité",
    "harcèlement moral", "harcèlement sexuel", "risques psychosociaux", "épuisement professionnel",
    "amiante", "préjudice d'anxiété", "risques professionnels", "conditions de travail",
    "état de santé", "handicap",
]
# Chambre de la Cour de cassation -> (mots-clés cherchés dans le sommaire, mots-clés cherchés dans l'arrêt entier)
CASS_CHAMBRES = {
    "CHAMBRE_SOCIALE": (_SST, ["médecin du travail", "médecins du travail", "inaptitude"]),
    "CHAMBRE_CIVILE_2": (["accident du travail", "maladie professionnelle", "risques professionnels", "amiante"], []),
    "CHAMBRE_CRIMINELLE": (["accident du travail", "sécurité des travailleurs", "hygiène et sécurité",
                            "harcèlement moral", "blessures involontaires", "homicide involontaire", "amiante"], []),
    "ASSEMBLEE_PLENIERE": (_SST, []),
    "CHAMBRE_MIXTE": (_SST, []),
}
JADE_KEYWORDS = [
    "médecin du travail", "médecins du travail", "médecine du travail", "médecine de prévention",
    "santé au travail", "service de prévention et de santé au travail", "inaptitude",
    "maladie professionnelle", "accident de service", "imputabilité au service", "accident du travail",
    "conseil médical", "comité médical", "harcèlement moral", "risques psychosociaux", "amiante",
    "inspection du travail", "obligation de sécurité",
]

# Cour de cassation (Judilibre, via PISTE) : remplacé par les archives DILA ci-dessus, non utilisé.
JUDILIBRE_CHAMBERS = ["soc", "civ2"]  # sociale ; 2e civile (AT/MP, faute inexcusable)
JUDILIBRE_PUBLICATION = ["b"]          # arrêts publiés au Bulletin uniquement
JUDILIBRE_CIV2_KEYWORDS = ["accident du travail", "maladie professionnelle", "faute inexcusable", "risques professionnels"]

# Résumés par IA
SUMMARY_MODEL = "claude-opus-5-5"
SUMMARY_MAX_PER_RUN = 80  # garde-fou de coût
KEEP_DAYS = 365
RSS_MAX_AGE_DAYS = 45  # ignore les items plus anciens (évite l'historique au 1er lancement)           # durée de conservation des items
