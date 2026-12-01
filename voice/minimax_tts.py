"""MiniMax Voice Design 与同步 TTS 客户端（复用已验证的 /v1/voice_design 与 /v1/t2a_v2 接口）。"""
from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import requests

VOICE_DIR = Path(__file__).resolve().parent
ROOT_DIR = VOICE_DIR.parent
CACHE_DIR = VOICE_DIR / "cache"
PREVIEW_DIR = VOICE_DIR / "previews"
VOICES_FILE = VOICE_DIR / "voices.json"

BASE_URL = "https://api.minimaxi.com"
DEFAULT_MODEL = "speech-2.8-hd"
DEFAULT_SPEED = 1.1

# 防止并发同时猛砸 MiniMax 触发 1002 RPM 限流
_TTS_LOCK = threading.Lock()
_LAST_CALL_TS = 0.0
MIN_CALL_GAP_SEC = 0.6


def resolve_minimax_api_key(override_key: Optional[str] = None) -> str:
    """按优先级读取 MiniMax API Key（绝不打印明文）：显式传入 > 环境变量 > 本项目 .minimax_key > 工作区 voicestudio-video/.minimax_key。"""
    if override_key and override_key.strip():
        return override_key.strip()
    env_k = os.environ.get("MINIMAX_API_KEY", "").strip()
    if env_k:
        return env_k
    candidates = [
        ROOT_DIR / ".minimax_key",
        ROOT_DIR.parent / "voicestudio-video" / ".minimax_key",
    ]
    for p in candidates:
        if p.is_file():
            try:
                val = p.read_text(encoding="utf-8").strip()
                if val:
                    return val
            except Exception:
                pass
    return ""


def map_emotion_to_minimax(emotion_zh: Optional[str]) -> Optional[str]:
    """将中文情感状态词归一为 MiniMax 官方支持的 emotion 枚举（happy/sad/angry/fearful/disgusted/surprised/calm）。"""
    e = str(emotion_zh or "").strip()
    if not e:
        return "calm"
    if re.search(r"笑|窃喜|兴致|挑眉|玩味|胜券|温和|轻描|松了口气|愉悦", e):
        return "happy"
    if re.search(r"质问|逼|冷笑|杀|拍桌|反驳|施压|讽|嘲|怒|震怒|摊牌|骤冷", e):
        return "angry"
    if re.search(r"惊|恍然|愕|震", e):
        return "surprised"
    if re.search(r"警觉|戒备|提防|紧张|慌|忧|狐疑", e):
        return "fearful"
    if re.search(r"无奈|叹|悲|遗憾|含冤", e):
        return "sad"
    if re.search(r"嫌|鄙|厌", e):
        return "disgusted"
    return "calm"


_CN_DIGITS = "零一二三四五六七八九十"


def _fraction_to_zh(m: re.Match) -> str:
    num, den = int(m.group(1)), int(m.group(2))
    if 1 <= num <= 10 and 2 <= den <= 10:
        return f"{_CN_DIGITS[den]}分之{_CN_DIGITS[num]}"
    return m.group(0)


def sanitize_tts_text(text: str) -> str:
    """将书面标点平滑转换为自然口语停顿，避免 TTS 念出机械朗读感。"""
    t = str(text or "").strip()
    t = re.sub(r"\b(\d{1,2})/(\d{1,2})\b", _fraction_to_zh, t)
    t = t.replace("——", "，").replace("—", "，")
    t = t.replace("；", "，").replace("：", "，").replace("\n", "，")
    t = re.sub(r"[「」『』【】“”\"'()（）]", "", t)
    t = re.sub(r"[，,]{2,}", "，", t)
    t = re.sub(r"\s+", " ", t)
    return t.strip("， ")


