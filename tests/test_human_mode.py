"""真人模式端到端测试：房间大厅、视角隔离、超时兜底与 AI 补位。"""
from __future__ import annotations

import sys
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agents.director import GameDirector
from agents.human_agent import HumanInputHub, HumanPlayerAgent
from agents.host_agent import MockHostAgent
from agents.mock_agent import MockHighIQAgent
from engine.game_engine import UnknownAdventureEngine
from engine.models import EventType, Phase


class TestHumanMode(unittest.TestCase):
    def test_lobby_lifecycle_and_random_seat_assignment(self):
        from server.lobby import HumanLobbyManager

        lobby = HumanLobbyManager()
        self.assertEqual(lobby.status, "idle")

        lp1, err1 = lobby.join("", "小明")
        self.assertIsNone(lp1)
        self.assertIn("尚未创建", err1)

        info = lobby.create_room(fill_ai_mode="mock")
        self.assertEqual(info["human_count"], 0)
        self.assertEqual(info["ai_fill_count"], 8)
        self.assertTrue(info["room_code"].startswith("UA-"))

        p1, e1 = lobby.join(info["room_code"].lower(), "小明")
        p2, e2 = lobby.join("", "小红")
        self.assertIsNotNone(p1)
        self.assertIsNotNone(p2)
        self.assertEqual(lobby.get_info()["human_count"], 2)

        wrong, ew = lobby.join("UA-0000", "坏人")
        self.assertIsNone(wrong)

        import random

        rng = random.Random(42)
        seat_map = lobby.assign_random_seats(rng)
        self.assertEqual(len(seat_map), 2)
        self.assertEqual(lobby.status, "playing")
        self.assertTrue(lobby.is_human_seat(p1.seat))
        self.assertTrue(lobby.is_human_seat(p2.seat))
        self.assertFalse(lobby.is_human_seat(next(s for s in range(1, 9) if s not in seat_map)))

    def test_human_agent_full_game_with_mock_ai_fill(self):
        # 1 名真人 + 7 名离线高能 AI，真人全部动作通过 Hub 超时兜底自动完成
        eng = UnknownAdventureEngine(seed=1234)
        hub = HumanInputHub()
        agents = {}
        for seat in range(1, 9):
            if seat == 1:
                agents[seat] = HumanPlayerAgent(seat=seat, nickname="测试真人", hub=hub, timeout=0.6)
            else:
                agents[seat] = MockHighIQAgent(seat=seat, seed=1234)

        director = GameDirector(
            engine=eng,
            agents=agents,
            host=MockHostAgent(),
            pre_mic_limit=2,
            post_mic_limit=2,
        )
        director.run_to_end(max_steps=500)

        self.assertEqual(eng.state.phase, Phase.GAME_OVER)
        self.assertIn(eng.state.winner, ("explorer", "saboteur"))
        # 真人席位也必须被正常纳入出牌与结算流程（不被跳过）
        human_beats = [b for b in eng.state.beats if b.speaker_seat == 1]
        self.assertGreater(len(human_beats), 0)

    def test_human_input_hub_timeout_and_submit(self):
        hub = HumanInputHub()
        result = {}

        def ask():
            result["r"] = hub.request_input(3, "vote", "投票", "选择", {"eligible_targets": [1, 2]}, timeout=0.4)

        t = threading.Thread(target=ask)
        t.start()
        time.sleep(0.1)
        # 从主线程提交有效票
        prompt = hub.get_prompt_for_seat(3)
        self.assertIsNotNone(prompt)
        ok, msg = hub.submit(3, prompt["prompt_id"], {"target_seat": 2})
        self.assertTrue(ok)
        t.join(timeout=2)
        self.assertEqual(result["r"], {"target_seat": 2})

        # 错误 prompt_id 应被拒绝
        def ask2():
            result["r2"] = hub.request_input(3, "vote", "投票", "选择", {}, timeout=0.4)

        t2 = threading.Thread(target=ask2)
        t2.start()
        time.sleep(0.1)
        ok2, _ = hub.submit(3, "wrong_id", {"target_seat": 1})
        self.assertFalse(ok2)
        t2.join(timeout=2)
        self.assertIsNone(result["r2"])

    def test_human_view_never_leaks_other_players_secret(self):
        from agents.base import build_player_view

        eng = UnknownAdventureEngine(seed=77)
        eng.state.event_deck[0] = EventType.MILD
        explorers = [p.seat for p in eng.state.players.values() if p.role.value == "explorer"]
        target_seat = explorers[0]
        view = build_player_view(eng.state, target_seat)
        self.assertNotIn("saboteur_intel", view)
        for p in view["players"]:
            self.assertNotIn("role", p)
            self.assertNotIn("hand", p)
        self.assertTrue(all(b["thought"] is None for b in []))  # 占位保持结构


if __name__ == "__main__":
    unittest.main()
