"""Démo Gradio : une question -> réponse, citations (doc, page, extrait) et verdict du vérificateur.

Usage : python app.py   puis ouvrir http://127.0.0.1:7860

Même chaîne que `python -m src.pipeline --mode improved` (recherche hybride, LLM, vérificateur, une nouvelle
tentative, sinon « je ne trouve pas »). Les réponses déjà calculées sont relues depuis le cache disque
(.cache/llm/) : pour les 20 questions déjà traitées, la démo répond sans appeler l'API.
Case « Cache seulement » : aucun appel à l'API ; si la réponse n'est pas en cache, la démo le dit.
"""

import json
import os
from pathlib import Path

import gradio as gr
import openai
from dotenv import load_dotenv

from src.llm import LLMClient
from src.pipeline import answer_question
from src.retrieve import Retriever

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")
QUESTIONS = [q["question"] for q in json.loads((ROOT / "questions.json").read_text(encoding="utf-8"))]
DOC_NAMES = {"A": "BIOSYNEX – RFA 2024", "B": "FREELANCE.COM – RA 2024",
             "C": "Spineway – comptes consolidés 2024", "D": "European IP Helpdesk – Mutual NDA"}


class CacheMiss(Exception):
    """La réponse n'est pas dans le cache et les appels à l'API sont désactivés."""


class CacheOnlyLLM(LLMClient):
    """Client qui refuse tout appel réel : ne sert que les réponses déjà en cache."""

    def complete(self, messages: list[dict], **params) -> dict:
        payload = {"model": self.model, "messages": messages, **params}  # même clé de cache que LLMClient
        if not self._cache_path(payload).exists():
            raise CacheMiss()
        return super().complete(messages, **params)


retriever = Retriever()  # chargé une fois au démarrage (index BM25 + embeddings)


def format_result(r: dict) -> str:
    lines = [f"### Réponse\n\n{r['answer']}\n"]
    if r["citations"]:
        lines.append("### Citations\n\n| Document | Page | Extrait |\n|---|---|---|")
        for c in r["citations"]:
            quote = c["quote"].replace("|", "\\|").replace("\n", " ")
            lines.append(f"| {c['doc']} – {DOC_NAMES.get(c['doc'], '?')} | {c['page']} | « {quote} » |")
        lines.append("")

    lines.append("### Vérificateur de citations\n")
    for i, attempt in enumerate(r["attempts"], start=1):
        check = attempt["verification"]
        verdict = "✅ acceptée" if check["ok"] else "❌ rejetée"
        lines.append(f"**Tentative {i} : {verdict}**"
                     + (f" — scores des extraits : {check['citation_scores']}" if check["citation_scores"] else ""))
        lines.extend(f"- {p}" for p in check["problems"])
        if not check["ok"]:
            lines.append(f"- Réponse proposée : « {attempt['answer'].get('answer', '')} »")
        lines.append("")
    if r["fallback_not_found"]:
        lines.append("_Réponse non étayée après la nouvelle tentative : remplacée par « je ne trouve pas »._\n")

    retrieved = ", ".join(f"{c['doc']} p.{c['page']}" for c in r["retrieved"])
    lines.append(f"<sub>Extraits envoyés au LLM : {retrieved}<br>"
                 f"{r['llm_calls']} appel(s) LLM, dont {r['cached_calls']} lu(s) depuis le cache · "
                 f"tokens entrée {r['prompt_tokens']}, sortie {r['output_tokens']} · latence LLM {r['latency_s']} s</sub>")
    return "\n".join(lines)


def ask(question: str, model: str, cache_only: bool) -> str:
    question = (question or "").strip()
    if not question:
        return "Saisir une question."
    llm = (CacheOnlyLLM if cache_only else LLMClient)(model=model)
    try:
        return format_result(answer_question(question, retriever, llm, mode="improved"))
    except CacheMiss:
        return ("Réponse absente du cache pour ce modèle (au moins un appel serait nécessaire). "
                "Décocher « Cache seulement » pour interroger l'API.")
    except (openai.RateLimitError, openai.InternalServerError, openai.APIConnectionError) as exc:
        return f"L'API est indisponible pour le moment ({type(exc).__name__}) : réessayer plus tard."


default_model = os.getenv("LLM_MODEL", "gemini-3.8-flash")
with gr.Blocks(title="Assistant RAG fiable") as demo:
    gr.Markdown("# Assistant RAG fiable\nRéponses tirées uniquement des 4 PDF du corpus, avec page et extrait "
                "cité, vérifiées automatiquement. Sinon : « je ne trouve pas ».")
    question = gr.Dropdown(QUESTIONS, value=QUESTIONS[0], label="Question (choisir ou taper)",
                           allow_custom_value=True)
    with gr.Row():
        model = gr.Dropdown(sorted({default_model, "gemini-3.8-flash", "gemini-3.1-flash-lite"}),
                            value=default_model, label="Modèle", allow_custom_value=True)
        cache_only = gr.Checkbox(value=False, label="Cache seulement (aucun appel à l'API)")
    button = gr.Button("Répondre", variant="primary")
    output = gr.Markdown()
    button.click(ask, inputs=[question, model, cache_only], outputs=output)

if __name__ == "__main__":
    demo.launch()