def design_voice(
    prompt: str,
    preview_text: str,
    voice_id: Optional[str] = None,
    api_key: Optional[str] = None,
    base_url: str = BASE_URL,
    timeout: int = 90,
) -> Tuple[str, bytes]:
    """
    调用 MiniMax 官方 Voice Design 接口（POST /v1/voice_design）按文字描述定制声线。
    返回 (voice_id, trial_audio_mp3_bytes)。
    """
    key = resolve_minimax_api_key(api_key)
    if not key:
        raise RuntimeError("未找到可用的 MiniMax API Key（环境变量或 .minimax_key 均为空）")

    body: Dict[str, Any] = {
        "prompt": prompt,
        "preview_text": preview_text[:500],
    }
    if voice_id:
        body["voice_id"] = voice_id

    last_err = ""
    for attempt in range(4):
        try:
            resp = requests.post(
                f"{base_url.rstrip('/')}/v1/voice_design",
                headers={
                    "Authorization": f"Bearer {key}",
                    "Content-Type": "application/json",
                },
                data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
                timeout=timeout,
            )
            data = resp.json()
            base_resp = data.get("base_resp") or {}
            code = base_resp.get("status_code", 0)
            if code == 1002:
                last_err = f"MiniMax 限流 (1002): {base_resp.get('status_msg', '')}"
                time.sleep(4.0 * (attempt + 1))
                continue
            if code != 0:
                raise RuntimeError(f"Voice Design 失败 base_resp={json.dumps(base_resp, ensure_ascii=False)}")
            vid = str(data.get("voice_id") or voice_id or "").strip()
            trial_hex = str(data.get("trial_audio") or "").strip()
            if not vid or not trial_hex:
                raise RuntimeError("Voice Design 响应缺少 voice_id 或 trial_audio")
            return vid, bytes.fromhex(trial_hex)
        except RuntimeError:
            raise
        except Exception as exc:
            last_err = str(exc)
            time.sleep(2.0 * (attempt + 1))
    raise RuntimeError(f"Voice Design 多次重试后仍失败: {last_err}")


def _cache_key(voice_id: str, text: str, speed: float, emotion: Optional[str], pitch: int, model: str) -> str:
    raw = f"{model}|{voice_id}|{speed:.2f}|{emotion or ''}|{pitch}|{text}"
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()


