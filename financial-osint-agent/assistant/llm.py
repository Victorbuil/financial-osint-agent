import requests

class LLMError(Exception):
    pass

PROVIDERS = {
    "Anthropic (Claude)": {
        "kind": "anthropic", "url": "https://api.anthropic.com/v1/messages",
        "env": "ANTHROPIC_API_KEY", "model": "claude-haiku-5-5",
        "aide": "Clé sur console.anthropic.com (API payante, coût faible à l'usage)."},
    "Google Gemini": {
        "kind": "gemini",
        "url": "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
        "env": "GEMINI_API_KEY", "model": "gemini-3.1-flash-lite",
        "aide": ("Clé sur aistudio.google.com. Un palier gratuit existe, mais l'accès peut être "
                 "restreint selon le compte (vérification d'âge, pays). En cas d'erreur 404, "
                 "copie le nom exact du modèle depuis AI Studio.")},
    "Mistral AI": {
        "kind": "openai", "url": "https://api.mistral.ai/v1/chat/completions",
        "env": "MISTRAL_API_KEY", "model": "mistral-small-latest",
        "aide": "Clé sur console.mistral.ai (éditeur français). Vérifie les conditions du palier gratuit."},
}

def _msg(r):
    try:
        j = r.json()
        e = j.get("error", j) if isinstance(j, dict) else j
        if isinstance(e, dict):
            return str(e.get("message") or e)[:300]
        return str(e)[:300]
    except Exception:
        return (r.text or "")[:300]

def _trim(messages, n=10):
    m = list(messages)[-n:]
    while m and m[0]["role"] != "user":
        m = m[1:]
    return m

def chat(provider, api_key, model, system, messages, max_tokens=1200, timeout=90):
    """Appelle le fournisseur choisi et renvoie le texte de la réponse. Ne journalise jamais la clé."""
    cfg = PROVIDERS[provider]
    msgs = _trim(messages)
    try:
        if cfg["kind"] == "anthropic":
            r = requests.post(cfg["url"], timeout=timeout,
                              headers={"x-api-key": api_key, "anthropic-version": "2023-06-01",
                                       "content-type": "application/json"},
                              json={"model": model, "max_tokens": max_tokens, "temperature": 0.2,
                                    "system": system, "messages": msgs})
            if r.status_code != 200:
                raise LLMError(f"{provider} : erreur {r.status_code} - {_msg(r)}")
            return "".join(b.get("text", "") for b in r.json().get("content", [])
                           if b.get("type") == "text").strip()

        if cfg["kind"] == "gemini":
            r = requests.post(cfg["url"].format(model=model), timeout=timeout,
                              headers={"x-goog-api-key": api_key, "content-type": "application/json"},
                              json={"system_instruction": {"parts": [{"text": system}]},
                                    "contents": [{"role": "user" if m["role"] == "user" else "model",
                                                  "parts": [{"text": m["content"]}]} for m in msgs],
                                    "generationConfig": {"maxOutputTokens": max_tokens, "temperature": 0.2}})
            if r.status_code != 200:
                raise LLMError(f"{provider} : erreur {r.status_code} - {_msg(r)}")
            cands = r.json().get("candidates") or []
            parts = ((cands[0].get("content") or {}).get("parts") or []) if cands else []
            texte = "".join(p.get("text", "") for p in parts).strip()
            if not texte:
                raise LLMError(f"{provider} : réponse vide (contenu filtré ou modèle inadapté).")
            return texte

        r = requests.post(cfg["url"], timeout=timeout,
                          headers={"Authorization": f"Bearer {api_key}", "content-type": "application/json"},
                          json={"model": model, "max_tokens": max_tokens, "temperature": 0.2,
                                "messages": [{"role": "system", "content": system}] + msgs})
        if r.status_code != 200:
            raise LLMError(f"{provider} : erreur {r.status_code} - {_msg(r)}")
        choix = r.json().get("choices") or []
        texte = ((choix[0].get("message") or {}).get("content") or "").strip() if choix else ""
        if not texte:
            raise LLMError(f"{provider} : réponse vide.")
        return texte
    except requests.RequestException as e:
        raise LLMError(f"{provider} : connexion impossible ({type(e).__name__}).")
