"""Fast, cloud-resilient zero-key Traditional Chinese (zh-TW) translator with AI glossary preservation."""

from __future__ import annotations

import concurrent.futures
import json
import re
import urllib.error
import urllib.parse
import urllib.request

GOOGLE_GTX_URL = "https://translate.googleapis.com/translate_a/single"
GOOGLE_CLIENTS5_URL = "https://clients5.google.com/translate_a/t"
MYMEMORY_URL = "https://api.mymemory.translated.net/get"

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

CJK_RE = re.compile(r"[\u4e00-\u9fff]")

# Ordered longest-first so multi-word terms match before single words
PROTECTED_TERMS: list[str] = [
    "Google Workspace Updates",
    "Google DeepMind",
    "Google AI Studio",
    "Google AI Ultra",
    "Google AI Pro",
    "Google Workspace",
    "Google Cloud",
    "Google Chat",
    "Google Meet",
    "Google TPU",
    "Google TPUs",
    "Gemini Enterprise",
    "Gemini Notebook",
    "Gemini CLI",
    "Claude Artifacts",
    "Claude Code",
    "Claude Ship",
    "Claude Opus",
    "Claude Sonnet",
    "Claude Haiku",
    "Claude Pro",
    "Claude API",
    "Anthropic SDK",
    "GitHub Copilot",
    "Hugging Face",
    "Cloud Firestore",
    "Cloud Storage",
    "Cloud Run",
    "Cloud TPU",
    "Cloud TPUs",
    "Vertex AI",
    "Sakana AI",
    "NotebookLM",
    "Antigravity",
    "Firebase",
    "Anthropic",
    "DeepSeek",
    "Perplexity",
    "OpenAI",
    "ChatGPT",
    "DeepMind",
    "Gemini",
    "Claude",
    "Gemma",
    "Imagen",
    "Cursor",
    "Mistral",
    "Llama",
    "Qwen",
    "Grok",
    "Sora",
    "Veo",
    "Opus",
    "Sonnet",
    "Haiku",
    "Tunix",
    "MaxText",
    "DiLoCo",
    "SearchDocuments",
    "StreamableHTTP",
    "Artifacts",
    "Agentic",
    "AI Agents",
    "AI Agent",
    "Agents",
    "Agent",
    "Flashcards",
    "Fine-tuning",
    "Benchmark",
    "Benchmarks",
    "Webhook",
    "Webhooks",
    "Prompt",
    "Prompts",
    "Token",
    "Tokens",
    "Python",
    "Kotlin",
    "Android",
    "Windows",
    "macOS",
    "GitHub",
    "vLLM",
    "GRPO",
    "OAuth",
    "MCP",
    "LLMs",
    "LLM",
    "API",
    "SDK",
    "CLI",
    "IDE",
    "RAG",
    "TPUs",
    "TPU",
    "GPUs",
    "GPU",
    "MoE",
    "xAI",
    "Mac",
    "iOS",
    "Rust",
]

_TERM_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (term, re.compile(rf"(?<![A-Za-z0-9]){re.escape(term)}(?![A-Za-z0-9])", re.IGNORECASE))
    for term in PROTECTED_TERMS
]

POST_REPLACEMENTS: list[tuple[str, str]] = [
    ("克勞德", "Claude"),
    ("雙子座", "Gemini"),
    ("人工智慧代理程式", "AI Agent"),
    ("人工智慧代理", "AI Agent"),
    ("AI 代理程式", "AI Agent"),
    ("代理程式", "Agent"),
    ("智能體", "Agent"),
    ("人工智慧", "AI"),
    ("應用程序", "應用程式"),
    ("代碼", "程式碼"),
    ("視頻", "影片"),
    ("視訊", "影片"),
    ("調用", "呼叫"),
    ("掛鉤", "Hook"),
    ("不記名令牌", "Bearer Token"),
    ("令牌", "Token"),
    ("抽認卡", "學習卡 (Flashcards)"),
    ("分塊", "Chunking"),
    ("嵌入管道", "Embedding 管線"),
    ("數據", "資料"),
    ("信息", "資訊"),
    ("用戶", "使用者"),
    ("文檔", "文件"),
    ("支持", "支援"),
    ("串流媒體", "串流"),
    ("培訓", "訓練"),
    ("工件", "Artifacts"),
    ("版本：版本", "版本："),
]


def is_mostly_chinese(text: str) -> bool:
    if not text:
        return True
    cjk_chars = len(CJK_RE.findall(text))
    return cjk_chars >= max(3, int(len(text) * 0.15))


def _protect_terms(text: str) -> tuple[str, dict[str, str]]:
    mapping: dict[str, str] = {}
    protected = text
    idx = 0
    for canonical, pattern in _TERM_PATTERNS:
        if pattern.search(protected):
            placeholder = f"QX{idx:03d}XQ"
            protected = pattern.sub(placeholder, protected)
            mapping[placeholder] = canonical
            idx += 1
    return protected, mapping