def synthesize(
    text: str,
    voice_id: str,
    *,
    speed: float = DEFAULT_SPEED,
    emotion: Optional[str] = None,
    pitch: int = 0,
    model: str = DEFAULT_MODEL,
    api_key: Optional[str] = None,
    base_url: str = BASE_URL,
    use_cache: bool = True,
    cache_dir: Path = CACHE_DIR,
    timeout: int = 90,
) -> Dict[str, Any]:
    """
    调用 MiniMax 同步合成接口（POST /v1/t2a_v2），生成 MP3 并自动命中磁盘缓存。
    返回 {"audio_path": Path, "audio_bytes": bytes, "duration_ms": int, "cached": bool, "voice_id": str}。
    """
    global _LAST_CALL_TS
    clean_text = sanitize_tts_text(text)
    if not clean_text:
        raise ValueError("待合成文本不能为空")

    cache_dir.mkdir(parents=True, exist_ok=True)
    ck = _cache_key(voice_id, clean_text, speed, emotion, pitch, model)
    mp3_path = cache_dir / f"{ck}.mp3"
    meta_path = cache_dir / f"{ck}.json"

    if use_cache and mp3_path.is_file() and mp3_path.stat().st_size > 100:
        dur_ms = 0
        if meta_path.is_file():
            try:
                dur_ms = int(json.loads(meta_path.read_text(encoding="utf-8")).get("duration_ms") or 0)
            except Exception:
                pass
        return {
            "audio_path": mp3_path,
            "audio_bytes": mp3_path.read_bytes(),
            "duration_ms": dur_ms,
            "cached": True,
            "voice_id": voice_id,
            "model": model,
        }

    key = resolve_minimax_api_key(api_key)
    if not key:
        raise RuntimeError("未找到可用的 MiniMax API Key")

    voice_setting: Dict[str, Any] = {
        "voice_id": voice_id,
        "speed": round(float(speed), 2),
        "vol": 1.0,
        "pitch": int(pitch),
    }
    if emotion:
        voice_setting["emotion"] = emotion

    body = {
        "model": model,
        "text": clean_text,
        "stream": False,
        "voice_setting": voice_setting,
        "audio_setting": {
            "sample_rate": 32000,
            "bitrate": 128000,
            "format": "mp3",
            "channel": 1,
        },
        "aigc_watermark": False,
    }

    last_err = ""
    for attempt in range(5):
        with _TTS_LOCK:
            wait = MIN_CALL_GAP_SEC - (time.monotonic() - _LAST_CALL_TS)
            if wait > 0:
                time.sleep(wait)
            _LAST_CALL_TS = time.monotonic()

        try:
            resp = requests.post(
                f"{base_url.rstrip('/')}/v1/t2a_v2",
                headers={
                    "Authorization": f"Bearer {key}",
                    "Content-Type": "application/json",
                },
                data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
                timeout=timeout,
            )
            j = resp.json()
            base_resp = j.get("base_resp") or {}
            code = base_resp.get("status_code", 0)
            if code == 1002:
                last_err = f"MiniMax 限流 (1002): {base_resp.get('status_msg', '')}"
                time.sleep(4.0 * (attempt + 1))
                continue
            if code != 0:
                raise RuntimeError(f"TTS 合成失败 base_resp={json.dumps(base_resp, ensure_ascii=False)}")
            audio_hex = ((j.get("data") or {}).get("audio") or "").strip()
            if not audio_hex:
                raise RuntimeError("TTS 响应缺少 audio 数据")

            audio_bytes = bytes.fromhex(audio_hex)
            extra = j.get("extra_info") or (j.get("data") or {}).get("extra_info") or {}
            dur_ms = int(extra.get("audio_length") or 0)
            mp3_path.write_bytes(audio_bytes)
            meta_path.write_text(
                json.dumps(
                    {
                        "voice_id": voice_id,
                        "speed": speed,
                        "emotion": emotion,
                        "model": model,
                        "duration_ms": dur_ms,
                        "chars": extra.get("usage_characters"),
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            return {
                "audio_path": mp3_path,
                "audio_bytes": audio_bytes,
                "duration_ms": dur_ms,
                "cached": False,
                "voice_id": voice_id,
                "model": model,
            }
        except RuntimeError:
            raise
        except Exception as exc:
            last_err = str(exc)
            time.sleep(1.5 * (attempt + 1))

    raise RuntimeError(f"TTS 多次重试后仍失败: {last_err}")


class VoiceRegistry:
    """加载并查询 8 套人设 + 1 套主持人的 MiniMax 声线配置（定制优先，系统音色兜底）。"""

    def __init__(self, voices_file: Path = VOICES_FILE) -> None:
        self.voices_file = voices_file
        self._data: Dict[str, Any] = {}
        self.reload()

    def reload(self) -> None:
        if self.voices_file.is_file():
            self._data = json.loads(self.voices_file.read_text(encoding="utf-8"))
        else:
            self._data = {"default_speed": DEFAULT_SPEED, "default_model": DEFAULT_MODEL, "voices": {}}

    def save(self) -> None:
        self.voices_file.write_text(
            json.dumps(self._data, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    @property
    def default_speed(self) -> float:
        return float(self._data.get("default_speed", DEFAULT_SPEED))

    @property
    def default_model(self) -> str:
        return str(self._data.get("default_model", DEFAULT_MODEL))

    def get_entry(self, persona_id: str) -> Dict[str, Any]:
        voices = self._data.get("voices") or {}
        if persona_id in voices:
            return voices[persona_id]
        return voices.get("host") or {
            "id": persona_id,
            "label": persona_id,
            "voice_id": "",
            "system_fallback": "presenter_male",
            "pitch": 0,
        }

    def get_active_voice_id(self, persona_id: str) -> Tuple[str, bool]:
        """返回 (voice_id, is_custom_designed)。"""
        entry = self.get_entry(persona_id)
        custom = str(entry.get("voice_id") or "").strip()
        if custom:
            return custom, True
        return str(entry.get("system_fallback") or "presenter_male"), False

    def set_custom_voice_id(self, persona_id: str, voice_id: str, preview_file: Optional[str] = None) -> None:
        voices = self._data.setdefault("voices", {})
        if persona_id in voices:
            voices[persona_id]["voice_id"] = voice_id
            if preview_file:
                voices[persona_id]["preview_file"] = preview_file
        self.save()

    def list_public(self) -> List[Dict[str, Any]]:
        out = []
        for pid, entry in (self._data.get("voices") or {}).items():
            active_vid, is_custom = self.get_active_voice_id(pid)
            preview_name = entry.get("preview_file") or f"{pid}.mp3"
            has_preview = (PREVIEW_DIR / preview_name).is_file()
            out.append({
                "id": pid,
                "label": entry.get("label", pid),
                "archetype": entry.get("archetype", ""),
                "gender": entry.get("gender", ""),
                "voice_id": active_vid,
                "is_custom": is_custom,
                "system_fallback": entry.get("system_fallback", ""),
                "pitch": entry.get("pitch", 0),
                "prompt": entry.get("prompt", ""),
                "preview_text": entry.get("preview_text", ""),
                "has_preview": has_preview,
                "preview_url": f"/api/voices/{pid}/preview.mp3",
            })
        return out
