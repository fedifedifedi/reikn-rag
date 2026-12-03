"""Client LLM minimal, pour toute API compatible OpenAI : Groq (openai/gpt-oss-120b) par défaut,
Gemini en alternative (LLM_BASE_URL, LLM_API_KEY, LLM_MODEL dans .env).

Trois protections pour l'offre gratuite :
  1. cache disque : une requête identique (modèle + messages + paramètres) n'est envoyée qu'une fois ;
     relancer le pipeline ne consomme donc pas de quota et donne des résultats stables ;
  2. délai minimal entre deux appels réels (LLM_MIN_INTERVAL_SECONDS) ;
  3. nouvelles tentatives avec attente exponentielle sur 429 (quota) et erreurs serveur 5xx.

Chaque appel renvoie aussi les tokens consommés et la latence, pour l'estimation du coût.
"""

import hashlib
import json
import os
import time
from pathlib import Path

import openai
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
CACHE_DIR = ROOT / ".cache" / "llm"


class LLMClient:
    def __init__(self, model: str | None = None) -> None:
        load_dotenv(ROOT / ".env")
        api_key = os.getenv("LLM_API_KEY")
        if not api_key:
            raise SystemExit("LLM_API_KEY manquant : copier .env.example en .env et renseigner la clé.")
        # Le nom du modèle fait partie de la clé du cache (voir complete) : les réponses de deux modèles
        # différents ne sont jamais mélangées.
        self.model = model or os.getenv("LLM_MODEL", "openai/gpt-oss-120b")
        self.min_interval = float(os.getenv("LLM_MIN_INTERVAL_SECONDS", "6"))
        self.max_retries = int(os.getenv("LLM_MAX_RETRIES", "5"))
        # max_retries=0 : on gère nous-mêmes les nouvelles tentatives (comportement explicite et loggé).
        self.client = openai.OpenAI(base_url=os.getenv("LLM_BASE_URL"), api_key=api_key, max_retries=0)
        self._last_call = 0.0
        CACHE_DIR.mkdir(parents=True, exist_ok=True)

    def _cache_path(self, payload: dict) -> Path:
        key = hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        return CACHE_DIR / f"{key}.json"

    def _wait_min_interval(self) -> None:
        elapsed = time.monotonic() - self._last_call
        if elapsed < self.min_interval:
            time.sleep(self.min_interval - elapsed)

    def complete(self, messages: list[dict], **params) -> dict:
        """Renvoie {"content", "prompt_tokens", "completion_tokens", "total_tokens", "latency_s", "cached"}."""
        payload = {"model": self.model, "messages": messages, **params}
        cache_path = self._cache_path(payload)
        if cache_path.exists():
            result = json.loads(cache_path.read_text(encoding="utf-8"))
            return {**result, "cached": True}

        for attempt in range(self.max_retries + 1):
            self._wait_min_interval()
            start = time.monotonic()
            self._last_call = start
            try:
                resp = self.client.chat.completions.create(**payload)
                break
            except (openai.RateLimitError, openai.InternalServerError, openai.APIConnectionError) as exc:
                if attempt == self.max_retries:
                    raise
                # Retry-After si le serveur l'indique (Groq le donne sur 429), sinon 5, 10, 20, 40, 60, 60...
                # secondes : les pics de charge (503 « high demand » chez Gemini) durent souvent plus d'une minute.
                retry_after = getattr(getattr(exc, "response", None), "headers", {}).get("retry-after")
                wait = float(retry_after) if retry_after else min(60, 5 * 2 ** attempt)
                print(f"    [LLM] {type(exc).__name__}, nouvelle tentative dans {wait:.0f} s "
                      f"({attempt + 1}/{self.max_retries})")
                time.sleep(wait)

        usage = resp.usage
        result = {
            "content": resp.choices[0].message.content,
            "prompt_tokens": usage.prompt_tokens if usage else None,
            "completion_tokens": usage.completion_tokens if usage else None,
            # total - entrée = sortie facturée, tokens de « réflexion » compris (gpt-oss, Gemini)
            # (ils ne sont pas toujours inclus dans completion_tokens via l'endpoint compatible OpenAI).
            "total_tokens": usage.total_tokens if usage else None,
            "latency_s": round(time.monotonic() - start, 2),
        }
        cache_path.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
        return {**result, "cached": False}
