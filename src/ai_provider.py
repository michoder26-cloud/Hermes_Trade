"""
AI Provider Module - Supports Multiple AI Backends
======================================================
Supports:
- OpenRouter (z.ai, openrouter.ai)
- Zhipu AI (GLM-5.2, chat.z.ai)
- Ollama (Local/Cloud)
- Mock AI (Testing without costs)
"""
import os
import json
import re
import logging
import requests
from typing import Dict, Any, Optional

logger = logging.getLogger(__name__)


def call_ai_api(
    prompt: str,
    provider: str = None,
    model: str = None,
    max_tokens: int = 4000
) -> Dict[str, Any]:
    """
    Unified AI API call function that routes to the configured provider.

    Args:
        prompt: The prompt to send to the AI
        provider: AI provider to use (openrouter, zhipu, ollama, mock)
                  If None, reads from AI_PROVIDER env var (default: openrouter)
        model: Model name/ID. If None, uses provider-specific default
        max_tokens: Maximum tokens in response

    Returns:
        Dict with parsed JSON response from AI
    """
    provider = (provider or os.getenv("AI_PROVIDER", "openrouter")).lower()

    if provider == "mock":
        return _call_mock_ai(prompt)
    elif provider == "ollama":
        return _call_ollama(prompt, model, max_tokens)
    elif provider == "ollama-cloud":
        return _call_ollama_cloud(prompt, model, max_tokens)
    elif provider == "zhipu":
        return _call_zhipu(prompt, model, max_tokens)
    elif provider == "openrouter":
        return _call_openrouter(prompt, model, max_tokens)
    else:
        raise ValueError(f"Unknown AI provider: {provider}. "
                        f"Supported: openrouter, zhipu, ollama, ollama-cloud, mock")


# ─────────────────────────────────────────────────────────────
# 1. MOCK AI (Free Testing)
# ─────────────────────────────────────────────────────────────

def _call_mock_ai(prompt: str) -> Dict[str, Any]:
    """Mock AI that returns fake responses for testing without API costs."""
    logger.info("🧪 Using MOCK AI (No API call)")

    # Generate context-aware mock response based on prompt keywords
    prompt_lower = prompt.lower()

    if "quant" in prompt_lower or "technical" in prompt_lower:
        return {
            "technical_summary": "ราคาทองอยู่ในโซน Ranging ระหว่าง $2,340 - $2,360 รอ Support แนว $2,330",
            "trend_bias": "NEUTRAL",
            "support_level": 2330.0,
            "resistance_level": 2360.0,
            "entry_signal": "HOLD",
            "confidence": 0.55
        }

    elif "news" in prompt_lower or "fundamental" in prompt_lower:
        return {
            "fundamental_summary": "ไม่มีข่าวสำคัญที่กระทบทองในวันนี้ ตลาดรอประชุม Fed",
            "fundamental_bias": "NEUTRAL",
            "is_breaking_news": False,
            "breaking_news_headline": None
        }

    elif "bull" in prompt_lower:
        return {
            "reasoning": "ทองมีแนวรับแกร่งที่ $2,330 และ DXY อ่อนแรง โอกาสรีบาวด์สูง",
            "confidence": 0.65
        }

    elif "bear" in prompt_lower:
        return {
            "reasoning": "ความกังวลเรื่องอัตราดอกเบี้ยสหรัฐ ทองอาจถูกกดดันลง",
            "confidence": 0.60
        }

    elif "ceo" in prompt_lower or "decision" in prompt_lower:
        return {
            "decision": "HOLD",
            "confidence": 0.58,
            "reasoning": "ข้อมูลไม่ชัดเจน มีทั้ง factor บวกและลบ เหมาะกับการรอสัญญาณที่ชัดเจนกว่านี้"
        }

    # Default fallback
    return {
        "decision": "HOLD",
        "confidence": 0.50,
        "reasoning": "Mock AI: No specific analysis generated"
    }


# ─────────────────────────────────────────────────────────────
# 2. OLLAMA (Local/Cloud)
# ─────────────────────────────────────────────────────────────

def _call_ollama(
    prompt: str,
    model: str = None,
    max_tokens: int = 4000
) -> Dict[str, Any]:
    """
    Call Ollama API (local or cloud).

    Setup:
    - Local: OLLAMA_BASE_URL=http://localhost:11434
    - Cloud: Use any Ollama-compatible endpoint
    """
    base_url = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
    model = model or os.getenv("OLLAMA_MODEL", "llama3")

    logger.info(f"🦙 Calling Ollama: {model}")

    url = f"{base_url}/api/chat"
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "stream": False,
        "options": {
            "num_predict": max_tokens,
            "temperature": 0.2
        }
    }

    try:
        resp = requests.post(url, json=payload, timeout=180)
        if resp.status_code == 200:
            data = resp.json()
            content = data.get("message", {}).get("content", "")
            return _parse_ai_response(content)
        else:
            raise ValueError(f"Ollama error: {resp.status_code} - {resp.text}")
    except requests.exceptions.ConnectionError:
        raise ValueError(
            f"Cannot connect to Ollama at {base_url}. "
            f"Make sure Ollama is running: 'ollama serve'"
        )


