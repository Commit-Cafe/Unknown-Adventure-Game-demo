"""阵营差异化提示词、身份保密准则、人设一致性与集体计划提案单元测试。"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agents.base import build_player_view
from agents.director import GameDirector
from agents.glm_agent import GLMPlayerAgent
from agents.host_agent import MockHostAgent
from agents.mock_agent import MockHighIQAgent
from engine.game_engine import UnknownAdventureEngine
from engine.models import CardType, EventType, Role


class TestPromptsAndStrategy(unittest.TestCase):
    def test_system_prompt_differentiates_explorer_and_saboteur(self):
        eng = UnknownAdventureEngine(seed=31415)
        exp_seat = next(p.seat for p in eng.state.players.values() if p.role == Role.EXPLORER)
        sab_seat = next(p.seat for p in eng.state.players.values() if p.role.camp == "saboteur")

        exp_agent = GLMPlayerAgent(seat=exp_seat, api_key="", model="glm-4.7")
        sab_agent = GLMPlayerAgent(seat=sab_seat, api_key="", model="glm-4.7")

        exp_prompt = exp_agent._build_system_prompt(build_player_view(eng.state, exp_seat))
        sab_prompt = sab_agent._build_system_prompt(build_player_view(eng.state, sab_seat))

        # 探险者：不知本轮事件、集体计划、非必要不自报身份、人格一致性
        self.assertIn("你【不知道】本轮是安全任务还是突发事件", exp_prompt)
        self.assertIn("集体计划", exp_prompt)
        self.assertIn("非必要不主动自报", exp_prompt)
        self.assertIn("人格一致性硬约束", exp_prompt)
        self.assertNotIn("saboteur_intel.full_event_sequence", exp_prompt)

        # 干扰者：提前知晓8轮顺序、伪装概率推理、严禁自曝、人格一致性
        self.assertIn("提前知道全部 8 轮事件顺序", sab_prompt)
        self.assertIn("伪装概率推理", sab_prompt)
        self.assertIn("绝对不可以自曝身份", sab_prompt)
        self.assertIn("人格一致性硬约束", sab_prompt)

    def test_collective_plan_recorded_and_cleared_across_rounds(self):
        eng = UnknownAdventureEngine(seed=27182)
        eng.state.event_deck[0] = EventType.SAFE
        eng.state.round_plans.append({"seat": 1, "proposal": "血量低挂6号盾，其余出牌保票"})

        view = build_player_view(eng.state, 2)
        self.assertIn("1号提议「血量低挂6号盾", view["collective_plan"])

        # 主持人中场控场应汇总台面上的计划提案
        host = MockHostAgent()
        _, speech, hl = host.moderate_mic_mid(eng.state, "pre_mic", [1, 2])
        self.assertIn("血量低挂6号盾", speech)
        self.assertEqual(hl, "计划提案汇总")

        # 切到下一轮后提案应自动清空
        eng._advance_to_next_round()
        self.assertEqual(eng.state.round_plans, [])

    def test_mock_agents_differentiate_by_camp_information(self):
        eng = UnknownAdventureEngine(seed=9999)
        eng.state.event_deck[0] = EventType.SAFE
        exp_seat = next(p.seat for p in eng.state.players.values() if p.role == Role.EXPLORER)
        sab_seat = next(p.seat for p in eng.state.players.values() if p.role.camp == "saboteur")

        # 双方同手牌：[2号险抽, 6号防护]；干扰者知本轮安全绝不挂 6 号盾，而是赌 2 号或空过
        eng.state.players[sab_seat].hand = [CardType.RISK_DRAW, CardType.SHIELD]
        sab_agent = MockHighIQAgent(seat=sab_seat, seed=1)
        sab_sub = sab_agent.decide_action(build_player_view(eng.state, sab_seat))
        self.assertNotEqual(sab_sub.hidden_card, CardType.SHIELD)

        # 探险者仅剩 2 血且不知道本轮安全时，应倾向挂 6 号防护保命
        eng.state.players[exp_seat].hp = 2
        eng.state.players[exp_seat].hand = [CardType.RISK_DRAW, CardType.SHIELD]
        exp_agent = MockHighIQAgent(seat=exp_seat, seed=1)
        exp_sub = exp_agent.decide_action(build_player_view(eng.state, exp_seat))
        self.assertEqual(exp_sub.hidden_card, CardType.SHIELD)


if __name__ == "__main__":
    unittest.main()
