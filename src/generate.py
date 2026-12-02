"""Génération : le LLM répond à partir des extraits retrouvés, en JSON strict.

Sortie attendue du LLM :
  {"answer": str, "found": bool, "citations": [{"doc": "A", "page": 12, "quote": "..."}]}

Choix du prompt : uniquement des règles générales, valables pour n'importe quelle question.
Aucune règle n'est écrite pour une question du jeu de test (ce serait du sur-apprentissage).
  - réponse UNIQUEMENT à partir des extraits -> pas de connaissance générale ;
  - citation mot pour mot -> vérifiable automatiquement (src/verify.py) ;
  - question à plusieurs parties -> couvrir chaque partie ;
  - partie introuvable -> le dire, sans inventer ; ne pas répondre avec une information voisine
    (autre exercice, autre période, autre indicateur) à la place de celle demandée ;
  - modèle de document avec champ laissé en blanc -> dire que ce n'est pas spécifié ;
  - sinon -> « je ne trouve pas ».
Les extraits sont cités dans leur langue d'origine (pas de traduction), la réponse est en français.
"""

import json
import re

from src.llm import LLMClient

SYSTEM_PROMPT = """Tu es un assistant d'analyse documentaire. Tu réponds à une question en t'appuyant \
UNIQUEMENT sur les extraits de documents fournis. Tu n'utilises jamais tes connaissances générales.

Règles :
1. Si les extraits contiennent la réponse : réponds en français, de façon concise et précise, avec les \
chiffres et unités exacts des extraits. Si la question a plusieurs parties, réponds à chacune.
2. Chaque information de ta réponse, en particulier chaque nombre, doit figurer dans une citation. \
Une citation = l'identifiant du document (« A », « B », « C » ou « D »), le numéro de page indiqué dans \
l'en-tête de l'extrait, et un passage recopié MOT POUR MOT depuis cet extrait (une ou deux phrases, ou une \
ligne de tableau ; dans la langue d'origine : pas de reformulation, pas de traduction, pas de « ... »).
3. Ne réponds pas avec une information voisine à la place de celle demandée : un autre exercice ou une \
autre période, une autre société, un autre indicateur ne sont pas la réponse.
4. Si la question a plusieurs parties et qu'une partie seulement figure dans les extraits : réponds à \
cette partie, et indique explicitement que l'autre partie n'est pas précisée dans les documents.
5. Si le document est un modèle qui laisse l'information demandée en blanc (champ à compléter), \
réponds qu'elle n'est pas spécifiée, en citant le passage.
6. Ne fais pas de calcul ni d'arrondi qui ne figure pas dans les extraits.
7. Sinon, si les extraits ne contiennent pas l'information demandée : found=false, answer exactement \
« je ne trouve pas », citations vide.

Réponds uniquement avec un objet JSON valide, sans texte autour :
{"answer": "...", "found": true, "citations": [{"doc": "A", "page": 12, "quote": "..."}]}"""


def format_context(chunks: list[dict]) -> str:
    """Chaque extrait porte un en-tête [doc X, page N] que le LLM recopie dans ses citations."""
    return "\n\n".join(f"### Extrait {i} [doc {c['doc']}, page {c['page']}]\n{c['text']}"
                       for i, c in enumerate(chunks, start=1))


def build_messages(question: str, chunks: list[dict]) -> list[dict]:
    user = f"Extraits :\n\n{format_context(chunks)}\n\n---\nQuestion : {question}"
    return [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": user}]


def parse_answer(content: str | None) -> dict:
    """Lit le JSON du LLM de façon tolérante (bloc ```json, texte autour) et normalise les types.
    En cas de JSON illisible : found=None et une erreur, que le vérificateur signalera."""
    if not content:
        return {"answer": "", "found": None, "citations": [], "parse_error": "réponse vide"}
    match = re.search(r"\{.*\}", content, re.DOTALL)  # du premier « { » au dernier « } »
    try:
        data = json.loads(match.group() if match else content)
    except json.JSONDecodeError as exc:
        return {"answer": content.strip(), "found": None, "citations": [], "parse_error": str(exc)}

    citations = []
    for c in data.get("citations") or []:
        if not isinstance(c, dict):
            continue
        doc = str(c.get("doc", "")).strip().upper().removeprefix("DOC ").strip()
        try:
            page = int(str(c.get("page", "")).strip().lower().removeprefix("page").strip())
        except ValueError:
            page = None
        citations.append({"doc": doc, "page": page, "quote": str(c.get("quote", "")).strip()})
    found = data.get("found")
    if isinstance(found, str):
        found = {"true": True, "false": False}.get(found.strip().lower())
    return {"answer": str(data.get("answer", "")).strip(), "found": found, "citations": citations}


def generate(llm: LLMClient, messages: list[dict]) -> tuple[dict, dict]:
    """Un appel LLM. Renvoie (réponse parsée, mesures : tokens, latence, cache)."""
    result = llm.complete(messages, temperature=0, response_format={"type": "json_object"})
    usage = {k: result.get(k) for k in ("prompt_tokens", "completion_tokens", "total_tokens", "latency_s", "cached")}
    if usage["total_tokens"] and usage["prompt_tokens"]:  # sortie facturée = total - entrée (réflexion incluse)
        usage["output_tokens"] = usage["total_tokens"] - usage["prompt_tokens"]
    else:
        usage["output_tokens"] = usage["completion_tokens"]
    return parse_answer(result["content"]), usage


def retry_messages(messages: list[dict], previous: dict, problems: list[str]) -> list[dict]:
    """Messages pour la nouvelle tentative : on montre au LLM sa réponse et les problèmes détectés."""
    feedback = ("Ta réponse précédente a été rejetée par le vérificateur de citations :\n- "
                + "\n- ".join(problems)
                + "\n\nCorrige-la en respectant strictement les règles : chaque citation doit être recopiée "
                  "mot pour mot depuis l'extrait de la page indiquée, et chaque nombre de la réponse doit "
                  "figurer dans une citation. Si tu ne peux pas étayer la réponse, réponds found=false et "
                  "« je ne trouve pas ». Réponds uniquement avec l'objet JSON.")
    previous_json = json.dumps({k: previous.get(k) for k in ("answer", "found", "citations")}, ensure_ascii=False)
    return messages + [{"role": "assistant", "content": previous_json}, {"role": "user", "content": feedback}]