# ─────────────────────────────────────────────────────────────
# 2b. OLLAMA CLOUD (ollama.com/v1 — OpenAI-compatible)
# ─────────────────────────────────────────────────────────────

def _call_ollama_cloud(
    prompt: str,
    model: str = None,
    max_tokens: int = 4000
) -> Dict[str, Any]:
    """
    Call Ollama Cloud API (ollama.com) — OpenAI-compatible endpoint.

    Setup:
    1. Get API key at https://ollama.com/settings
    2. Set OLLAMA_CLOUD_API_KEY in .env
    3. Set AI_PROVIDER=ollama-cloud
    4. Set OLLAMA_CLOUD_MODEL=glm-5.2 (or any model from ollama.com/v1/models)

    Available GLM models: glm-5.2, glm-5.1, glm-5, glm-4.7
    GLM 5.2 is a reasoning model — uses reasoning_effort="none" for direct responses.
    """
    api_key = os.getenv("OLLAMA_CLOUD_API_KEY", "")
    if not api_key:
        raise ValueError(
            "OLLAMA_CLOUD_API_KEY is not configured. "
            "Get your key at https://ollama.com/settings"
        )

    model = model or os.getenv("OLLAMA_CLOUD_MODEL", "glm-5.2")

    logger.info(f"☁️ Calling Ollama Cloud: {model}")

    url = "https://ollama.com/v1/chat/completions"
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json"
    }

    payload = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": max_tokens,
        "temperature": 0.2,
        # GLM 5.2 is a reasoning model — disable reasoning for direct responses
        "reasoning_effort": "none"
    }

    try:
        resp = requests.post(url, json=payload, headers=headers, timeout=180)
        if resp.status_code == 200:
            data = resp.json()
            content = data.get("choices", [{}])[0].get("message", {}).get("content", "")
            if not content:
                # Fallback: try reasoning field (for reasoning models)
                reasoning = data.get("choices", [{}])[0].get("message", {}).get("reasoning", "")
                if reasoning:
                    logger.warning("Model returned reasoning but no content — using reasoning as content")
                    content = reasoning
            return _parse_ai_response(content)
        else:
            error_msg = resp.json().get("error", {}).get("message", resp.text)
            raise ValueError(f"Ollama Cloud error: {resp.status_code} - {error_msg}")
    except requests.exceptions.ConnectionError:
        raise ValueError(
            f"Cannot connect to Ollama Cloud at {url}. "
            f"Check your internet connection."
        )


# ─────────────────────────────────────────────────────────────
# 3. ZHIPU AI (GLM-5.2, chat.z.ai)
# ─────────────────────────────────────────────────────────────

def _call_zhipu(
    prompt: str,
    model: str = None,
    max_tokens: int = 4000
) -> Dict[str, Any]:
    """
    Call Zhipu AI API (GLM-5.2, GLM-4.5).

    API Documentation: https://docs.bigmodel.cn/cn/api/introduction
    Platform: https://bigmodel.cn/ or https://chat.z.ai/

    Popular models:
    - glm-5.2 (GLM-5.2, flagship, 1M context)
    - glm-5.1 (GLM-5.1, comparable to Claude Opus 4.6)
    - glm-4-flash (Fast, cost-effective)
    """
    api_key = os.getenv("ZHIPU_API_KEY", "")
    if not api_key or api_key.startswith("your-zhipu-key"):
        raise ValueError("ZHIPU_API_KEY is not configured properly")

    model = model or os.getenv("ZHIPU_MODEL", "glm-5.2")

    logger.info(f"🇨🇳 Calling Zhipu AI: {model}")

    # Zhipu uses JWT token format, need to encode API key
    import base64
    import hmac
    import hashlib
    from datetime import datetime, timedelta

    # Generate JWT token for Zhipu API
    def generate_zhipu_token(api_key: str) -> str:
        """Generate JWT token for Zhipu AI API"""
        try:
            id, secret = api_key.split(".")
        except ValueError:
            raise ValueError("Invalid ZHIPU_API_KEY format. Should be: id.secret")

        header = {"alg": "HS256", "sign_type": "SIGN"}

        now = datetime.utcnow()
        payload = {
            "api_key": id,
            "exp": now + timedelta(hours=1),
            "timestamp": now.timestamp()
        }

        import json
        header_b64 = base64.urlsafe_b64encode(
            json.dumps(header).encode()
        ).decode().rstrip("=")

        payload_b64 = base64.urlsafe_b64encode(
            json.dumps(payload).encode()
        ).decode().rstrip("=")

        signature_input = f"{header_b64}.{payload_b64}"
        signature = hmac.new(
            secret.encode(),
            signature_input.encode(),
            hashlib.sha256
        ).digest()

        signature_b64 = base64.urlsafe_b64encode(signature).decode().rstrip("=")

        return f"{signature_input}.{signature_b64}"

    token = generate_zhipu_token(api_key)

    url = "https://open.bigmodel.cn/api/paas/v4/chat/completions"
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json"
    }

    payload = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.2,
        "max_tokens": max_tokens
    }

    try:
        resp = requests.post(url, json=payload, headers=headers, timeout=120)
        if resp.status_code == 200:
            data = resp.json()
            content = data.get("choices", [{}])[0].get("message", {}).get("content", "")
            return _parse_ai_response(content)
        else:
            error_msg = resp.json().get("error", {}).get("message", resp.text)
            raise ValueError(f"Zhipu AI error: {resp.status_code} - {error_msg}")
    except requests.exceptions.ConnectionError:
        raise ValueError(
            f"Cannot connect to Zhipu AI at {url}. "
            f"Check your internet connection."
        )


