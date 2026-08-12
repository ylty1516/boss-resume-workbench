"""Read/write helpers for workbench AI model configuration."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import requests

from paths import get_api_config_path
from security import get_api_key, save_api_key


def _load_raw(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def _atomic_write(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    tmp.replace(path)


def load_ai_config_view(path: str | Path | None = None) -> dict[str, Any]:
    """Return public AI config for the settings page. Never includes raw API key."""
    if path is not None:
        config_path = Path(path)
    else:
        # Prefer local writable config when present.
        write_path = get_api_config_path(for_write=True)
        config_path = write_path if write_path.exists() else get_api_config_path(for_write=False)
    raw = _load_raw(config_path)
    provider = str(raw.get("api_provider") or "").strip()
    base_url = str(raw.get("base_url") or "").strip().rstrip("/")
    model = str(raw.get("model") or "").strip()
    timeout = raw.get("llm_read_timeout", 60)
    try:
        timeout = int(timeout)
    except (TypeError, ValueError):
        timeout = 60
    has_key = bool(provider and base_url and get_api_key(provider, base_url))
    fetched = raw.get("fetched_models") if isinstance(raw.get("fetched_models"), dict) else {}
    cached_models = []
    if provider and base_url:
        cache_key = f"{provider}|{base_url}"
        raw_list = fetched.get(cache_key)
        if isinstance(raw_list, list):
            cached_models = [str(item).strip() for item in raw_list if str(item).strip()]
    return {
        "api_provider": provider,
        "base_url": base_url,
        "model": model,
        "llm_read_timeout": timeout,
        "auto_ai_eval_after_scan": bool(raw.get("auto_ai_eval_after_scan", False)),
        "eval_system_prompt": str(raw.get("eval_system_prompt") or ""),
        "has_api_key": has_key,
        "config_path": str(config_path),
        "saved_models": raw.get("saved_models") if isinstance(raw.get("saved_models"), list) else [],
        "available_models": cached_models,
        "available_model_count": len(cached_models),
    }


def save_ai_config(
    payload: dict[str, Any],
    *,
    path: str | Path | None = None,
    probe: bool = False,
) -> dict[str, Any]:
    """Save AI config. API key goes to OS credential store, never JSON."""
    if not isinstance(payload, dict):
        return {"ok": False, "error": "请求正文必须是对象"}

    provider = str(payload.get("api_provider") or "").strip()
    base_url = str(payload.get("base_url") or "").strip().rstrip("/")
    model = str(payload.get("model") or "").strip()
    timeout_raw = payload.get("llm_read_timeout", 60)
    api_key = str(payload.get("api_key") or "").strip()
    auto_ai = bool(payload.get("auto_ai_eval_after_scan", False))
    eval_prompt = str(payload.get("eval_system_prompt") or "")

    if not provider or not base_url:
        return {"ok": False, "error": "提供商和 Base URL 都不能为空"}
    # model can be filled after fetching remote catalog; allow empty only when
    # caller is explicitly saving partial endpoint settings before selection.
    allow_empty_model = bool(payload.get("allow_empty_model", False))
    if model == "pending-model" and allow_empty_model:
        model = ""
    if not model and not allow_empty_model:
        return {"ok": False, "error": "模型名称不能为空，请先拉取并选择模型"}
    parsed = urlparse(base_url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return {"ok": False, "error": "Base URL 必须是完整的 http/https 地址"}
    try:
        timeout = int(timeout_raw)
    except (TypeError, ValueError):
        return {"ok": False, "error": "读取超时必须是整数"}
    if not 5 <= timeout <= 3600:
        return {"ok": False, "error": "读取超时必须在 5 到 3600 秒之间"}

    config_path = Path(path) if path is not None else get_api_config_path(for_write=True)
    existing = _load_raw(config_path)
    if api_key:
        if not save_api_key(provider, api_key, base_url):
            return {"ok": False, "error": "API Key 保存到系统凭据失败"}

    if not model and allow_empty_model:
        model = str(existing.get("model") or "").strip()

    config = dict(existing)
    config.update({
        "api_provider": provider,
        "base_url": base_url,
        "model": model,
        "llm_read_timeout": timeout,
        "auto_ai_eval_after_scan": auto_ai,
        "eval_system_prompt": eval_prompt,
    })
    config.pop("api_key", None)

    saved_models = config.get("saved_models")
    if not isinstance(saved_models, list):
        saved_models = []
    current_ref = {
        "api_provider": provider,
        "base_url": base_url,
        "model": model,
    }
    saved_models = [
        item for item in saved_models
        if not (
            isinstance(item, dict)
            and item.get("api_provider") == provider
            and str(item.get("base_url") or "").rstrip("/") == base_url
            and item.get("model") == model
        )
    ]
    config["saved_models"] = [current_ref, *saved_models]
    try:
        _atomic_write(config_path, config)
    except OSError as exc:
        return {"ok": False, "error": f"写入配置失败：{exc}"}

    view = load_ai_config_view(config_path)
    result: dict[str, Any] = {
        "ok": True,
        "config": view,
        "message": "AI 配置已保存",
    }

    if probe:
        result["probe"] = probe_ai_config(config_path=config_path)
    return result


def _extract_model_ids(payload: Any) -> list[str]:
    if not isinstance(payload, dict):
        return []
    raw_models = payload.get("data")
    if raw_models is None:
        raw_models = payload.get("models")
    if not isinstance(raw_models, list):
        return []
    models: list[str] = []
    for item in raw_models:
        model_id = item.get("id") if isinstance(item, dict) else item
        model_id = str(model_id or "").strip()
        if model_id:
            models.append(model_id)
    # preserve order, drop duplicates
    return list(dict.fromkeys(models))


def fetch_remote_models(
    *,
    provider: str = "",
    base_url: str = "",
    api_key: str = "",
    path: str | Path | None = None,
    persist: bool = True,
    timeout: tuple[int, int] = (8, 20),
) -> dict[str, Any]:
    """Fetch model catalog from OpenAI-compatible /models endpoint."""
    config_path = Path(path) if path is not None else get_api_config_path(for_write=True)
    view = load_ai_config_view(config_path)
    provider = str(provider or view.get("api_provider") or "").strip()
    base_url = str(base_url or view.get("base_url") or "").strip().rstrip("/")
    api_key = str(api_key or "").strip()
    if not api_key and provider and base_url:
        api_key = str(get_api_key(provider, base_url) or "").strip()

    if not provider or not base_url:
        return {"ok": False, "error": "请先填写提供商和 Base URL", "models": [], "count": 0}
    parsed = urlparse(base_url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return {"ok": False, "error": "Base URL 必须是完整的 http/https 地址", "models": [], "count": 0}
    if not api_key:
        return {"ok": False, "error": "未找到 API Key，请先填写密钥", "models": [], "count": 0}

    models_url = f"{base_url}/models"
    headers = {
        "Authorization": f"Bearer {api_key}",
        "User-Agent": "BossResumeFilter/1.0",
        "Connection": "close",
    }
    try:
        response = requests.get(models_url, headers=headers, timeout=timeout)
    except requests.RequestException as exc:
        return {
            "ok": False,
            "error": f"拉取模型列表失败：{exc}",
            "models": [],
            "count": 0,
            "url": models_url,
        }
    if response.status_code != 200:
        detail = (response.text or "")[:200]
        return {
            "ok": False,
            "error": f"拉取模型列表失败：HTTP {response.status_code} {detail}",
            "models": [],
            "count": 0,
            "url": models_url,
            "http_status": response.status_code,
        }
    try:
        payload = response.json()
    except ValueError:
        return {
            "ok": False,
            "error": "模型列表响应不是合法 JSON",
            "models": [],
            "count": 0,
            "url": models_url,
        }
    models = _extract_model_ids(payload)
    if not models:
        return {
            "ok": False,
            "error": "接口返回了空模型列表",
            "models": [],
            "count": 0,
            "url": models_url,
        }

    if persist:
        raw = _load_raw(config_path)
        raw.setdefault("api_provider", provider)
        raw.setdefault("base_url", base_url)
        # keep existing model if still valid; otherwise don't force overwrite here
        fetched = raw.get("fetched_models")
        if not isinstance(fetched, dict):
            fetched = {}
        fetched[f"{provider}|{base_url}"] = models
        raw["fetched_models"] = fetched
        raw.pop("api_key", None)
        try:
            _atomic_write(config_path, raw)
        except OSError as exc:
            return {
                "ok": True,
                "models": models,
                "count": len(models),
                "warning": f"模型列表已获取，但缓存写入失败：{exc}",
                "url": models_url,
            }

    return {
        "ok": True,
        "models": models,
        "count": len(models),
        "url": models_url,
        "provider": provider,
        "base_url": base_url,
        "message": f"已获取 {len(models)} 个模型",
    }


def probe_ai_config(path: str | Path | None = None) -> dict[str, Any]:
    """Run a tiny connectivity probe against the configured model."""
    view = load_ai_config_view(path)
    provider = view.get("api_provider") or ""
    base_url = view.get("base_url") or ""
    model = view.get("model") or ""
    if not provider or not base_url or not model:
        return {"ok": False, "message": "请先完整配置提供商、Base URL 和模型"}
    api_key = get_api_key(provider, base_url)
    if not api_key:
        return {"ok": False, "message": "未找到 API Key，请先在系统设置中填写并保存"}
    try:
        from llm_eval import test_model_connectivity

        result = test_model_connectivity(
            {
                "api_provider": provider,
                "base_url": base_url,
                "model": model,
                "llm_read_timeout": view.get("llm_read_timeout") or 60,
            },
            api_key,
        )
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "message": f"连通性测试异常：{exc}"}
    return {
        "ok": bool(result.get("ok")),
        "message": str(result.get("message") or ("连通成功" if result.get("ok") else "连通失败")),
        "reply": str(result.get("reply") or "")[:200],
        "elapsed": result.get("elapsed"),
        "protocol": result.get("protocol"),
        "http_status": result.get("http_status"),
        "model": model,
    }
