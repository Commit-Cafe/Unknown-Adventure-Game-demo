"""Agent 抽象基类与严格信息隔离过滤器（build_player_view）。"""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional, Tuple

from engine.models import ActionSubmission, CardType, GameState, Role


def build_player_view(state: GameState, seat: int, max_recent_beats: int = 36) -> Dict[str, Any]:
    """
    构造仅包含 seat 玩家合法可见信息的视角字典。
    安全红线：
    - 探险者绝不可看到：他人真实身份（除已公示的行动干扰者）、他人手牌、他人 1 号私查结果、未来事件顺序、他人内心 OS。
    - 干扰者额外可见：队友编号与角色、完整 8 轮事件顺序表；但仍不可看到他人手牌、他人 1 号私查与内心 OS。
    """
    me = state.players[seat]
    is_saboteur = me.role.camp == "saboteur"

    players_public = []
    for s in range(1, 9):
        p = state.players[s]
        entry = {
            "seat": p.seat,
            "name": p.name,
            "persona_codename": p.persona.codename,
            "persona_archetype": p.persona.archetype,
            "hp": p.hp,
            "alive": p.alive,
            "hand_count": len(p.hand),
            "public_revealed_role": p.role.label_zh if p.public_revealed_role else None,
            "eliminated_round": p.eliminated_round,
            "eliminated_reason": p.eliminated_reason,
            "round_used_any_card": p.round_used_any_card if state.current_round_revealed else None,
            "round_has_vote_boost": p.round_has_vote_boost if state.current_round_revealed else False,
        }
        players_public.append(entry)

    # 仅保留合法可见的公开历史（彻底去除 thought，私密查验仅对本人展开）
    visible_log: List[Dict[str, Any]] = []
    for b in state.beats[-max_recent_beats:]:
        if b.private_to_seats is not None and seat not in b.private_to_seats:
            text = b.payload.get("masked_public_text", "（一次暗中查验已完成）")
        else:
            text = b.public_text
        visible_log.append({
            "round": b.round_num,
            "phase": b.phase,
            "kind": b.kind,
            "speaker": f"{b.speaker_seat}号玩家" if b.speaker_seat else "裁判",
            "emotion": b.emotion,
            "text": text,
        })

    # 已公布的事件历史
    revealed_events = []
    for i, ev in enumerate(state.event_deck):
        r_idx = i + 1
        if r_idx < state.round_num or (r_idx == state.round_num and state.current_round_revealed):
            revealed_events.append({"round": r_idx, "event": ev.label_zh})

    view: Dict[str, Any] = {
        "round_num": state.round_num,
        "total_rounds": 8,
        "phase": state.phase.value,
        "phase_zh": state.phase.label_zh,
        "deck_remaining": len(state.action_deck),
        "action_saboteur_skill_used": state.action_saboteur_skill_used,
        "self": {
            "seat": me.seat,
            "name": me.name,
            "role": me.role.value,
            "role_zh": me.role.label_zh,
            "camp": me.role.camp,
            "hp": me.hp,
            "alive": me.alive,
            "persona": {
                "id": me.persona.id,
                "codename": me.persona.codename,
                "archetype": me.persona.archetype,
                "style_guide": me.persona.style_guide,
                "sample_emotions": list(me.persona.sample_emotions),
                "aggression": me.persona.aggression,
                "risk_appetite": me.persona.risk_appetite,
                "caution": me.persona.caution,
            },
            "hand": [int(c) for c in me.hand],
            "hand_detail": [{"card": int(c), "name": c.name_zh, "desc": c.short_desc} for c in me.hand],
            "living_neighbors": state.living_neighbors(seat),
            "inspections": [n.to_dict() for n in me.inspections],
            "round_used_any_card": me.round_used_any_card,
            "round_has_vote_boost": me.round_has_vote_boost,
        },
        "players": players_public,
        "revealed_events": revealed_events,
        "remaining_event_counts": state.remaining_event_counts(include_current=not state.current_round_revealed),
        "round_plans": list(state.round_plans),
        "collective_plan": "；".join(f"{x['seat']}号提议「{x['proposal']}」" for x in state.round_plans) if state.round_plans else "",
        "round_summaries": [r.to_dict() for r in state.round_summaries],
        "recent_log": visible_log,
    }

    if is_saboteur:
        teammate = next(
            (p for p in state.players.values() if p.seat != seat and p.role.camp == "saboteur"),
            None,
        )
        view["saboteur_intel"] = {
            "teammate_seat": teammate.seat if teammate else None,
            "teammate_name": teammate.name if teammate else None,
            "teammate_role_zh": teammate.role.label_zh if teammate else None,
            "teammate_alive": teammate.alive if teammate else False,
            "full_event_sequence": [
                {"round": i + 1, "event": ev.value, "event_zh": ev.label_zh}
                for i, ev in enumerate(state.event_deck)
            ],
        }

    return view


class BasePlayerAgent(ABC):
    """AI 玩家决策与发言接口。"""

    def __init__(self, seat: int) -> None:
        self.seat = seat

    @abstractmethod
    def decide_open_mic(
        self,
        view: Dict[str, Any],
        stage: str,  # "pre_mic" | "post_mic"
        speeches_so_far: int,
    ) -> Dict[str, Any]:
        """返回 {want_speak: bool, urgency: 1..5, emotion: str, speech: str, thought: str}。"""

    @abstractmethod
    def decide_action(self, view: Dict[str, Any]) -> ActionSubmission:
        """决定本轮暗置 0~1 张牌 + 可选额外明打 1 张 5 号牌。"""

    @abstractmethod
    def decide_saboteur_reveal(self, view: Dict[str, Any]) -> Tuple[bool, str, str, str]:
        """行动干扰者在轻度突发事件决定是否公示身份 -> (do_reveal, thought, emotion, speech)。"""

    @abstractmethod
    def decide_card_target(
        self,
        view: Dict[str, Any],
        card_type: CardType,
        valid_targets: List[int],
    ) -> Tuple[int, str, str]:
        """为 1/3/5 号牌选择目标 -> (target_seat, thought, emotion)。"""

    @abstractmethod
    def speak_solo(self, view: Dict[str, Any]) -> Tuple[str, str, str]:
        """单独发言 -> (emotion, speech, thought)。"""

    @abstractmethod
    def decide_vote(
        self,
        view: Dict[str, Any],
        eligible_targets: List[int],
        must_vote: bool,
    ) -> Tuple[Optional[int], str, str]:
        """决定放逐投票 -> (target_seat_or_None, thought, emotion)。"""
