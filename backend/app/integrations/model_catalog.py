import re
from datetime import datetime, timezone

NON_TEXT = ("embedding", "embed", "whisper", "tts", "speech", "transcribe", "transcription", "ocr", "moderation", "guard", "rerank", "image-generation", "imagen", "veo", "lyria", "robotics", "nano-banana", "native-audio", "live", "audio", "flux", "diffusion")
RETIRED_GEMINI = {"gemini-3-pro-preview", "gemini-3.1-flash-lite-preview"}


def eligible(provider, item, settings):
    model = str(item.get("id", item.get("name", ""))).removeprefix("models/").lower()
    if any(part in {".", ".."} for part in model.split("/")):
        return False
    if any(word in model for word in NON_TEXT):
        return False
    if item.get("active") is False or item.get("archived") or item.get("deprecated") or item.get("status") in {"retired", "deprecated", "shutdown", "disabled"}:
        return False
    expires = item.get("deprecation") or item.get("expiration_date")
    if isinstance(expires, str):
        try:
            if datetime.fromisoformat(expires.replace("Z", "+00:00")).replace(tzinfo=timezone.utc) <= datetime.now(timezone.utc):
                return False
        except ValueError:
            pass
    if provider == "gemini":
        if "generateContent" not in item.get("supportedGenerationMethods", []):
            return False
        if model.startswith(("gemini-1.", "gemini-2.0")) or model in RETIRED_GEMINI:
            return False
        if model.startswith("gemini-2.5") and ("preview" in model or "exp" in model or not settings.ai_include_legacy_gemini_models):
            return False
        if "image" in model:
            return False
    if provider == "mistral" and item.get("capabilities", {}).get("completion_chat") is not True:
        return False
    if provider == "cloudflare" and item.get("task", {}).get("name") != "Text Generation":
        return False
    inputs = item.get("architecture", {}).get("input_modalities")
    if inputs is not None and "text" not in inputs:
        return False
    outputs = item.get("architecture", {}).get("output_modalities")
    if outputs is not None and "text" not in outputs:
        return False
    return True


def distinct_models(models):
    unique = {item["id"]: dict(item) for item in models}
    labels = {}
    for item in unique.values():
        label = str(item.get("label") or item["id"]).strip()
        item["label"] = label
        labels[label.casefold()] = labels.get(label.casefold(), 0) + 1
    for item in unique.values():
        if labels[item["label"].casefold()] > 1:
            item["label"] += f" ({item['id']})"
    return sorted(unique.values(), key=lambda item: item["id"])



def collapse_aliases(cards):
    by_id = {card["id"]: card for card in cards}
    parent = {model: model for model in by_id}
    order = {model: position for position, model in enumerate(by_id)}

    def find(model):
        while parent[model] != model:
            parent[model] = parent[parent[model]]
            model = parent[model]
        return model

    for model, card in by_id.items():
        for alias in card.get("aliases") or []:
            if alias in by_id:
                parent[find(alias)] = find(model)
    groups = {}
    for model in by_id:
        groups.setdefault(find(model), []).append(model)
    def preference(model):
        return (not bool(re.search(r"-\d{4}$", model)), model.endswith("-latest"), order[model])
    return [by_id[min(group, key=preference)] for group in groups.values()]
