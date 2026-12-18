# Veille santé au travail

Agrégateur quotidien de sources officielles en médecine du travail, avec un résumé de 5 lignes par item.

## Fonctionnement

Chaque matin, GitHub Actions lance `python -m veille`, qui :

1. lit les sources configurées dans `veille/config.py` (Journal officiel, Santé publique France, EU-OSHA, PubMed, INRS, ANSES, Cour de cassation) ;
2. ajoute les nouveautés à `data/items.json` ;
3. fait résumer chaque nouvel item par Claude ;
4. régénère la page `site/index.html`.

`data/state.json` indique, pour la dernière exécution, combien d'items chaque source a renvoyés et les sources en erreur.

## Réglages

Tout est dans `veille/config.py` : flux RSS, revues PubMed, mots-clés et exclusions du Journal officiel, modèle de résumé.

## Secrets GitHub (Settings → Secrets and variables → Actions)

| Nom | Rôle | Obligatoire |
|---|---|---|
| `ANTHROPIC_API_KEY` | résumés par IA | oui, sinon pas de résumé |
| `JUDILIBRE_KEY_ID` | Cour de cassation (compte PISTE gratuit) | non, la source est ignorée sans |
| `NCBI_API_KEY` | PubMed, débit plus élevé | non |

Variable facultative `VEILLE_MODEL` pour changer de modèle de résumé.

## Lancer en local

```bash
pip install -r requirements.txt
python -m veille
open site/index.html
```
