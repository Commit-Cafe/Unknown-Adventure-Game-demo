"""《未知探险》裁判引擎全规则边界单元测试。"""
from __future__ import annotations

import sys
import unittest
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from engine.game_engine import UnknownAdventureEngine
from engine.models import ActionSubmission, CardType, EventType, Phase, Role


def make_all_pass_subs(engine: UnknownAdventureEngine, overrides=None):
    overrides = overrides or {}
    subs = []
    for seat in engine.state.alive_seats():
        if seat in overrides:
            subs.append(overrides[seat])
        else:
            subs.append(ActionSubmission(seat=seat, hidden_card=None, extra_card5=False))
    return subs


class TestGameEngineRules(unittest.TestCase):
    def test_initial_setup_invariants(self):
        eng = UnknownAdventureEngine(seed=12345)
        st = eng.state
        self.assertEqual(len(st.players), 8)
        self.assertEqual(sorted(st.players.keys()), list(range(1, 9)))

        role_counts = Counter(p.role for p in st.players.values())
        self.assertEqual(role_counts[Role.EXPLORER], 6)
        self.assertEqual(role_counts[Role.LINGUISTIC_SABOTEUR], 1)
        self.assertEqual(role_counts[Role.ACTION_SABOTEUR], 1)

        # 8 套人设互不重复
        persona_ids = {p.persona.id for p in st.players.values()}
        self.assertEqual(len(persona_ids), 8)

        # 每人 5 血、4 牌，总牌库 60 张（各 10 张）
        all_cards = list(st.action_deck)
        for p in st.players.values():
            self.assertEqual(p.hp, 5)
            self.assertEqual(len(p.hand), 4)
            all_cards.extend(p.hand)
        self.assertEqual(len(all_cards), 60)
        card_counts = Counter(all_cards)
        for ct in CardType:
            self.assertEqual(card_counts[ct], 10)

        # 8 轮事件：4 安全 / 2 轻度 / 1 中度 / 1 重度
        ev_counts = Counter(st.event_deck)
        self.assertEqual(len(st.event_deck), 8)
        self.assertEqual(ev_counts[EventType.SAFE], 4)
        self.assertEqual(ev_counts[EventType.MILD], 2)
        self.assertEqual(ev_counts[EventType.MODERATE], 1)
        self.assertEqual(ev_counts[EventType.SEVERE], 1)

    def test_safe_round_card2_draws_and_card6_wasted_no_voting(self):
        eng = UnknownAdventureEngine(seed=101)
        eng.state.event_deck[0] = EventType.SAFE
        eng.state.players[1].hand = [CardType.RISK_DRAW, CardType.INSPECT]
        eng.state.players[2].hand = [CardType.SHIELD]

        eng.finish_pre_open_mic()
        eng.submit_actions(make_all_pass_subs(eng, {
            1: ActionSubmission(seat=1, hidden_card=CardType.RISK_DRAW),
            2: ActionSubmission(seat=2, hidden_card=CardType.SHIELD),
        }))
        eng.resolve_round()

        # 1 号安全轮用 2 号：耗 1 张摸 2 张 => 净 +1（手牌变 3 张），满血
        self.assertEqual(len(eng.state.players[1].hand), 3)
        self.assertEqual(eng.state.players[1].hp, 5)
        # 2 号 6 号牌空放浪费，手牌变 0
        self.assertEqual(len(eng.state.players[2].hand), 0)
        self.assertEqual(eng.state.players[2].hp, 5)

        # 安全轮单独发言后直接跳到第 2 轮行动前公麦，不进入投票
        self.assertEqual(eng.state.phase, Phase.SOLO_SPEECH)
        eng.finish_solo_speech()
        self.assertEqual(eng.state.round_num, 2)
        self.assertEqual(eng.state.phase, Phase.PRE_OPEN_MIC)

    def test_mild_event_action_saboteur_reveal_and_shield_blocks_all(self):
        eng = UnknownAdventureEngine(seed=202)
        eng.state.event_deck[0] = EventType.MILD
        action_sab = next(p for p in eng.state.players.values() if p.role == Role.ACTION_SABOTEUR)
        other_seat = 1 if action_sab.seat != 1 else 2
        eng.state.players[other_seat].hand = [CardType.SHIELD]

        eng.finish_pre_open_mic()
        eng.submit_actions(make_all_pass_subs(eng, {
            other_seat: ActionSubmission(seat=other_seat, hidden_card=CardType.SHIELD),
        }))
        eng.resolve_round(
            ask_action_saboteur_reveal=lambda st, seat: (True, "加伤", "冷笑", "全员掉2血")
        )

        self.assertTrue(eng.state.action_saboteur_skill_used)
        self.assertTrue(action_sab.public_revealed_role)
        # 挂了 6 号牌的人免疫公示后的 2 点轻度扣血
        self.assertEqual(eng.state.players[other_seat].hp, 5)
        # 其余人（含行动干扰者自己）扣 2 点
        self.assertEqual(action_sab.hp, 3)

    def test_moderate_event_ignores_card6_and_extra_card5_counts_as_played(self):
        eng = UnknownAdventureEngine(seed=303)
        eng.state.event_deck[0] = EventType.MODERATE
        eng.state.players[1].hand = [CardType.SHIELD]
        eng.state.players[2].hand = [CardType.SNIPE]  # 仅额外明打 5 号牌
        eng.state.players[3].hand = [CardType.INSPECT]  # 不出牌

        eng.finish_pre_open_mic()
        eng.submit_actions(make_all_pass_subs(eng, {
            1: ActionSubmission(seat=1, hidden_card=CardType.SHIELD),
            2: ActionSubmission(seat=2, hidden_card=None, extra_card5=True),
        }))
        eng.resolve_round(
            ask_card_target=lambda st, seat, ct, valid: (3, "打3号", "冷笑")
        )

        # 1 号虽挂 6 号牌，但中度突发不可被 6 号抵消，因出牌扣 1 血 => 4 血
        self.assertEqual(eng.state.players[1].hp, 4)
        # 2 号仅明打 5 号牌，计为出牌 => 中度扣 1 血 => 4 血，且有投票权
        self.assertEqual(eng.state.players[2].hp, 4)
        self.assertIn(2, eng.get_eligible_voters())
        # 3 号未出牌（中度 -2）且吃 2 号的 5 号强杀（-1） => 共 -3 => 2 血，且无投票权
        self.assertEqual(eng.state.players[3].hp, 2)
        self.assertNotIn(3, eng.get_eligible_voters())

    def test_severe_shield_blocks_severe_and_card3_but_not_card5(self):
        eng = UnknownAdventureEngine(seed=404)
        eng.state.event_deck[0] = EventType.SEVERE
        eng.state.players[1].hand = [CardType.SHIELD]
        eng.state.players[2].hand = [CardType.NEIGHBOR_HIT, CardType.SNIPE]
        eng.state.players[3].hand = [CardType.RISK_DRAW]

        eng.finish_pre_open_mic()
        eng.submit_actions(make_all_pass_subs(eng, {
            1: ActionSubmission(seat=1, hidden_card=CardType.SHIELD),
            # 2 号同时暗置 3 号 + 额外明打 5 号（方案 A 组合技）
            2: ActionSubmission(seat=2, hidden_card=CardType.NEIGHBOR_HIT, extra_card5=True),
            3: ActionSubmission(seat=3, hidden_card=CardType.RISK_DRAW),
        }))
        eng.resolve_round(
            ask_card_target=lambda st, seat, ct, valid: (1, "集火1号", "施压")
        )

        # 1 号受：重度(-2可免) + 3号(-1可免) + 5号(-1不可免) => 仅掉 1 血剩 4
        self.assertEqual(eng.state.players[1].hp, 4)
        # 3 号受：重度(-2) + 2号突发自损(-1) => 掉 3 血剩 2
        self.assertEqual(eng.state.players[3].hp, 2)
        # 2 号用 3 号牌摸了 2 张，打掉 2 张（3号+5号），手牌归 2
        self.assertEqual(len(eng.state.players[2].hand), 2)

    def test_cannot_double_use_single_card5(self):
        eng = UnknownAdventureEngine(seed=505)
        eng.state.players[1].hand = [CardType.SNIPE]  # 只有 1 张 5 号牌
        eng.finish_pre_open_mic()
        with self.assertRaises(ValueError):
            eng.validate_submission(
                ActionSubmission(seat=1, hidden_card=CardType.SNIPE, extra_card5=True)
            )

    def test_card3_living_neighbors_wrap_and_skip_eliminated(self):
        eng = UnknownAdventureEngine(seed=606)
        eng.state.players[2].alive = False
        eng.state.players[8].alive = False
        self.assertEqual(eng.state.living_neighbors(1), [7, 3])

    def test_voting_card4_half_vote_no_abstain_and_tie_no_elim(self):
        # 场景 A：4 号牌 1.5 票绝杀 1 票
        eng = UnknownAdventureEngine(seed=707)
        eng.state.event_deck[0] = EventType.MILD
        eng.state.players[1].hand = [CardType.VOTE_BOOST]
        eng.state.players[2].hand = [CardType.INSPECT]
        eng.finish_pre_open_mic()
        eng.submit_actions(make_all_pass_subs(eng, {
            1: ActionSubmission(seat=1, hidden_card=CardType.VOTE_BOOST),
            2: ActionSubmission(seat=2, hidden_card=CardType.INSPECT),
        }))
        eng.resolve_round()
        eng.finish_solo_speech()
        eng.finish_post_open_mic()
        # 1号(1.5票)投3号，2号(1票)投4号 => 3号以 1.5 > 1.0 遭放逐
        summary = eng.resolve_voting({1: 3, 2: 4})
        self.assertEqual(summary.eliminated_by_vote, 3)
        self.assertFalse(eng.state.players[3].alive)

        # 场景 B：平票无人出局
        eng2 = UnknownAdventureEngine(seed=708)
        eng2.state.event_deck[0] = EventType.MILD
        eng2.state.players[1].hand = [CardType.INSPECT]
        eng2.state.players[2].hand = [CardType.INSPECT]
        eng2.finish_pre_open_mic()
        eng2.submit_actions(make_all_pass_subs(eng2, {
            1: ActionSubmission(seat=1, hidden_card=CardType.INSPECT),
            2: ActionSubmission(seat=2, hidden_card=CardType.INSPECT),
        }))
        eng2.resolve_round()
        eng2.finish_solo_speech()
        eng2.finish_post_open_mic()
        summary2 = eng2.resolve_voting({1: 3, 2: 4})
        self.assertTrue(summary2.vote_was_tie)
        self.assertIsNone(summary2.eliminated_by_vote)
        self.assertTrue(eng2.state.players[3].alive)
        self.assertTrue(eng2.state.players[4].alive)

    def test_deck_reshuffle_when_empty(self):
        eng = UnknownAdventureEngine(seed=808)
        eng.state.action_deck = []
        eng.state.discard_pile = [CardType.INSPECT, CardType.SHIELD]
        drawn = eng.draw_cards(1, 2)
        self.assertEqual(len(drawn), 2)
        self.assertEqual(len(eng.state.discard_pile), 0)

    def test_win_conditions_all_branches(self):
        # 1. 全员出局 -> 干扰者胜
        eng = UnknownAdventureEngine(seed=901)
        for p in eng.state.players.values():
            p.alive = False
            p.hp = 0
        self.assertTrue(eng._check_immediate_winner())
        self.assertEqual(eng.state.winner, "saboteur")

        # 2. 干扰者全灭 -> 探险者胜
        eng2 = UnknownAdventureEngine(seed=902)
        for p in eng2.state.players.values():
            if p.role.camp == "saboteur":
                p.alive = False
                p.hp = 0
        self.assertTrue(eng2._check_immediate_winner())
        self.assertEqual(eng2.state.winner, "explorer")

        # 3. 8 轮结束人数持平 (2 vs 2) -> 探险者胜
        eng3 = UnknownAdventureEngine(seed=903)
        exp_kept = 0
        for p in eng3.state.players.values():
            if p.role.camp == "explorer":
                if exp_kept < 2:
                    exp_kept += 1
                else:
                    p.alive = False
        eng3._finalize_winner(is_end_of_game=True)
        self.assertEqual(eng3.state.winner, "explorer")

        # 4. 8 轮结束干扰者人数更多 (1 vs 2) -> 干扰者胜
        eng4 = UnknownAdventureEngine(seed=904)
        exp_kept = 0
        for p in eng4.state.players.values():
            if p.role.camp == "explorer":
                if exp_kept < 1:
                    exp_kept += 1
                else:
                    p.alive = False
        eng4._finalize_winner(is_end_of_game=True)
        self.assertEqual(eng4.state.winner, "saboteur")


if __name__ == "__main__":
    unittest.main()
