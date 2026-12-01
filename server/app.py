"""《未知探险》轻量 HTTP + SSE 演播室服务（支持主持人控场、6阶段进度、GLM 遥测与 MiniMax 语音门控）。"""
from __future__ import annotations

import json
import mimetypes
import os
import queue
import re
import threading
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import parse_qs, urlparse

from agents.base import build_player_view
from agents.director import GameDirector
from agents.glm_agent import GLMPlayerAgent, GLMTelemetry, test_glm_connection
from agents.host_agent import GLMHostAgent, MockHostAgent
from agents.human_agent import HumanInputHub, HumanPlayerAgent
from agents.mock_agent import MockHighIQAgent
from engine.game_engine import UnknownAdventureEngine
from engine.models import StoryBeat
from engine.replay import export_game_json, export_markdown_report, export_storyboard_json
from server.lobby import HumanLobbyManager
from voice.minimax_tts import (
    DEFAULT_SPEED,
    PREVIEW_DIR,
    VoiceRegistry,
    map_emotion_to_minimax,
    resolve_minimax_api_key,
    synthesize,
)

ROOT_DIR = Path(__file__).resolve().parent.parent
WEB_DIR = ROOT_DIR / "web"
REPLAY_DIR = ROOT_DIR / "replays"
KEY_FILE = ROOT_DIR / ".glm_key"
MINIMAX_KEY_FILE = ROOT_DIR / ".minimax_key"


def load_saved_api_key() -> str:
    if KEY_FILE.is_file():
        try:
            k = KEY_FILE.read_text(encoding="utf-8").strip()
            if k:
                return k
        except Exception:
            pass
    return os.environ.get("GLM_API_KEY", "").strip()


def save_api_key_local(key: str) -> None:
    KEY_FILE.write_text(key.strip(), encoding="utf-8")