# ─────────────────────────────────────────────────────────────
# 4. OPENROUTER (z.ai / openrouter.ai)
# ─────────────────────────────────────────────────────────────

def _call_openrouter(
    prompt: str,
    model: str = None,
    max_tokens: int = 4000
) -> Dict[str, Any]:
    """
    Call OpenRouter API (supports z.ai, openrouter.ai).

    Popular models:
    - meta-llama/llama-3-70b-instruct (Free on z.ai)
    - meta-llama/llama-3.1-70b-instruct
    - mistralai/mistral-7b-instruct
    """
    api_key = os.getenv("OPENROUTER_API_KEY", "")
    if not api_key or api_key.startswith("sk-or-v1-xxxxx"):
        raise ValueError("OPENROUTER_API_KEY is not configured properly")

    model = model or os.getenv("OPENROUTER_MODEL", "meta-llama/llama-3-70b-instruct")

    logger.info(f"🌐 Calling OpenRouter: {model}")

    url = "https://openrouter.ai/api/v1/chat/completions"
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "HTTP-Referer": "https://github.com/antigravity/xau_trading_system",
        "X-Title": "XAU Trading Bot"
    }

    payload = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.2,
        "max_tokens": max_tokens
    }

    resp = requests.post(url, json=payload, headers=headers, timeout=120)
    if resp.status_code == 200:
        data = resp.json()
        content = data.get("choices", [{}])[0].get("message", {}).get("content", "")
        return _parse_ai_response(content)
    else:
        raise ValueError(f"OpenRouter error: {resp.status_code} - {resp.text}")


# ─────────────────────────────────────────────────────────────
# SHARED: Response Parser
# ─────────────────────────────────────────────────────────────

def _parse_ai_response(content: str) -> Dict[str, Any]:
    """
    Parse and clean AI response into valid JSON.

    Handles:
    - Markdown code blocks (```json ... ```)
    - Trailing commas
    - Malformed JSON
    """
    if not content or not isinstance(content, str):
        raise ValueError("AI returned empty or invalid response")

    content = content.strip()

    # Strip markdown json codeblock wraps
    if content.startswith("```"):
        content = re.sub(r'^```(?:json)?\s*', '', content)
        content = re.sub(r'\s*```$', '', content).strip()

    try:
        # First attempt: Direct parse
        return json.loads(content)
    except json.JSONDecodeError:
        # Second attempt: Extract outermost JSON object
        match = re.search(r'(\{[\s\S]*\})', content)
        if match:
            clean_json = match.group(1)
            # Fix trailing commas
            clean_json = re.sub(r',\s*([\]}])', r'\1', clean_json)

            try:
                return json.loads(clean_json)
            except json.JSONDecodeError:
                # Final attempt: Aggressive cleanup
                clean_json = clean_json.replace('\n', ' ')
                try:
                    return json.loads(clean_json)
                except json.JSONDecodeError as e:
                    raise ValueError(
                        f"Failed to parse AI response as JSON: {e}\n"
                        f"Raw content: {content[:500]}..."
                    )

    raise ValueError(f"No valid JSON found in AI response: {content[:200]}...")


# ─────────────────────────────────────────────────────────────
# Legacy Compatibility (for existing code)
# ─────────────────────────────────────────────────────────────

def call_openrouter_api(prompt: str, model: str = None, max_tokens: int = 4000) -> Dict[str, Any]:
    """
    Legacy function name for backward compatibility.
    Routes to unified AI provider based on AI_PROVIDER setting.
    """
    provider = os.getenv("AI_PROVIDER", "openrouter")
    if provider == "openrouter":
        return _call_openrouter(prompt, model, max_tokens)
    else:
        # If configured to use another provider, route through main function
        return call_ai_api(prompt, provider=provider, model=model, max_tokens=max_tokens)
