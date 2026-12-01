"""严格信息隔离防泄露测试。"""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agents.base import build_player_view
from engine.game_engine import UnknownAdventureEngine
from engine.models import ActionSubmission, CardType, EventType, Role
from engine.replay import export_game_json


class TestVisibilityIsolation(unittest.TestCase):
    def test_explorer_cannot_see_saboteur_intel_or_others_secrets(self):
        eng = UnknownAdventureEngine(seed=2026)
        eng.state.event_deck[0] = EventType.MILD

        explorers = [p.seat for p in eng.state.players.values() if p.role == Role.EXPLORER]
        saboteurs = [p.seat for p in eng.state.players.values() if p.role.camp == "saboteur"]
        inspector = explorers[0]
        bystander = explorers[1]
        target_sab = saboteurs[0]

        eng.state.players[inspector].hand = [CardType.INSPECT]
        eng.finish_pre_open_mic()
        subs = [
            ActionSubmission(seat=s, hidden_card=CardType.INSPECT if s == inspector else None, thought=f"SECRET_THOUGHT_{s}")
            for s in eng.state.alive_seats()
        ]
        eng.submit_actions(subs)
        eng.resolve_round(
            ask_card_target=lambda st, seat, ct, valid: (target_sab, "暗查目标", "目光如炬")
        )

        # 旁观探险者视角检查
        bystander_view = build_player_view(eng.state, bystander)
        self.assertNotIn("saboteur_intel", bystander_view)
        # 旁观者看不到任何人的内心 OS
        dumped = json.dumps(bystander_view, ensure_ascii=False)
        self.assertNotIn("SECRET_THOUGHT_", dumped)
        # 旁观者看不到 1 号牌查验的阵营结果
        self.assertNotIn("上帝视角", dumped)
        self.assertEqual(bystander_view["self"]["inspections"], [])
        # 旁观者看不到他人手牌数组
        for p in bystander_view["players"]:
            self.assertNotIn("hand", p)
            self.assertNotIn("role", p)

        # 查验者本人能看到自己的查验记录
        inspector_view = build_player_view(eng.state, inspector)
        self.assertEqual(len(inspector_view["self"]["inspections"]), 1)
        self.assertEqual(inspector_view["self"]["inspections"][0]["target_seat"], target_sab)
        self.assertEqual(inspector_view["self"]["inspections"][0]["target_camp"], "saboteur")

        # 干扰者视角必须能看到队友与全部 8 轮事件顺序，但依然看不到旁人内心 OS
        sab_view = build_player_view(eng.state, target_sab)
        self.assertIn("saboteur_intel", sab_view)
        self.assertEqual(len(sab_view["saboteur_intel"]["full_event_sequence"]), 8)
        self.assertEqual(sab_view["saboteur_intel"]["teammate_seat"], saboteurs[1])
        self.assertNotIn("SECRET_THOUGHT_", json.dumps(sab_view, ensure_ascii=False))

    def test_web_explorer_view_masks_future_events_and_roles(self):
        eng = UnknownAdventureEngine(seed=2027)
        pub = export_game_json(eng.state, god_view=False)
        # 开局尚未揭晓第 1 轮，8 轮事件全为 unknown
        self.assertTrue(all(ev["event"] == "unknown" for ev in pub["event_deck"]))
        for p in pub["players"]:
            self.assertNotIn("role", p)
            self.assertNotIn("hand", p)
        for b in pub["beats"]:
            self.assertIsNone(b["thought"])

        god = export_game_json(eng.state, god_view=True)
        self.assertTrue(all(ev["event"] != "unknown" for ev in god["event_deck"]))
        self.assertTrue(all("role" in p and "hand" in p for p in god["players"]))


if __name__ == "__main__":
    unittest.main()
