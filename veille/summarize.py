"""Résumé de chaque item en 5 lignes maximum, orienté pratique du médecin du travail."""
from __future__ import annotations

import os

import anthropic

from . import config

SYSTEM = """Tu rédiges une veille pour un médecin du travail français.
Pour chaque document, écris un résumé en français de 5 lignes maximum (environ 60 mots), sans titre ni puces :
- ce que dit le texte (mesure, résultat, décision), avec les chiffres ou articles clés ;
- puis, si c'est pertinent, une phrase « Pour la pratique : » sur l'impact concret pour le médecin du travail ou le SPST.
N'invente rien : si le contenu fourni est trop maigre, résume seulement le titre en une phrase et écris « (contenu non disponible) ».
Pour une décision de justice, indique la solution retenue et le principe posé."""


last_error = None


def summarize(items: list[dict]) -> int:
    """Ajoute un champ `summary` aux items qui n'en ont pas. Renvoie le nombre de résumés faits.
    En cas d'échec, `last_error` décrit la cause (affichée en bandeau sur le site)."""
    global last_error
    last_error = None
    if not (os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN")):
        print("  résumés : pas de clé API, étape ignorée")
        last_error = "clé API absente"
        return 0
    client = anthropic.Anthropic()
    model = os.environ.get("VEILLE_MODEL") or config.SUMMARY_MODEL
    done = 0
    for it in items:
        if it.get("summary") or done >= config.SUMMARY_MAX_PER_RUN:
            continue
        prompt = (f"Source : {it['source']}\nTitre : {it['title']}\nDate : {it['date']}\n\n"
                  f"Contenu :\n{it.get('text') or '(aucun)'}")
        try:
            resp = client.messages.create(
                model=model,
                max_tokens=2000,
                system=SYSTEM,
                output_config={"effort": "low"},
                messages=[{"role": "user", "content": prompt}],
            )
        except anthropic.APIStatusError as e:
            msg = getattr(e, "message", str(e))
            print(f"  résumé impossible ({e.status_code}) : {msg[:300]}")
            last_error = {401: "clé API invalide ou expirée", 402: "crédit épuisé",
                                    403: "clé API refusée"}.get(e.status_code, f"erreur API {e.status_code}")
            if "credit balance" in msg.lower():
                last_error = "crédit épuisé ou paiement non finalisé"
            if e.status_code in (401, 402, 403) or "credit balance" in msg.lower():
                break
            continue
        except anthropic.APIConnectionError:
            last_error = "API injoignable"
            continue
        if resp.stop_reason == "refusal":
            continue
        text = "".join(b.text for b in resp.content if b.type == "text").strip()
        if text:
            it["summary"] = text
            done += 1
    return done