class StudioSessionManager:
    """管理演播室对局、主持人与玩家调度、GLM 遥测、MiniMax 语音门控及 SSE 实时推送。"""

    def __init__(self) -> None:
        self.lock = threading.RLock()
        self.engine: Optional[UnknownAdventureEngine] = None
        self.director: Optional[GameDirector] = None
        self.telemetry: GLMTelemetry = GLMTelemetry()
        self.voice_registry: VoiceRegistry = VoiceRegistry()
        self._api_key: str = load_saved_api_key()
        self._minimax_key: str = resolve_minimax_api_key()
        default_mode = "glm" if self._api_key else "mock"
        self.mode: str = default_mode
        self.config: Dict[str, Any] = {
            "mode": default_mode,
            "endpoint_mode": "coding",
            "custom_base_url": "",
            "model": "glm-4.7",
            "pre_mic_limit": 4,
            "post_mic_limit": 4,
            "auto_delay_sec": 1.8,
            "voice_enabled": bool(self._minimax_key),
            "voice_speed": DEFAULT_SPEED,
            "voice_scope": "all_speech",  # "all_speech"（主持人+公麦+单麦+技能）| "solo"（仅单独发言）
        }
        self._busy = False
        self._auto_running = False
        self._auto_thread: Optional[threading.Thread] = None
        self._subscribers: List[queue.Queue] = []

        # 语音门控状态：当前等待前端播完的 beat_id（播完回调 /api/speech-done 后解除）
        self._pending_audio_beat_id: Optional[int] = None
        self._pending_audio_since: float = 0.0
        self._last_tts_error: str = ""
        self._tts_inflight_locks: Dict[int, threading.Lock] = {}

        # 真人模式房间与交互调度
        self.lobby: HumanLobbyManager = HumanLobbyManager()
        self.human_hub: HumanInputHub = HumanInputHub(on_change=self._on_human_prompt_change)
        self.is_human_match: bool = False

        self.new_game(mode=default_mode)

    def subscribe(self) -> queue.Queue:
        q: queue.Queue = queue.Queue(maxsize=200)
        with self.lock:
            self._subscribers.append(q)
        return q

    def unsubscribe(self, q: queue.Queue) -> None:
        with self.lock:
            if q in self._subscribers:
                self._subscribers.remove(q)

    def _broadcast(self, event_name: str, data: Dict[str, Any]) -> None:
        payload = f"event: {event_name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"
        with self.lock:
            dead = []
            for q in self._subscribers:
                try:
                    q.put_nowait(payload)
                except queue.Full:
                    dead.append(q)
            for q in dead:
                self._subscribers.remove(q)

    def _voice_key(self) -> str:
        return self._minimax_key or resolve_minimax_api_key()

    def _should_voice_beat(self, beat: StoryBeat) -> bool:
        if not self.config.get("voice_enabled") or not self._voice_key():
            return False
        scope = self.config.get("voice_scope", "all_speech")
        if scope == "solo":
            return beat.kind == "solo_speech"
        return beat.kind in ("solo_speech", "pre_mic", "post_mic", "host", "skill")

    def _attach_voice_metadata(self, beat: StoryBeat) -> bool:
        """给需要发声的 Beat 写入 audio_url 与声线角色信息，返回是否需要语音门控等待。"""
        if not self._should_voice_beat(beat) or self.engine is None:
            return False
        if beat.speaker_seat is not None:
            persona_id = self.engine.state.players[beat.speaker_seat].persona.id
        else:
            persona_id = "host"
        audio_url = f"/api/tts/{beat.beat_id}.mp3"
        speed = float(self.config.get("voice_speed") or DEFAULT_SPEED)
        beat.payload["audio_url"] = audio_url
        beat.payload["voice_persona"] = persona_id
        beat.payload["voice_speed"] = speed
        pub_payload = beat.payload.setdefault("public_payload", {})
        if isinstance(pub_payload, dict):
            pub_payload["audio_url"] = audio_url
            pub_payload["voice_persona"] = persona_id
            pub_payload["voice_speed"] = speed
        return True

    def get_public_config(self) -> Dict[str, Any]:
        with self.lock:
            self.voice_registry.reload()
            voices_list = self.voice_registry.list_public()
            custom_cnt = sum(1 for v in voices_list if v["is_custom"])
            return {
                **self.config,
                "has_api_key": bool(self._api_key),
                "has_local_key_file": KEY_FILE.is_file(),
                "has_minimax_key": bool(self._voice_key()),
                "custom_voices_count": custom_cnt,
                "total_voices_count": len(voices_list),
                "pending_audio_beat_id": self._pending_audio_beat_id,
                "last_tts_error": self._last_tts_error,
                "busy": self._busy,
                "auto_running": self._auto_running,
                "is_human_match": self.is_human_match,
                "waiting_humans": self.human_hub.list_waiting_seats(),
                "lobby": self.lobby.get_info(include_tokens=False),
                "telemetry": self.telemetry.to_dict(),
            }

    def update_config(self, body: Dict[str, Any]) -> Dict[str, Any]:
        with self.lock:
            for k in (
                "mode",
                "endpoint_mode",
                "custom_base_url",
                "model",
                "pre_mic_limit",
                "post_mic_limit",
                "auto_delay_sec",
                "voice_enabled",
                "voice_speed",
                "voice_scope",
            ):
                if k in body and body[k] is not None:
                    self.config[k] = body[k]
            if "voice_speed" in body and body["voice_speed"] is not None:
                self.config["voice_speed"] = max(0.7, min(1.5, float(body["voice_speed"])))
            if not self.config.get("voice_enabled"):
                self._pending_audio_beat_id = None
            if "api_key" in body and isinstance(body["api_key"], str) and body["api_key"].strip():
                self._api_key = body["api_key"].strip()
                if body.get("save_key_local", True):
                    save_api_key_local(self._api_key)
            if "minimax_key" in body and isinstance(body["minimax_key"], str) and body["minimax_key"].strip():
                self._minimax_key = body["minimax_key"].strip()
                if body.get("save_key_local", True):
                    MINIMAX_KEY_FILE.write_text(self._minimax_key, encoding="utf-8")
            return self.get_public_config()

    def new_game(
        self,
        mode: Optional[str] = None,
        seed: Optional[int] = None,
        overrides: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        self.stop_auto()
        self.human_hub.cancel_all()
        with self.lock:
            self.lobby.reset_to_idle()
            self.is_human_match = False
            if overrides:
                self.update_config(overrides)
            use_mode = mode or self.config["mode"]
            self.config["mode"] = use_mode
            self.mode = use_mode
            self.telemetry = GLMTelemetry()
            self._pending_audio_beat_id = None
            self._last_tts_error = ""

            engine = UnknownAdventureEngine(seed=seed)
            agents = {}
            model = str(self.config.get("model") or "glm-4.7")
            endpoint_mode = str(self.config.get("endpoint_mode") or "coding")
            custom_base = str(self.config.get("custom_base_url") or "")

            for seat in range(1, 9):
                if use_mode == "glm":
                    agents[seat] = GLMPlayerAgent(
                        seat=seat,
                        api_key=self._api_key,
                        model=model,
                        endpoint_mode=endpoint_mode,
                        custom_base_url=custom_base,
                        fallback_seed=engine.seed,
                        telemetry=self.telemetry,
                    )
                else:
                    agents[seat] = MockHighIQAgent(seat=seat, seed=engine.seed)

            host = (
                GLMHostAgent(
                    api_key=self._api_key,
                    model=model,
                    endpoint_mode=endpoint_mode,
                    custom_base_url=custom_base,
                    telemetry=self.telemetry,
                )
                if use_mode == "glm"
                else MockHostAgent()
            )

            self.engine = engine
            self.director = GameDirector(
                engine=engine,
                agents=agents,
                host=host,
                pre_mic_limit=int(self.config.get("pre_mic_limit") or 4),
                post_mic_limit=int(self.config.get("post_mic_limit") or 4),
                on_beat=self._on_beat,
                on_status=self._on_live_status,
            )
            snap = self.snapshot(god_view=True)
        self._broadcast("reset", {"game_id": engine.game_id, "mode": use_mode})
        return snap

    def _on_beat(self, beat: StoryBeat) -> None:
        if self._attach_voice_metadata(beat):
            with self.lock:
                self._pending_audio_beat_id = beat.beat_id
                self._pending_audio_since = time.monotonic()
        self._broadcast("beat", {"beat_id": beat.beat_id, "round": beat.round_num, "kind": beat.kind})

    def _on_live_status(self, text: str) -> None:
        self._broadcast("live_status", {"live_status": text, "busy": self._busy})

    def _on_human_prompt_change(self) -> None:
        self._broadcast("human_prompt", {"waiting": self.human_hub.list_waiting_seats()})

    # ------------------------------------------------------------------
    # 真人模式（1~8 人入座，未满由 AI 自动补齐）
    # ------------------------------------------------------------------
    def create_human_lobby(self, fill_ai_mode: str = "glm") -> Dict[str, Any]:
        self.stop_auto()
        self.human_hub.cancel_all()
        info = self.lobby.create_room(fill_ai_mode=fill_ai_mode)
        self._broadcast("lobby_changed", info)
        return info

    def join_human_lobby(self, room_code: str, nickname: str) -> Dict[str, Any]:
        lp, err = self.lobby.join(room_code, nickname)
        if err or lp is None:
            return {"ok": False, "error": err}
        self._broadcast("lobby_changed", self.lobby.get_info(include_tokens=False))
        return {
            "ok": True,
            "player": lp.to_host_dict(),
            "lobby": self.lobby.get_info(include_tokens=False),
        }

    def remove_human_player(self, token: str) -> Dict[str, Any]:
        ok = self.lobby.remove_by_token(token)
        self._broadcast("lobby_changed", self.lobby.get_info(include_tokens=False))
        return {"ok": ok, "lobby": self.lobby.get_info(include_tokens=True)}

    def start_human_match(self, seed: Optional[int] = None, auto_run: bool = True) -> Dict[str, Any]:
        self.stop_auto()
        self.human_hub.cancel_all()
        with self.lock:
            if self.lobby.status != "waiting" or len(self.lobby.players) == 0:
                return {"ok": False, "error": "请先创建房间并至少加入 1 名真人玩家"}

            engine = UnknownAdventureEngine(seed=seed)
            seat_map = self.lobby.assign_random_seats(engine.rng)
            fill_mode = self.lobby.fill_ai_mode
            self.is_human_match = True
            self.telemetry = GLMTelemetry()
            self._pending_audio_beat_id = None
            self._last_tts_error = ""

            model = str(self.config.get("model") or "glm-4.7")
            endpoint_mode = str(self.config.get("endpoint_mode") or "coding")
            custom_base = str(self.config.get("custom_base_url") or "")

            agents = {}
            for seat in range(1, 9):
                if seat in seat_map:
                    lp = seat_map[seat]
                    agents[seat] = HumanPlayerAgent(seat=seat, nickname=lp.nickname, hub=self.human_hub)
                elif fill_mode == "glm" and self._api_key:
                    agents[seat] = GLMPlayerAgent(
                        seat=seat,
                        api_key=self._api_key,
                        model=model,
                        endpoint_mode=endpoint_mode,
                        custom_base_url=custom_base,
                        fallback_seed=engine.seed,
                        telemetry=self.telemetry,
                    )
                else:
                    agents[seat] = MockHighIQAgent(seat=seat, seed=engine.seed)

            host = (
                GLMHostAgent(
                    api_key=self._api_key,
                    model=model,
                    endpoint_mode=endpoint_mode,
                    custom_base_url=custom_base,
                    telemetry=self.telemetry,
                )
                if fill_mode == "glm" and self._api_key
                else MockHostAgent()
            )

            self.engine = engine
            self.director = GameDirector(
                engine=engine,
                agents=agents,
                host=host,
                pre_mic_limit=int(self.config.get("pre_mic_limit") or 4),
                post_mic_limit=int(self.config.get("post_mic_limit") or 4),
                on_beat=self._on_beat,
                on_status=self._on_live_status,
            )
            lobby_info = self.lobby.get_info(include_tokens=True)

        self._broadcast("reset", {"game_id": engine.game_id, "mode": "human"})
        self._broadcast("lobby_changed", self.lobby.get_info(include_tokens=False))
        if auto_run:
            self.start_auto(delay_sec=1.2)
        return {"ok": True, "game_id": engine.game_id, "lobby": lobby_info}

    def get_human_player_state(self, token: str) -> Dict[str, Any]:
        lp = self.lobby.get_by_token(token)
        if lp is None:
            return {"ok": False, "error": "无效的玩家令牌，请重新加入房间"}
        lobby_pub = self.lobby.get_info(include_tokens=False)
        if self.lobby.status != "playing" or lp.seat is None or self.engine is None:
            return {
                "ok": True,
                "status": "waiting",
                "nickname": lp.nickname,
                "seat": None,
                "lobby": lobby_pub,
                "pending_prompt": None,
            }
        with self.lock:
            view = build_player_view(self.engine.state, lp.seat)
            progress = self.director.get_progress() if self.director else {}
            winner = self.engine.state.winner
            win_reason = self.engine.state.win_reason
            prompt = self.human_hub.get_prompt_for_seat(lp.seat)
        return {
            "ok": True,
            "status": "game_over" if winner else "playing",
            "nickname": lp.nickname,
            "seat": lp.seat,
            "lobby": lobby_pub,
            "view": view,
            "progress": progress,
            "winner": winner,
            "win_reason": win_reason,
            "pending_prompt": prompt,
            "waiting_seats": [p["seat"] for p in self.human_hub.list_waiting_seats()],
        }

    def submit_human_action(self, token: str, prompt_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        lp = self.lobby.get_by_token(token)
        if lp is None or lp.seat is None:
            return {"ok": False, "error": "无效玩家令牌或尚未分座"}
        ok, msg = self.human_hub.submit(lp.seat, prompt_id, payload)
        return {"ok": ok, "message": msg}

    def mark_speech_done(self, beat_id: Optional[int] = None) -> Dict[str, Any]:
        with self.lock:
            if beat_id is None or self._pending_audio_beat_id == beat_id:
                self._pending_audio_beat_id = None
            pending = self._pending_audio_beat_id
        self._broadcast("audio_done", {"beat_id": beat_id, "pending_audio_beat_id": pending})
        return {"ok": True, "pending_audio_beat_id": pending}

    def synthesize_beat_audio(self, beat_id: int) -> bytes:
        """按 beat_id 懒合成并缓存 MP3 语音（带单 beat 互斥锁，杜绝并发重复合成）。"""
        with self.lock:
            beat_lock = self._tts_inflight_locks.setdefault(beat_id, threading.Lock())
        with beat_lock:
            with self.lock:
                if self.engine is None:
                    raise KeyError("no active game")
                beat = next((b for b in self.engine.state.beats if b.beat_id == beat_id), None)
                if beat is None:
                    raise KeyError(f"beat {beat_id} not found")
                persona_id = beat.payload.get("voice_persona")
                if not persona_id:
                    persona_id = (
                        self.engine.state.players[beat.speaker_seat].persona.id
                        if beat.speaker_seat is not None
                        else "host"
                    )
                text = beat.public_text
                emotion_zh = beat.emotion
                speed = float(beat.payload.get("voice_speed") or self.config.get("voice_speed") or DEFAULT_SPEED)
                key = self._voice_key()

            self.voice_registry.reload()
            entry = self.voice_registry.get_entry(persona_id)
            vid, _ = self.voice_registry.get_active_voice_id(persona_id)
            mmx_emotion = map_emotion_to_minimax(emotion_zh)
            pitch = int(entry.get("pitch") or 0)
            try:
                res = synthesize(
                    text=text,
                    voice_id=vid,
                    speed=speed,
                    emotion=mmx_emotion,
                    pitch=pitch,
                    model=self.voice_registry.default_model,
                    api_key=key,
                    use_cache=True,
                )
                with self.lock:
                    self._last_tts_error = ""
                    beat.payload["duration_ms"] = res["duration_ms"]
                return res["audio_bytes"]
            except Exception as exc:
                with self.lock:
                    self._last_tts_error = str(exc)[:220]
                raise

    def get_voice_preview_audio(self, persona_id: str) -> bytes:
        """获取指定角色的试听音频：已有 previews/<id>.mp3 直接读；否则用当前声线按 1.1x 实时合成。"""
        self.voice_registry.reload()
        entry = self.voice_registry.get_entry(persona_id)
        preview_name = entry.get("preview_file") or f"{persona_id}.mp3"
        preview_path = PREVIEW_DIR / preview_name
        if preview_path.is_file() and preview_path.stat().st_size > 100:
            return preview_path.read_bytes()

        vid, _ = self.voice_registry.get_active_voice_id(persona_id)
        text = entry.get("preview_text") or "大家好，准备开始本轮未知探险。"
        res = synthesize(
            text=text,
            voice_id=vid,
            speed=float(self.config.get("voice_speed") or DEFAULT_SPEED),
            emotion="calm",
            pitch=int(entry.get("pitch") or 0),
            model=self.voice_registry.default_model,
            api_key=self._voice_key(),
            use_cache=True,
        )
        PREVIEW_DIR.mkdir(parents=True, exist_ok=True)
        preview_path.write_bytes(res["audio_bytes"])
        return res["audio_bytes"]

    def snapshot(self, god_view: bool = True) -> Dict[str, Any]:
        with self.lock:
            if self.engine is None:
                return {"error": "no active game"}
            data = export_game_json(self.engine.state, god_view=god_view)
            data["studio"] = self.get_public_config()
            data["progress"] = self.director.get_progress() if self.director else {}
            return data

    def step_once(self, force: bool = False) -> Dict[str, Any]:
        with self.lock:
            if self._busy:
                return {"status": "busy"}
            if self.director is None or self.engine is None:
                return {"error": "no active game"}
            if self.director.is_finished:
                return {"status": "finished", "new_beats": 0}
            if force:
                self._pending_audio_beat_id = None
            self._busy = True
        self._broadcast("status", {"busy": True, "auto_running": self._auto_running})
        try:
            new_beats = self.director.step()
            if self.director.is_finished:
                self._autosave_replay()
            return {
                "status": "finished" if self.director.is_finished else "ok",
                "new_beats": len(new_beats),
                "round": self.engine.state.round_num,
                "phase": self.engine.state.phase.value,
                "pending_audio_beat_id": self._pending_audio_beat_id,
            }
        finally:
            with self.lock:
                self._busy = False
            self._broadcast("state_changed", {"busy": False, "auto_running": self._auto_running})

    def start_auto(self, delay_sec: Optional[float] = None) -> Dict[str, Any]:
        with self.lock:
            if delay_sec is not None:
                self.config["auto_delay_sec"] = max(0.3, min(15.0, float(delay_sec)))
            if self._auto_running:
                return {"auto_running": True}
            self._auto_running = True
            self._auto_thread = threading.Thread(target=self._auto_loop, daemon=True)
            self._auto_thread.start()
        self._broadcast("status", {"busy": self._busy, "auto_running": True})
        return {"auto_running": True}

    def stop_auto(self) -> Dict[str, Any]:
        with self.lock:
            self._auto_running = False
            self._pending_audio_beat_id = None
        self._broadcast("status", {"busy": self._busy, "auto_running": False})
        return {"auto_running": False}

    def step_async(self) -> Dict[str, Any]:
        """异步触发单步推进（真人模式下防止 HTTP 阻塞等待人类输入）。"""
        with self.lock:
            if self._busy:
                return {"status": "busy"}
            if self.director is None or self.director.is_finished:
                return {"status": "finished"}
        threading.Thread(target=self.step_once, kwargs={"force": True}, daemon=True).start()
        return {"status": "started"}

    def _auto_loop(self) -> None:
        while True:
            with self.lock:
                if not self._auto_running or self.director is None or self.director.is_finished:
                    self._auto_running = False
                    break
                delay = float(self.config.get("auto_delay_sec") or 1.8)
            self.step_once()

            # 语音门控：若本拍需要播放语音，严格等待前端播完并回调 /api/speech-done（最长兜底 60s）
            waited_audio = False
            while True:
                with self.lock:
                    if not self._auto_running or (self.director and self.director.is_finished):
                        break
                    pending_id = self._pending_audio_beat_id
                    voice_on = bool(self.config.get("voice_enabled"))
                    elapsed_audio = time.monotonic() - self._pending_audio_since
                if pending_id is None or not voice_on:
                    break
                waited_audio = True
                if elapsed_audio > 60.0:
                    with self.lock:
                        self._pending_audio_beat_id = None
                    break
                time.sleep(0.15)

            # 语音刚播完留 0.45 秒自然呼吸停顿；非语音拍按设定 auto_delay_sec 等待
            wait_target = 0.45 if waited_audio else delay
            elapsed = 0.0
            while elapsed < wait_target:
                with self.lock:
                    if not self._auto_running or (self.director and self.director.is_finished):
                        break
                time.sleep(0.12)
                elapsed += 0.12
        self._broadcast("status", {"busy": self._busy, "auto_running": False})

    def _autosave_replay(self) -> None:
        if not self.engine:
            return
        try:
            REPLAY_DIR.mkdir(parents=True, exist_ok=True)
            gid = self.engine.state.game_id
            sb = export_storyboard_json(self.engine.state)
            (REPLAY_DIR / f"{gid}_storyboard.json").write_text(
                json.dumps(sb, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            md = export_markdown_report(self.engine.state, god_view=True)
            (REPLAY_DIR / f"{gid}_report.md").write_text(md, encoding="utf-8")
        except Exception:
            pass


SESSION = StudioSessionManager()


class StudioHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


class StudioHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: Any) -> None:
        return

    def _send_json(self, data: Any, status: int = 200) -> None:
        raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(raw)

    def _send_bytes(self, raw: bytes, content_type: str, cache_control: str = "no-store") -> None:
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", cache_control)
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(raw)

    def _send_text(
        self,
        text: str,
        content_type: str = "text/plain; charset=utf-8",
        filename: Optional[str] = None,
    ) -> None:
        raw = text.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Connection", "close")
        if filename:
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.end_headers()
        self.wfile.write(raw)

    def _read_json_body(self) -> Dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0") or 0)
        if length <= 0:
            return {}
        raw = self.rfile.read(length)
        return json.loads(raw.decode("utf-8"))

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query)

        if path == "/api/state":
            god = qs.get("view", ["god"])[0] != "explorer"
            self._send_json(SESSION.snapshot(god_view=god))
            return

        if path == "/api/config":
            self._send_json(SESSION.get_public_config())
            return

        if path == "/api/lobby":
            include_tokens = qs.get("host", ["0"])[0] == "1"
            self._send_json(SESSION.lobby.get_info(include_tokens=include_tokens))
            return

        if path == "/api/human/state":
            token = (qs.get("token", [""])[0] or "").strip()
            self._send_json(SESSION.get_human_player_state(token))
            return

        if path == "/play":
            play_html = WEB_DIR / "play.html"
            if play_html.is_file():
                self._send_bytes(play_html.read_bytes(), "text/html; charset=utf-8")
                return
            self.send_error(HTTPStatus.NOT_FOUND, "play.html not found")
            return

        if path == "/api/voices":
            SESSION.voice_registry.reload()
            self._send_json({
                "has_minimax_key": bool(SESSION._voice_key()),
                "voice_enabled": bool(SESSION.config.get("voice_enabled")),
                "voice_speed": float(SESSION.config.get("voice_speed") or DEFAULT_SPEED),
                "voices": SESSION.voice_registry.list_public(),
            })
            return

        if path == "/api/tts/status":
            cfg = SESSION.get_public_config()
            self._send_json({
                "voice_enabled": cfg["voice_enabled"],
                "voice_speed": cfg["voice_speed"],
                "voice_scope": cfg["voice_scope"],
                "has_minimax_key": cfg["has_minimax_key"],
                "custom_voices_count": cfg["custom_voices_count"],
                "total_voices_count": cfg["total_voices_count"],
                "pending_audio_beat_id": cfg["pending_audio_beat_id"],
                "last_tts_error": cfg["last_tts_error"],
            })
            return

        # 语音合成接口：GET /api/tts/<beat_id>.mp3
        m_tts = re.fullmatch(r"/api/tts/(\d+)\.mp3", path)
        if m_tts:
            beat_id = int(m_tts.group(1))
            try:
                audio = SESSION.synthesize_beat_audio(beat_id)
                self._send_bytes(audio, "audio/mpeg", cache_control="public, max-age=3600")
            except KeyError as exc:
                self._send_json({"error": str(exc)}, status=404)
            except Exception as exc:
                self._send_json({"error": str(exc)}, status=502)
            return

        # 角色声线试听接口：GET /api/voices/<persona_id>/preview.mp3
        m_prev = re.fullmatch(r"/api/voices/([a-zA-Z0-9_-]+)/preview\.mp3", path)
        if m_prev:
            pid = m_prev.group(1)
            try:
                audio = SESSION.get_voice_preview_audio(pid)
                self._send_bytes(audio, "audio/mpeg", cache_control="public, max-age=600")
            except Exception as exc:
                self._send_json({"error": str(exc)}, status=502)
            return

        if path == "/api/export/markdown":
            god = qs.get("view", ["god"])[0] != "explorer"
            if SESSION.engine is None:
                self._send_json({"error": "no active game"}, status=404)
                return
            md = export_markdown_report(SESSION.engine.state, god_view=god)
            gid = SESSION.engine.state.game_id
            self._send_text(md, "text/markdown; charset=utf-8", filename=f"unknown_adventure_{gid}.md")
            return

        if path == "/api/export/storyboard":
            if SESSION.engine is None:
                self._send_json({"error": "no active game"}, status=404)
                return
            sb = export_storyboard_json(SESSION.engine.state)
            gid = SESSION.engine.state.game_id
            self._send_text(
                json.dumps(sb, ensure_ascii=False, indent=2),
                "application/json; charset=utf-8",
                filename=f"unknown_adventure_{gid}_storyboard.json",
            )
            return

        if path == "/api/events":
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "keep-alive")
            self.end_headers()
            q = SESSION.subscribe()
            try:
                self.wfile.write(b"event: connected\ndata: {}\n\n")
                self.wfile.flush()
                while True:
                    try:
                        msg = q.get(timeout=15.0)
                        self.wfile.write(msg.encode("utf-8"))
                        self.wfile.flush()
                    except queue.Empty:
                        self.wfile.write(b": ping\n\n")
                        self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                pass
            finally:
                SESSION.unsubscribe(q)
            return

        rel = "index.html" if path in ("/", "") else path.lstrip("/")
        file_path = (WEB_DIR / rel).resolve()
        if not str(file_path).startswith(str(WEB_DIR.resolve())) or not file_path.is_file():
            self.send_error(HTTPStatus.NOT_FOUND, "Not Found")
            return

        mime, _ = mimetypes.guess_type(str(file_path))
        raw = file_path.read_bytes()
        is_text = (mime or "").startswith("text/") or mime == "application/javascript"
        ct = f"{mime or 'application/octet-stream'}; charset=utf-8" if is_text else (mime or "application/octet-stream")
        self._send_bytes(raw, ct)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        try:
            body = self._read_json_body()
        except Exception:
            self._send_json({"error": "invalid json"}, status=400)
            return

        if path == "/api/new-game":
            seed = body.get("seed")
            if seed is not None and str(seed).strip() != "":
                try:
                    seed = int(seed)
                except ValueError:
                    seed = None
            else:
                seed = None
            snap = SESSION.new_game(mode=body.get("mode"), seed=seed, overrides=body)
            self._send_json(snap)
            return

        if path == "/api/config":
            self._send_json(SESSION.update_config(body))
            return

        if path == "/api/speech-done":
            beat_id = body.get("beat_id")
            self._send_json(SESSION.mark_speech_done(int(beat_id) if beat_id is not None else None))
            return

        if path == "/api/test-glm":
            api_key = (body.get("api_key") or "").strip() or SESSION._api_key
            ok, msg = test_glm_connection(
                api_key=api_key,
                model=str(body.get("model") or SESSION.config.get("model") or "glm-4.7"),
                endpoint_mode=str(body.get("endpoint_mode") or SESSION.config.get("endpoint_mode") or "coding"),
                custom_base_url=str(body.get("custom_base_url") or SESSION.config.get("custom_base_url") or ""),
            )
            self._send_json({"ok": ok, "message": msg})
            return

        if path == "/api/step":
            if SESSION.is_human_match:
                res = SESSION.step_async()
            else:
                res = SESSION.step_once(force=bool(body.get("force", True)))
            self._send_json(res)
            return

        if path == "/api/lobby/create":
            res = SESSION.create_human_lobby(fill_ai_mode=str(body.get("fill_ai_mode") or "glm"))
            self._send_json(res)
            return

        if path == "/api/lobby/join":
            res = SESSION.join_human_lobby(
                room_code=str(body.get("room_code") or ""),
                nickname=str(body.get("nickname") or ""),
            )
            self._send_json(res)
            return

        if path == "/api/lobby/remove":
            res = SESSION.remove_human_player(str(body.get("token") or ""))
            self._send_json(res)
            return

        if path == "/api/lobby/start":
            seed = body.get("seed")
            if seed is not None and str(seed).strip() != "":
                try:
                    seed = int(seed)
                except ValueError:
                    seed = None
            else:
                seed = None
            res = SESSION.start_human_match(seed=seed, auto_run=bool(body.get("auto_run", True)))
            self._send_json(res)
            return

        if path == "/api/human/submit":
            res = SESSION.submit_human_action(
                token=str(body.get("token") or ""),
                prompt_id=str(body.get("prompt_id") or ""),
                payload=body.get("payload") or {},
            )
            self._send_json(res)
            return

        if path == "/api/auto/start":
            res = SESSION.start_auto(delay_sec=body.get("delay_sec"))
            self._send_json(res)
            return

        if path == "/api/auto/stop":
            res = SESSION.stop_auto()
            self._send_json(res)
            return

        self.send_error(HTTPStatus.NOT_FOUND, "Unknown API endpoint")


def run_server(host: str = "127.0.0.1", port: int = 8765) -> None:
    httpd = StudioHTTPServer((host, port), StudioHandler)
    print(f"[未知探险 AI 对局演播台] 已启动：http://{host}:{port}")
    print("按 Ctrl+C 停止服务。")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n服务已停止。")
    finally:
        SESSION.stop_auto()
        httpd.server_close()
