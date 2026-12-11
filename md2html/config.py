"""LLM 연결 설정 저장/로드.

우선순위: /data/config.json (설정 페이지에서 저장) > 환경변수 > 기본값.
설정 페이지에서 입력한 값은 CONFIG_PATH(JSON)로 영속되어 재기동에도 유지된다.
"""
import os
import json
import threading

CONFIG_PATH = os.environ.get("CONFIG_PATH", "/data/config.json")
_lock = threading.Lock()

_KEYS = ("base_url", "api_key", "model", "timeout")


def _defaults() -> dict:
    return {
        "base_url": os.environ.get("OPENAI_BASE_URL", "http://host.docker.internal:8000/v1").rstrip("/"),
        "api_key": os.environ.get("OPENAI_API_KEY", "EMPTY"),
        "model": os.environ.get("OPENAI_MODEL", "qwen3-30b-a3b"),
        "timeout": int(os.environ.get("LLM_TIMEOUT", "300")),
    }


def load_config() -> dict:
    cfg = _defaults()
    try:
        with open(CONFIG_PATH, encoding="utf-8") as f:
            saved = json.load(f)
        for k in _KEYS:
            v = saved.get(k)
            if v not in (None, ""):
                cfg[k] = v
    except FileNotFoundError:
        pass
    except Exception:
        pass
    cfg["base_url"] = str(cfg["base_url"]).rstrip("/")
    try:
        cfg["timeout"] = int(cfg["timeout"])
    except (TypeError, ValueError):
        cfg["timeout"] = 300
    return cfg


def save_config(update: dict) -> dict:
    cfg = load_config()
    for k in _KEYS:
        if k in update and update[k] not in (None, ""):
            cfg[k] = update[k]
    cfg["base_url"] = str(cfg["base_url"]).rstrip("/")
    try:
        cfg["timeout"] = int(cfg["timeout"])
    except (TypeError, ValueError):
        cfg["timeout"] = 300
    d = os.path.dirname(CONFIG_PATH)
    if d:
        os.makedirs(d, exist_ok=True)
    with _lock:
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump({k: cfg[k] for k in _KEYS}, f, ensure_ascii=False, indent=2)
    return cfg
