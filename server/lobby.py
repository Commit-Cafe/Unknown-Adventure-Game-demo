"""真人模式房间大厅管理（支持 1~8 名真人加入、同机多开热座与 AI 自动补位）。"""
from __future__ import annotations

import random
import socket
import threading
import uuid
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple


def detect_lan_ip() -> str:
    """探测本机局域网 IP（用于生成手机/好友同 Wi-Fi 加入链接）。"""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


@dataclass
class LobbyPlayer:
    token: str
    nickname: str
    seat: Optional[int] = None  # 开局随机分配 1..8

    def to_public_dict(self) -> Dict[str, Any]:
        return {
            "nickname": self.nickname,
            "seat": self.seat,
        }

    def to_host_dict(self) -> Dict[str, Any]:
        return {
            "nickname": self.nickname,
            "seat": self.seat,
            "token": self.token,
            "play_url": f"/play?token={self.token}",
        }


class HumanLobbyManager:
    """管理真人对局房间、加入令牌与开局随机分座映射。"""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self.room_code: str = ""
        self.status: str = "idle"  # idle | waiting | playing
        self.fill_ai_mode: str = "glm"  # 空位补齐 AI 类型：glm | mock
        self.players: List[LobbyPlayer] = []
        self._by_token: Dict[str, LobbyPlayer] = {}
        self._seat_to_player: Dict[int, LobbyPlayer] = {}

    def create_room(self, fill_ai_mode: str = "glm") -> Dict[str, Any]:
        with self._lock:
            self.room_code = f"UA-{random.randint(1000, 9999)}"
            self.status = "waiting"
            self.fill_ai_mode = fill_ai_mode if fill_ai_mode in ("glm", "mock") else "glm"
            self.players = []
            self._by_token = {}
            self._seat_to_player = {}
            return self.get_info(include_tokens=True)

    def join(self, room_code: str, nickname: str) -> Tuple[Optional[LobbyPlayer], str]:
        with self._lock:
            if self.status == "idle":
                return None, "当前尚未创建真人房间，请先由房主建房。"
            if self.status != "waiting":
                return None, "该房间已开局，无法中途加入。"
            if room_code and room_code.strip().upper() != self.room_code.upper():
                return None, f"房间码不匹配（当前房间码：{self.room_code}）"
            if len(self.players) >= 8:
                return None, "房间已满 8 名真人玩家。"

            nick = (nickname or "").strip()[:16] or f"玩家{len(self.players) + 1}"
            token = f"pt_{uuid.uuid4().hex[:12]}"
            lp = LobbyPlayer(token=token, nickname=nick)
            self.players.append(lp)
            self._by_token[token] = lp
            return lp, ""

    def remove_by_token(self, token: str) -> bool:
        with self._lock:
            if self.status != "waiting":
                return False
            lp = self._by_token.pop(token, None)
            if lp is None:
                return False
            self.players = [p for p in self.players if p.token != token]
            return True

    def assign_random_seats(self, rng: random.Random) -> Dict[int, LobbyPlayer]:
        """开局时将所有真人玩家随机分配到 1..8 号席位（其余空位由 AI 补齐）。"""
        with self._lock:
            seats = list(range(1, 9))
            rng.shuffle(seats)
            self._seat_to_player = {}
            for lp, seat in zip(self.players, seats):
                lp.seat = seat
                self._seat_to_player[seat] = lp
            self.status = "playing"
            return dict(self._seat_to_player)

    def reset_to_idle(self) -> None:
        with self._lock:
            self.status = "idle"
            self.room_code = ""
            self.players = []
            self._by_token = {}
            self._seat_to_player = {}

    def get_by_token(self, token: str) -> Optional[LobbyPlayer]:
        with self._lock:
            return self._by_token.get(token)

    def get_seat_nickname(self, seat: int) -> Optional[str]:
        with self._lock:
            lp = self._seat_to_player.get(seat)
            return lp.nickname if lp else None

    def is_human_seat(self, seat: int) -> bool:
        with self._lock:
            return seat in self._seat_to_player

    def get_info(self, include_tokens: bool = False) -> Dict[str, Any]:
        with self._lock:
            return {
                "room_code": self.room_code,
                "status": self.status,
                "fill_ai_mode": self.fill_ai_mode,
                "human_count": len(self.players),
                "ai_fill_count": max(0, 8 - len(self.players)),
                "lan_ip": detect_lan_ip(),
                "players": [
                    p.to_host_dict() if include_tokens else p.to_public_dict()
                    for p in self.players
                ],
            }
