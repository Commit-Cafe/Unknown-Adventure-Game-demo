"""《未知探险》确定性裁判引擎与导演分镜记录器。"""
from __future__ import annotations

import random
import uuid
from typing import Any, Callable, Dict, List, Optional, Tuple

from engine.models import (
    ActionSubmission,
    CardType,
    EventType,
    GameState,
    InspectionNote,
    Phase,
    PlayerState,
    Role,
    RoundSummary,
    StoryBeat,
)
from engine.personas import get_personas_copy


# 回调签名类型
RevealCallback = Callable[[GameState, int], Tuple[bool, str, str, str]]
TargetCallback = Callable[[GameState, int, CardType, List[int]], Tuple[int, str, str]]


class UnknownAdventureEngine:
    """严格执行《未知探险》全部规则的确定性状态机。"""

    def __init__(self, seed: Optional[int] = None, game_id: Optional[str] = None) -> None:
        self.seed = seed if seed is not None else random.randint(100000, 999999)
        self.rng = random.Random(self.seed)
        self.game_id = game_id or f"ua_{uuid.uuid4().hex[:8]}"
        self.state = self._init_state()

    def _init_state(self) -> GameState:
        # 1. 随机排座（8套人设随机绑定 1..8 号，8个身份随机绑定 1..8 号）
        personas = get_personas_copy()
        self.rng.shuffle(personas)

        roles = (
            [Role.EXPLORER] * 6
            + [Role.LINGUISTIC_SABOTEUR]
            + [Role.ACTION_SABOTEUR]
        )
        self.rng.shuffle(roles)

        # 2. 生成 60 张行动牌并洗牌
        action_deck: List[CardType] = []
        for card in CardType:
            action_deck.extend([card] * 10)
        self.rng.shuffle(action_deck)

        # 3. 生成 8 轮事件牌并洗牌
        event_deck: List[EventType] = (
            [EventType.SAFE] * 4
            + [EventType.MILD] * 2
            + [EventType.MODERATE] * 1
            + [EventType.SEVERE] * 1
        )
        self.rng.shuffle(event_deck)

        # 4. 初始化 8 名玩家，每人抽 4 张初始手牌
        players: Dict[int, PlayerState] = {}
        for seat in range(1, 9):
            hand = [action_deck.pop() for _ in range(4)]
            players[seat] = PlayerState(
                seat=seat,
                role=roles[seat - 1],
                persona=personas[seat - 1],
                hp=5,
                max_hp=5,
                alive=True,
                hand=hand,
            )

        state = GameState(
            game_id=self.game_id,
            seed=self.seed,
            players=players,
            event_deck=event_deck,
            action_deck=action_deck,
            discard_pile=[],
            round_num=1,
            phase=Phase.PRE_OPEN_MIC,
        )

        # 记录开局导演分镜 Beat
        saboteurs = [p for p in players.values() if p.role.camp == "saboteur"]
        sab_desc = "、".join(f"{p.name}({p.role.label_zh}·{p.persona.codename})" for p in saboteurs)
        seq_desc = " → ".join(f"R{i+1}:{e.label_zh}" for i, e in enumerate(event_deck))
        self._append_beat_to(
            state,
            kind="system",
            title="《未知探险》开局建桌",
            public_text=(
                "8名高能AI玩家随机落座（1号～8号），每人初始体力 5 点、随机抽取 4 张行动牌。"
                "8 轮未知任务已随机封存，第 1 轮行动前公麦正式开启！"
            ),
            thought=f"【上帝视角】本局干扰者：{sab_desc}。\n【8轮事件全序】{seq_desc}",
            camera="wide",
            focus_seats=list(range(1, 9)),
            highlight="🎬 8人高能对局开场",
            sfx_cue="intro_sting",
        )
        return state

    # ------------------------------------------------------------------
    # 辅助方法
    # ------------------------------------------------------------------
    def _append_beat_to(self, state: GameState, **kwargs: Any) -> StoryBeat:
        beat = StoryBeat(
            beat_id=state.next_beat_id(),
            round_num=state.round_num,
            phase=state.phase.value,
            **kwargs,
        )
        state.beats.append(beat)
        return beat

    def append_beat(self, **kwargs: Any) -> StoryBeat:
        return self._append_beat_to(self.state, **kwargs)

    def draw_cards(self, seat: int, count: int) -> List[CardType]:
        """为指定玩家随机摸 count 张行动牌；牌库空时洗混弃牌堆重构。"""
        drawn: List[CardType] = []
        player = self.state.players[seat]
        for _ in range(count):
            if not self.state.action_deck:
                if not self.state.discard_pile:
                    break
                self.state.action_deck = list(self.state.discard_pile)
                self.state.discard_pile.clear()
                self.rng.shuffle(self.state.action_deck)
            card = self.state.action_deck.pop()
            player.hand.append(card)
            drawn.append(card)
        return drawn

    def get_solo_speech_order(self) -> List[int]:
        """按座位顺序轮换起始发言人（第 R 轮从 >= R 的最小存活席位起顺时针发言）。"""
        alive = self.state.alive_seats()
        if not alive:
            return []
        start_seat = ((self.state.round_num - 1) % 8) + 1
        after = [s for s in alive if s >= start_seat]
        before = [s for s in alive if s < start_seat]
        return after + before

    def get_eligible_voters(self) -> List[int]:
        """突发事件轮有投票权的玩家：本轮使用了行动牌且当前仍存活。"""
        return [
            s for s in self.state.alive_seats()
            if self.state.players[s].round_used_any_card
        ]

    # ------------------------------------------------------------------
    # 阶段推进：行动前公麦 -> 行动决策 -> 公布与结算 -> 单独发言 -> 投票前公麦 -> 投票
    # ------------------------------------------------------------------
    def record_speech(
        self,
        seat: int,
        kind: str,
        emotion: str,
        speech: str,
        thought: str,
        camera: str = "closeup",
        highlight: Optional[str] = None,
    ) -> StoryBeat:
        """记录一条玩家发言（行动前公麦 / 单独发言 / 投票前公麦）。"""
        player = self.state.players[seat]
        player.last_emotion = emotion
        title_map = {
            "pre_mic": f"行动前公麦 · {player.name}",
            "solo_speech": f"单独发言 · {player.name}",
            "post_mic": f"投票前公麦 · {player.name}",
        }
        return self.append_beat(
            kind=kind,
            title=title_map.get(kind, player.name),
            public_text=speech,
            speaker_seat=seat,
            emotion=emotion,
            thought=thought,
            camera=camera,
            focus_seats=[seat],
            highlight=highlight,
            sfx_cue="mic_pop" if kind in ("pre_mic", "post_mic") else "spotlight",
        )

    def record_host(
        self,
        title: str,
        speech: str,
        emotion: str = "沉稳控场",
        camera: str = "wide",
        focus_seats: Optional[List[int]] = None,
        highlight: Optional[str] = None,
        sfx_cue: str = "host_cue",
    ) -> StoryBeat:
        """记录一条主持人控场/串场/维持秩序发言。"""
        return self.append_beat(
            kind="host",
            title=title,
            public_text=speech,
            speaker_seat=None,
            emotion=emotion,
            thought=None,
            camera=camera,
            focus_seats=list(focus_seats) if focus_seats is not None else self.state.alive_seats(),
            highlight=highlight,
            sfx_cue=sfx_cue,
        )

    def finish_pre_open_mic(self) -> None:
        if self.state.phase != Phase.PRE_OPEN_MIC:
            raise ValueError(f"Expected PRE_OPEN_MIC, got {self.state.phase}")
        self.state.phase = Phase.ACTION_SELECT

    def validate_submission(self, sub: ActionSubmission) -> ActionSubmission:
        """校验行动提交合法性；不合法则抛出 ValueError。"""
        player = self.state.players[sub.seat]
        if not player.alive:
            raise ValueError(f"{player.name} 已出局，不能提交行动")

        temp_hand = list(player.hand)
        if sub.hidden_card is not None:
            if sub.hidden_card not in temp_hand:
                raise ValueError(f"{player.name} 手牌中没有 {sub.hidden_card.name_zh}")
            temp_hand.remove(sub.hidden_card)
        if sub.extra_card5:
            if CardType.SNIPE not in temp_hand:
                raise ValueError(f"{player.name} 手牌中没有多余的 5 号行动牌可供额外明打")
            temp_hand.remove(CardType.SNIPE)
        return sub

    def submit_actions(self, submissions: List[ActionSubmission]) -> List[StoryBeat]:
        """受理本轮所有存活玩家的暗置与可选额外明打 5 号牌决策。"""
        if self.state.phase != Phase.ACTION_SELECT:
            raise ValueError(f"Expected ACTION_SELECT, got {self.state.phase}")

        alive = set(self.state.alive_seats())
        sub_map = {s.seat: s for s in submissions}
        if set(sub_map.keys()) != alive:
            missing = sorted(alive - set(sub_map.keys()))
            raise ValueError(f"行动提交缺少存活玩家: {missing}")

        # 重置本轮瞬时状态并校验
        for seat in range(1, 9):
            p = self.state.players[seat]
            p.round_hidden_card = None
            p.round_extra_card5 = False
            p.round_used_any_card = False
            p.round_has_vote_boost = False
            p.round_shield_active = False

        self.state.current_round_submissions = {}
        public_lines: List[str] = []
        god_thoughts: List[str] = []
        extra5_seats: List[int] = []

        for seat in sorted(alive):
            sub = self.validate_submission(sub_map[seat])
            p = self.state.players[seat]
            if sub.hidden_card is not None:
                p.hand.remove(sub.hidden_card)
                p.round_hidden_card = sub.hidden_card
            if sub.extra_card5:
                p.hand.remove(CardType.SNIPE)
                p.round_extra_card5 = True
                extra5_seats.append(seat)

            p.round_used_any_card = (p.round_hidden_card is not None) or p.round_extra_card5
            p.round_shield_active = p.round_hidden_card == CardType.SHIELD
            p.last_emotion = sub.emotion or "沉思落子"
            self.state.current_round_submissions[seat] = sub

            # 公众在暗置阶段只知道谁放了暗牌、谁明打了5号牌（不知道暗牌具体牌号）
            act_pub = []
            if p.round_hidden_card is not None:
                act_pub.append("暗置1张")
            if p.round_extra_card5:
                act_pub.append("明打5号牌")
            if not act_pub:
                act_pub.append("本轮不出牌")
            public_lines.append(f"{p.name}:{'+'.join(act_pub)}")

            act_god = []
            if p.round_hidden_card is not None:
                act_god.append(f"暗置[{p.round_hidden_card.name_zh}]")
            if p.round_extra_card5:
                act_god.append("额外明打[5号·强杀牌]")
            if not act_god:
                act_god.append("不出牌")
            god_thoughts.append(f"{p.name}({p.role.label_zh}): {' + '.join(act_god)} | 心思: {sub.thought}")

        highlight = None
        if extra5_seats:
            who = "、".join(f"{s}号" for s in extra5_seats)
            highlight = f"🎯 {who}在行动阶段直接明打 5 号强杀牌！"

        beat = self.append_beat(
            kind="action_submit",
            title=f"第 {self.state.round_num} 轮 · 行动落子完毕",
            public_text="全员已完成行动落子：" + "；".join(public_lines) + "。",
            thought="\n".join(god_thoughts),
            camera="wide",
            focus_seats=extra5_seats or sorted(alive),
            highlight=highlight,
            sfx_cue="cards_down",
            payload={
                "extra5_seats": extra5_seats,
                "public_payload": {"extra5_seats": extra5_seats},
            },
        )
        self.state.phase = Phase.REVEAL_RESOLVE
        return [beat]

    def resolve_round(
        self,
        ask_action_saboteur_reveal: Optional[RevealCallback] = None,
        ask_card_target: Optional[TargetCallback] = None,
    ) -> RoundSummary:
        """公布本轮事件、翻开暗置牌、结算全部牌效与体力扣除，并判定胜负。"""
        if self.state.phase != Phase.REVEAL_RESOLVE:
            raise ValueError(f"Expected REVEAL_RESOLVE, got {self.state.phase}")

        event = self.state.current_event()
        self.state.current_round_revealed = True
        self.state.current_round_event_shown = event
        alive_at_start = self.state.alive_seats()

        played_cards: Dict[int, List[int]] = {}
        cards_spent_this_round: List[CardType] = []
        reveal_parts: List[str] = []
        for seat in alive_at_start:
            p = self.state.players[seat]
            cards: List[CardType] = []
            if p.round_hidden_card is not None:
                cards.append(p.round_hidden_card)
            if p.round_extra_card5:
                cards.append(CardType.SNIPE)
            played_cards[seat] = [int(c) for c in cards]
            cards_spent_this_round.extend(cards)
            if cards:
                reveal_parts.append(f"{p.name}翻出{'+'.join(c.name_zh for c in cards)}")
            else:
                reveal_parts.append(f"{p.name}未出牌")

        summary = RoundSummary(
            round_num=self.state.round_num,
            event=event,
            played_cards=played_cards,
        )

        # 1. 公布事件与亮牌分镜
        ev_highlight = (
            f"🚨 第 {self.state.round_num} 轮：{event.label_zh}！"
            if event.is_emergency
            else f"🌿 第 {self.state.round_num} 轮：{event.label_zh}"
        )
        self.append_beat(
            kind="reveal",
            title=f"第 {self.state.round_num} 轮任务公布：{event.label_zh}",
            public_text=(
                f"本轮任务揭晓为【{event.label_zh}】！全员亮牌："
                + "；".join(reveal_parts) + "。"
            ),
            camera="event_reveal",
            focus_seats=alive_at_start,
            highlight=ev_highlight,
            sfx_cue="alarm_horn" if event.is_emergency else "safe_chime",
            payload={
                "event": event.value,
                "played_cards": {str(k): v for k, v in played_cards.items()},
                "public_payload": {
                    "event": event.value,
                    "played_cards": {str(k): v for k, v in played_cards.items()},
                },
            },
        )

        # 2. 区分安全轮 vs 突发事件轮
        if not event.is_emergency:
            draw_msgs: List[str] = []
            draw_seats: List[int] = []
            wasted_shields: List[int] = []
            for seat in alive_at_start:
                p = self.state.players[seat]
                if p.round_hidden_card == CardType.RISK_DRAW:
                    drawn = self.draw_cards(seat, 2)
                    draw_seats.append(seat)
                    draw_msgs.append(f"{p.name}触发2号险抽牌，摸取 {len(drawn)} 张新牌")
                elif p.round_hidden_card == CardType.SHIELD:
                    wasted_shields.append(seat)

            summary.hp_deltas = {s: 0 for s in alive_at_start}
            self.state.discard_pile.extend(cards_spent_this_round)
            self.state.round_summaries.append(summary)

            resolve_text = "本轮为安全任务，全员体力无损。"
            if draw_msgs:
                resolve_text += " " + "；".join(draw_msgs) + "。"
            if wasted_shields:
                resolve_text += f"（{'、'.join(f'{s}号' for s in wasted_shields)}暗置的6号防护牌本轮空放）"

            hl = None
            if draw_seats:
                hl = f"🃏 {'、'.join(f'{s}号' for s in draw_seats)} 2号牌安全白嫖 +2 张！"
            self.append_beat(
                kind="resolve",
                title=f"第 {self.state.round_num} 轮结算（安全）",
                public_text=resolve_text,
                camera="wide",
                focus_seats=draw_seats or alive_at_start,
                highlight=hl,
                sfx_cue="card_draw" if draw_seats else "resolve_soft",
            )

            # 第 8 轮如果是安全轮，不再投票、无人能变血，直接进入终局判定
            if self.state.round_num >= 8:
                self._finalize_winner(is_end_of_game=True)
            else:
                self.state.phase = Phase.SOLO_SPEECH
            return summary

        # ---- 以下为突发事件结算 ----
        # 2a. 行动干扰者轻度突发事件公示窗口
        mild_damage = 1
        if event == EventType.MILD and not self.state.action_saboteur_skill_used:
            action_sab = next(
                (p for p in self.state.players.values() if p.alive and p.role == Role.ACTION_SABOTEUR),
                None,
            )
            if action_sab is not None and ask_action_saboteur_reveal is not None:
                do_reveal, thought, emotion, speech = ask_action_saboteur_reveal(self.state, action_sab.seat)
                if do_reveal:
                    self.state.action_saboteur_skill_used = True
                    action_sab.public_revealed_role = True
                    action_sab.last_emotion = emotion or "冷笑摊牌"
                    summary.action_saboteur_revealed = True
                    mild_damage = 2
                    self.append_beat(
                        kind="skill",
                        title=f"行动干扰者公示身份 · {action_sab.name}",
                        public_text=(
                            f"{action_sab.name}亮明【行动干扰者】身份！本轮轻度突发事件伤害由 1 点升级为 2 点！"
                            + (f"「{speech}」" if speech else "")
                        ),
                        speaker_seat=action_sab.seat,
                        emotion=emotion or "冷笑摊牌",
                        thought=thought,
                        camera="closeup",
                        focus_seats=[action_sab.seat],
                        highlight=f"🔥 行动干扰者 {action_sab.name} 亮明身份！全员扣血升至 -2！",
                        sfx_cue="saboteur_reveal",
                    )

        # 2b. 收集全部伤害明细与牌效（同步结算，避免座次先后吃亏）
        # damage_records[seat] = [{"source": str, "amount": int, "blockable": bool}]
        damage_records: Dict[int, List[Dict[str, Any]]] = {s: [] for s in alive_at_start}
        action_links: List[Dict[str, Any]] = []
        effect_notes: List[str] = []

        # 牌效按牌号 1 -> 5 结算
        for seat in alive_at_start:
            p = self.state.players[seat]
            if p.round_hidden_card == CardType.INSPECT:
                valid = [s for s in alive_at_start if s != seat]
                if valid:
                    target = self._pick_target(seat, CardType.INSPECT, valid, ask_card_target)
                    target_player = self.state.players[target]
                    note = InspectionNote(
                        round_num=self.state.round_num,
                        target_seat=target,
                        target_role=target_player.role,
                        target_camp=target_player.role.camp,
                    )
                    p.inspections.append(note)
                    camp_zh = "干扰者" if target_player.role.camp == "saboteur" else "探险者"
                    is_hit_sab = target_player.role.camp == "saboteur"
                    self.append_beat(
                        kind="resolve",
                        title=f"1号暗查牌 · {p.name}",
                        public_text=(
                            f"【上帝视角】{p.name}发动 1 号牌暗中查验了 {target_player.name}，"
                            f"结果：{target_player.name}为【{target_player.role.label_zh}】（{camp_zh}阵营）！"
                        ),
                        speaker_seat=seat,
                        emotion="目光如炬" if is_hit_sab else "若有所思",
                        thought=f"私密查验完成：{target_player.name} = {camp_zh}。",
                        camera="dual",
                        focus_seats=[seat, target],
                        links=[{
                            "from": seat,
                            "to": target,
                            "kind": "inspect",
                            "label": f"暗查:{camp_zh}",
                            "masked_label": "暗查身份",
                        }],
                        highlight=f"⚡ {p.name} 1号暗查揪出干扰者！" if is_hit_sab else None,
                        sfx_cue="inspect_ping",
                        private_to_seats=[seat],
                        payload={
                            "masked_public_text": f"{p.name}发动 1 号行动牌，暗中查验了 {target_player.name} 的身份（结果仅 {p.name} 知晓）。",
                            "target_seat": target,
                            "camp": target_player.role.camp,
                        },
                    )
                    effect_notes.append(f"{p.name}用1号牌暗查了{target_player.name}")

        for seat in alive_at_start:
            p = self.state.players[seat]
            if p.round_hidden_card == CardType.RISK_DRAW:
                damage_records[seat].append({"source": "2号行动牌自损", "amount": 1, "blockable": True})
                effect_notes.append(f"{p.name}的2号牌撞上突发事件，额外自扣1血")

        for seat in alive_at_start:
            p = self.state.players[seat]
            if p.round_hidden_card == CardType.NEIGHBOR_HIT:
                neighbors = self.state.living_neighbors(seat)
                drawn = self.draw_cards(seat, 2)
                if neighbors:
                    target = self._pick_target(seat, CardType.NEIGHBOR_HIT, neighbors, ask_card_target)
                    damage_records[target].append({"source": f"{p.name}的3号牌", "amount": 1, "blockable": True})
                    action_links.append({"from": seat, "to": target, "kind": "attack", "label": "3号邻击 -1"})
                    effect_notes.append(f"{p.name}用3号牌攻击相邻{target}号(-1血)并摸{len(drawn)}张牌")
                else:
                    effect_notes.append(f"{p.name}用3号牌摸{len(drawn)}张牌（无相邻目标）")

        for seat in alive_at_start:
            p = self.state.players[seat]
            if p.round_hidden_card == CardType.VOTE_BOOST:
                drawn = self.draw_cards(seat, 1)
                p.round_has_vote_boost = True
                effect_notes.append(f"{p.name}用4号牌摸{len(drawn)}张牌，本轮投票1.5票且不可弃票")

        # 5号强杀牌（暗置 5 号和额外明打 5 号分别结算一次）
        for seat in alive_at_start:
            p = self.state.players[seat]
            snipe_count = (1 if p.round_hidden_card == CardType.SNIPE else 0) + (1 if p.round_extra_card5 else 0)
            valid = [s for s in alive_at_start if s != seat]
            for idx in range(snipe_count):
                if not valid:
                    break
                target = self._pick_target(seat, CardType.SNIPE, valid, ask_card_target)
                damage_records[target].append({"source": f"{p.name}的5号强杀牌", "amount": 1, "blockable": False})
                tag = "5号强杀(无视6号) -1" if snipe_count == 1 else f"5号连杀#{idx+1} -1"
                action_links.append({"from": seat, "to": target, "kind": "snipe", "label": tag})
                effect_notes.append(f"{p.name}用5号牌强杀{target}号(-1血，不可抵消)")

        # 突发事件全员伤害
        for seat in alive_at_start:
            p = self.state.players[seat]
            if event == EventType.MILD:
                damage_records[seat].append({"source": "轻度突发事件", "amount": mild_damage, "blockable": True})
            elif event == EventType.MODERATE:
                dmg = 1 if p.round_used_any_card else 2
                damage_records[seat].append({"source": "中度突发事件", "amount": dmg, "blockable": False})
            elif event == EventType.SEVERE:
                damage_records[seat].append({"source": "重度突发事件", "amount": 2, "blockable": True})

        # 2c. 统一应用 6 号牌全额免疫并扣血
        hp_lines: List[str] = []
        shield_saves: List[Tuple[int, int]] = []
        eliminated_now: List[int] = []

        for seat in alive_at_start:
            p = self.state.players[seat]
            total_dmg = 0
            blocked_dmg = 0
            for rec in damage_records[seat]:
                if p.round_shield_active and rec["blockable"]:
                    blocked_dmg += rec["amount"]
                else:
                    total_dmg += rec["amount"]

            if p.round_shield_active and blocked_dmg > 0:
                shield_saves.append((seat, blocked_dmg))
                action_links.append({"from": seat, "to": seat, "kind": "shield", "label": f"6号免伤 {blocked_dmg}点"})

            p.hp = max(0, p.hp - total_dmg)
            summary.hp_deltas[seat] = -total_dmg
            if total_dmg > 0:
                hp_lines.append(f"{p.name} -{total_dmg}（剩余{p.hp}）")
            elif blocked_dmg > 0:
                hp_lines.append(f"{p.name} 6号神盾免伤{blocked_dmg}点（保持{p.hp}）")
            else:
                hp_lines.append(f"{p.name} 无损（保持{p.hp}）")

            if p.hp <= 0:
                p.alive = False
                p.eliminated_round = self.state.round_num
                p.eliminated_reason = "hp_zero"
                eliminated_now.append(seat)

        summary.eliminated_by_hp = eliminated_now
        self.state.discard_pile.extend(cards_spent_this_round)
        self.state.round_summaries.append(summary)

        # 产出结算总览 Beat
        highlight = None
        if shield_saves:
            best_s, best_b = max(shield_saves, key=lambda x: x[1])
            highlight = f"🛡️ {best_s}号玩家 6 号神盾全额免伤 {best_b} 点！"
        elif any(lnk["kind"] == "snipe" for lnk in action_links):
            highlight = "🩸 5号强杀牌穿透防护命中目标！"

        resolve_text_parts = []
        if effect_notes:
            resolve_text_parts.append("【牌效】" + "；".join(effect_notes) + "。")
        resolve_text_parts.append("【体力变动】" + "；".join(hp_lines) + "。")
        self.append_beat(
            kind="resolve",
            title=f"第 {self.state.round_num} 轮结算（{event.label_zh}）",
            public_text=" ".join(resolve_text_parts),
            camera="wide",
            focus_seats=alive_at_start,
            links=action_links,
            highlight=highlight,
            sfx_cue="shield_block" if shield_saves else "damage_hit",
            payload={
                "hp_deltas": {str(k): v for k, v in summary.hp_deltas.items()},
                "public_payload": {"hp_deltas": {str(k): v for k, v in summary.hp_deltas.items()}},
            },
        )

        # 若有人体力归零出局，单独给一条高燃淘汰分镜
        if eliminated_now:
            who = "、".join(f"{s}号玩家" for s in eliminated_now)
            god_roles = "、".join(
                f"{s}号({self.state.players[s].role.label_zh})" for s in eliminated_now
            )
            self.append_beat(
                kind="elimination",
                title=f"体力归零淘汰 · {who}",
                public_text=f"💀 {who} 体力归零，当场淘汰出局！（出局后身份不予公开）",
                thought=f"【上帝视角】本轮体力归零淘汰者真实身份：{god_roles}。",
                camera="closeup" if len(eliminated_now) == 1 else "wide",
                focus_seats=eliminated_now,
                highlight=f"💀 {who} 体力耗尽出局！",
                sfx_cue="player_eliminated",
            )

        # 检查是否立刻分出胜负
        if self._check_immediate_winner():
            return summary

        self.state.phase = Phase.SOLO_SPEECH
        return summary

    def _pick_target(
        self,
        seat: int,
        card_type: CardType,
        valid_targets: List[int],
        cb: Optional[TargetCallback],
    ) -> int:
        if cb is not None:
            target, _thought, _emotion = cb(self.state, seat, card_type, valid_targets)
            if target in valid_targets:
                return target
        return self.rng.choice(valid_targets)

    def finish_solo_speech(self) -> None:
        if self.state.phase != Phase.SOLO_SPEECH:
            raise ValueError(f"Expected SOLO_SPEECH, got {self.state.phase}")
        event = self.state.current_event()
        if event.is_emergency:
            self.state.phase = Phase.POST_OPEN_MIC
        else:
            # 安全任务轮不投票，跳过投票前公麦，直接进入下一轮行动前公麦
            self._advance_to_next_round()

    def finish_post_open_mic(self) -> None:
        if self.state.phase != Phase.POST_OPEN_MIC:
            raise ValueError(f"Expected POST_OPEN_MIC, got {self.state.phase}")
        self.state.phase = Phase.VOTING

    def resolve_voting(
        self,
        votes: Dict[int, Optional[int]],
        vote_thoughts: Optional[Dict[int, str]] = None,
    ) -> RoundSummary:
        """结算突发事件轮的投票淘汰。"""
        if self.state.phase != Phase.VOTING:
            raise ValueError(f"Expected VOTING, got {self.state.phase}")

        summary = self.state.round_summaries[-1]
        eligible = self.get_eligible_voters()
        alive_set = set(self.state.alive_seats())
        vote_thoughts = vote_thoughts or {}

        if not eligible:
            self.append_beat(
                kind="vote",
                title=f"第 {self.state.round_num} 轮投票 · 跳过",
                public_text="本轮突发事件无存活的出牌玩家，无人拥有投票权，跳过放逐投票。",
                camera="vote_board",
                sfx_cue="vote_skip",
            )
            self._advance_after_vote()
            return summary

        tally: Dict[int, float] = {}
        weights: Dict[int, float] = {}
        cleaned_votes: Dict[int, Optional[int]] = {}
        vote_links: List[Dict[str, Any]] = []
        vote_lines: List[str] = []
        god_lines: List[str] = []

        for voter in eligible:
            p = self.state.players[voter]
            w = 1.5 if p.round_has_vote_boost else 1.0
            weights[voter] = w
            target = votes.get(voter)

            # 校验：4号牌出牌者不可弃票；目标必须存活
            if target is not None and target not in alive_set:
                target = None
            if target is None and p.round_has_vote_boost:
                # 不可弃票，兜底投给一名除自己外的存活玩家
                others = [s for s in sorted(alive_set) if s != voter]
                target = others[0] if others else voter

            cleaned_votes[voter] = target
            if target is not None:
                tally[target] = tally.get(target, 0.0) + w
                w_str = "1.5票" if w == 1.5 else "1票"
                vote_lines.append(f"{p.name}({w_str}) → {target}号")
                vote_links.append({"from": voter, "to": target, "kind": "vote", "label": w_str})
            else:
                vote_lines.append(f"{p.name} 弃票")

            if voter in vote_thoughts and vote_thoughts[voter]:
                god_lines.append(f"{p.name}: {vote_thoughts[voter]}")

        summary.votes = cleaned_votes
        summary.vote_weights = weights
        summary.vote_tally = tally

        # 计票结果判定
        eliminated: Optional[int] = None
        was_tie = False
        highlight = None

        if not tally:
            result_text = "全部有票玩家均选择弃票，本轮无人被投票淘汰。"
        else:
            sorted_tally = sorted(tally.items(), key=lambda x: (-x[1], x[0]))
            top_seat, top_score = sorted_tally[0]
            second_score = sorted_tally[1][1] if len(sorted_tally) > 1 else 0.0

            if len(sorted_tally) > 1 and abs(top_score - second_score) < 1e-6:
                was_tie = True
                tied_seats = [s for s, sc in sorted_tally if abs(sc - top_score) < 1e-6]
                tied_str = "、".join(f"{s}号" for s in tied_seats)
                result_text = f"最高票出现平票（{tied_str}同获 {top_score:g} 票），按规则本轮无人被淘汰！"
                highlight = f"⚖️ 绝命平票！{tied_str}同获 {top_score:g} 票全员逃生！"
            else:
                eliminated = top_seat
                if len(sorted_tally) > 1 and abs((top_score - second_score) - 0.5) < 1e-6:
                    highlight = f"⚖️ 0.5 票绝杀！{top_seat}号以 {top_score:g} 票险遭放逐！"
                else:
                    highlight = f"🗳️ {top_seat}号玩家被放逐出局（{top_score:g} 票）！"
                result_text = f"{top_seat}号玩家以 {top_score:g} 票成为唯一最高票，被放逐出局（身份不予公开）！"

        summary.eliminated_by_vote = eliminated
        summary.vote_was_tie = was_tie

        tally_str = (
            "、".join(f"{s}号:{sc:g}票" for s, sc in sorted(tally.items(), key=lambda x: (-x[1], x[0])))
            if tally
            else "无有效票"
        )
        self.append_beat(
            kind="vote",
            title=f"第 {self.state.round_num} 轮投票结果",
            public_text=f"【投票去向】{'；'.join(vote_lines)}。【计票】{tally_str}。{result_text}",
            thought="\n".join(god_lines) if god_lines else None,
            camera="vote_board",
            focus_seats=[eliminated] if eliminated else list(tally.keys()),
            links=vote_links,
            highlight=highlight,
            sfx_cue="vote_tie" if was_tie else ("player_eliminated" if eliminated else "vote_skip"),
            payload={
                "votes": {str(k): v for k, v in cleaned_votes.items()},
                "tally": {str(k): v for k, v in tally.items()},
                "eliminated": eliminated,
                "was_tie": was_tie,
                "public_payload": {
                    "votes": {str(k): v for k, v in cleaned_votes.items()},
                    "tally": {str(k): v for k, v in tally.items()},
                    "eliminated": eliminated,
                    "was_tie": was_tie,
                },
            },
        )

        if eliminated is not None:
            victim = self.state.players[eliminated]
            victim.alive = False
            victim.eliminated_round = self.state.round_num
            victim.eliminated_reason = "voted_out"
            self.append_beat(
                kind="elimination",
                title=f"放逐出局 · {victim.name}",
                public_text=f"🚪 {victim.name} 被投票淘汰出局！（出局后身份不予公开）",
                thought=f"【上帝视角】被投票放逐的 {victim.name} 真实身份是【{victim.role.label_zh}】。",
                camera="closeup",
                focus_seats=[eliminated],
                highlight=(
                    f"🎯 好人精准投出【{victim.role.label_zh}】！"
                    if victim.role.camp == "saboteur"
                    else f"😱 错投探险者！{victim.name} 含冤离场"
                ),
                sfx_cue="gavel_drop",
            )

        self._advance_after_vote()
        return summary

    def _advance_after_vote(self) -> None:
        if self._check_immediate_winner():
            return
        if self.state.round_num >= 8:
            self._finalize_winner(is_end_of_game=True)
            return
        self._advance_to_next_round()

    def _advance_to_next_round(self) -> None:
        self.state.round_num += 1
        self.state.phase = Phase.PRE_OPEN_MIC
        self.state.current_round_revealed = False
        self.state.current_round_event_shown = None
        self.state.current_round_submissions = {}
        self.state.round_plans = []
        for p in self.state.players.values():
            p.round_hidden_card = None
            p.round_extra_card5 = False
            p.round_used_any_card = False
            p.round_has_vote_boost = False
            p.round_shield_active = False

        self.append_beat(
            kind="system",
            title=f"进入第 {self.state.round_num} 轮",
            public_text=(
                f"第 {self.state.round_num} / 8 轮开始！当前存活 {len(self.state.alive_seats())} 人，"
                "进入【行动前公麦自由讨论】。"
            ),
            camera="wide",
            focus_seats=self.state.alive_seats(),
            sfx_cue="round_start",
        )

    # ------------------------------------------------------------------
    # 胜负判定
    # ------------------------------------------------------------------
    def _check_immediate_winner(self) -> bool:
        alive_exp = [p for p in self.state.players.values() if p.alive and p.role.camp == "explorer"]
        alive_sab = [p for p in self.state.players.values() if p.alive and p.role.camp == "saboteur"]

        if len(alive_exp) == 0 and len(alive_sab) == 0:
            self._set_game_over("saboteur", "全员出局（探险者 0 : 干扰者 0），按规则判定干扰者阵营获胜！")
            return True
        if len(alive_exp) == 0:
            self._set_game_over("saboteur", f"探险者全员出局（干扰者存活 {len(alive_sab)} 人），干扰者阵营获胜！")
            return True
        if len(alive_sab) == 0:
            self._set_game_over("explorer", f"干扰者全员出局（探险者存活 {len(alive_exp)} 人），探险者阵营获胜！")
            return True
        return False

    def _finalize_winner(self, is_end_of_game: bool = True) -> None:
        if self._check_immediate_winner():
            return
        if not is_end_of_game:
            return
        alive_exp = [p for p in self.state.players.values() if p.alive and p.role.camp == "explorer"]
        alive_sab = [p for p in self.state.players.values() if p.alive and p.role.camp == "saboteur"]
        if len(alive_sab) > len(alive_exp):
            self._set_game_over(
                "saboteur",
                f"8 轮全部结束，干扰者存活 {len(alive_sab)} 人 > 探险者存活 {len(alive_exp)} 人，干扰者阵营获胜！",
            )
        elif len(alive_sab) == len(alive_exp):
            self._set_game_over(
                "explorer",
                f"8 轮全部结束，双方存活人数持平（{len(alive_exp)} : {len(alive_sab)}），按规则探险者阵营获胜！",
            )
        else:
            self._set_game_over(
                "explorer",
                f"8 轮全部结束，探险者存活 {len(alive_exp)} 人 > 干扰者存活 {len(alive_sab)} 人，探险者阵营获胜！",
            )

    def _set_game_over(self, winner: str, reason: str) -> None:
        self.state.winner = winner
        self.state.win_reason = reason
        self.state.phase = Phase.GAME_OVER

        reveal_all = "；".join(
            f"{p.name}[{p.persona.codename}]={p.role.label_zh}({'存活' if p.alive else '出局'}, HP {p.hp})"
            for p in self.state.players.values()
        )
        win_zh = "探险者阵营" if winner == "explorer" else "干扰者阵营"
        self.append_beat(
            kind="game_over",
            title=f"终局揭晓 · {win_zh}获胜！",
            public_text=f"🏆 {reason}\n全员身份公开：{reveal_all}",
            thought=f"本局共进行 {self.state.round_num} 轮，获胜方：{win_zh}。",
            camera="wide",
            focus_seats=list(range(1, 9)),
            highlight=f"🏆 {win_zh}获胜！",
            sfx_cue="victory_fanfare",
        )