def _restore_and_normalize(text: str, mapping: dict[str, str]) -> str:
    restored = text
    for placeholder, canonical in mapping.items():
        restored = re.sub(re.escape(placeholder), canonical, restored, flags=re.IGNORECASE)
    for bad, good in POST_REPLACEMENTS:
        restored = restored.replace(bad, good)
    return re.sub(r"\s{2,}", " ", restored).strip()


def _call_google_gtx(text: str, timeout: int = 8) -> str | None:
    params = urllib.parse.urlencode({
        "client": "gtx",
        "sl": "auto",
        "tl": "zh-TW",
        "dt": "t",
        "q": text,
    })
    req = urllib.request.Request(f"{GOOGLE_GTX_URL}?{params}", headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        out = "".join(part[0] for part in data[0] if part and part[0]).strip()
        return out if CJK_RE.search(out) else None
    except (urllib.error.URLError, json.JSONDecodeError, IndexError, TypeError, TimeoutError, OSError):
        return None


def _call_google_clients5(text: str, timeout: int = 8) -> str | None:
    params = urllib.parse.urlencode({
        "client": "dict-chrome-ex",
        "sl": "auto",
        "tl": "zh-TW",
        "q": text,
    })
    req = urllib.request.Request(f"{GOOGLE_CLIENTS5_URL}?{params}", headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        if isinstance(data, list) and data:
            first = data[0]
            out = first[0] if isinstance(first, list) else str(first)
            out = out.strip()
            return out if CJK_RE.search(out) else None
        return None
    except (urllib.error.URLError, json.JSONDecodeError, IndexError, TypeError, TimeoutError, OSError):
        return None


def _call_mymemory(text: str, timeout: int = 10) -> str | None:
    """Cloud-friendly free fallback API (works reliably from GitHub Actions IPs)."""
    # MyMemory has a 500-byte query limit per request
    q = text[:450]
    params = urllib.parse.urlencode({
        "q": q,
        "langpair": "en|zh-TW",
    })
    req = urllib.request.Request(f"{MYMEMORY_URL}?{params}", headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        out = (data.get("responseData", {}).get("translatedText") or "").strip()
        if not out or "MYMEMORY WARNING" in out.upper():
            return None
        return out if CJK_RE.search(out) else None
    except (urllib.error.URLError, json.JSONDecodeError, TypeError, TimeoutError, OSError):
        return None


def translate_text_zh_tw(text: str, timeout: int = 8) -> str:
    """Translate a single string to Traditional Chinese with multi-engine cloud fallback."""
    cleaned = (text or "").strip()
    if not cleaned or is_mostly_chinese(cleaned):
        return cleaned

    protected, mapping = _protect_terms(cleaned[:1400])
    for engine in (_call_google_gtx, _call_google_clients5, _call_mymemory):
        raw_out = engine(protected, timeout=timeout)
        if raw_out:
            return _restore_and_normalize(raw_out, mapping)

    return cleaned


def _translate_chunk(chunk_texts: list[str]) -> list[str]:
    sanitized = [re.sub(r"\s+", " ", t).strip()[:420] for t in chunk_texts]
    joined = "\n".join(sanitized)
    protected, mapping = _protect_terms(joined)

    # Fast batch path via Google GTX
    tr_joined = _call_google_gtx(protected, timeout=10)
    if tr_joined:
        lines = [_restore_and_normalize(ln, mapping) for ln in tr_joined.splitlines() if ln.strip()]
        if len(lines) == len(chunk_texts) and all(CJK_RE.search(ln) for ln in lines):
            return lines

    # Per-item multi-engine fallback (handles Google 429/403 on cloud runner IPs)
    return [translate_text_zh_tw(t, timeout=8) for t in sanitized]


def translate_batch_zh_tw(texts: list[str], chunk_size: int = 8, max_workers: int = 6) -> list[str]:
    """Concurrently batch-translate strings to Traditional Chinese (zh-TW) with cloud fallback."""
    results = list(texts)
    pending = [(i, t) for i, t in enumerate(texts) if t and not is_mostly_chinese(t)]
    if not pending:
        return results

    chunks: list[list[tuple[int, str]]] = [
        pending[s : s + chunk_size] for s in range(0, len(pending), chunk_size)
    ]

    with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as pool:
        future_map = {
            pool.submit(_translate_chunk, [t for _, t in chunk]): chunk
            for chunk in chunks
        }
        for fut in concurrent.futures.as_completed(future_map):
            chunk = future_map[fut]
            try:
                translated_list = fut.result()
                for (orig_idx, _), tr in zip(chunk, translated_list):
                    if tr:
                        results[orig_idx] = tr
            except Exception:
                pass

    return results
