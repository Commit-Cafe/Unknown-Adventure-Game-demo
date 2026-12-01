"""《未知探险》核心数据模型与枚举定义（兼顾裁判真值状态与导演分镜元数据）。"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional


class Role(str, Enum):
    EXPLORER = "explorer"                  # 探险者
    LINGUISTIC_SABOTEUR = "linguistic"     # 语言干扰者（无硬技能，靠语言控场）
    ACTION_SABOTEUR = "action"             # 行动干扰者（轻度突发可公示身份使扣血变为2）

    @property
    def camp(self) -> str:
        return "explorer" if self == Role.EXPLORER else "saboteur"

    @property
    def label_zh(self) -> str:
        return {
            Role.EXPLORER: "探险者",
            Role.LINGUISTIC_SABOTEUR: "语言干扰者",
            Role.ACTION_SABOTEUR: "行动干扰者",
        }[self]


class EventType(str, Enum):
    SAFE = "safe"              # 安全任务（×4）
    MILD = "mild"              # 轻度突发事件（×2）
    MODERATE = "moderate"      # 中度突发事件（×1）
    SEVERE = "severe"          # 重度突发事件（×1）

    @property
    def is_emergency(self) -> bool:
        return self != EventType.SAFE

    @property
    def label_zh(self) -> str:
        return {
            EventType.SAFE: "安全任务",
            EventType.MILD: "轻度突发事件",
            EventType.MODERATE: "中度突发事件",
            EventType.SEVERE: "重度突发事件",
        }[self]


class CardType(int, Enum):
    INSPECT = 1       # 1号：突发时暗查任一学员身份
    RISK_DRAW = 2     # 2号：突发时自扣1血；安全时抽2张
    NEIGHBOR_HIT = 3  # 3号：突发时扣存活相邻1血，并抽2张
    VOTE_BOOST = 4    # 4号：突发时抽1张，投票+0.5票且不可弃票
    SNIPE = 5         # 5号：突发时扣任一学员1血（不可被6号抵消）；行动阶段可额外直接明打1张
    SHIELD = 6        # 6号：须提前暗置，全额抵消除5号与中度突发外造成的体力扣除

    @property
    def name_zh(self) -> str:
        return {
            CardType.INSPECT: "1号·暗查牌",
            CardType.RISK_DRAW: "2号·险抽牌",
            CardType.NEIGHBOR_HIT: "3号·邻击牌",
            CardType.VOTE_BOOST: "4号·权票牌",
            CardType.SNIPE: "5号·强杀牌",
            CardType.SHIELD: "6号·防护牌",
        }[self]

    @property
    def short_desc(self) -> str:
        return {
            CardType.INSPECT: "突发时暗查任一存活玩家身份",
            CardType.RISK_DRAW: "安全抽2张；突发自扣1点体力",
            CardType.NEIGHBOR_HIT: "突发时扣相邻存活玩家1血并抽2张",
            CardType.VOTE_BOOST: "突发时抽1张，投票+0.5票且不可弃票",
            CardType.SNIPE: "突发时扣任一玩家1血(无视6号)；可额外明打1张",
            CardType.SHIELD: "提前暗置，免疫本轮除5号/中度外的全部扣血",
        }[self]


class Phase(str, Enum):
    PRE_OPEN_MIC = "pre_open_mic"        # 行动前公麦自由讨论
    ACTION_SELECT = "action_select"      # 私密暗置 + 可选额外明打5号牌
    REVEAL_RESOLVE = "reveal_resolve"    # 公布任务、翻牌、行动干扰者公示、结算牌效与扣血
    SOLO_SPEECH = "solo_speech"          # 全员按序单独发言
    POST_OPEN_MIC = "post_open_mic"      # 投票前公麦讨论（仅突发事件）
    VOTING = "voting"                    # 投票淘汰（仅突发事件）
    GAME_OVER = "game_over"              # 对局结束

    @property
    def label_zh(self) -> str:
        return {
            Phase.PRE_OPEN_MIC: "行动前公麦",
            Phase.ACTION_SELECT: "暗置行动牌",
            Phase.REVEAL_RESOLVE: "公布与结算",
            Phase.SOLO_SPEECH: "全员单独发言",
            Phase.POST_OPEN_MIC: "投票前公麦",
            Phase.VOTING: "投票淘汰",
            Phase.GAME_OVER: "终局结算",
        }[self]


@dataclass
class Persona:
    """高能玩家人设与视觉形象定义。"""
    id: str
    codename: str          # 如「精密算师」
    archetype: str         # 风格标签
    accent_color: str      # 主题色（用于头像与牌桌光环）
    avatar_motif: str      # 前端定制 SVG 形象代号
    style_guide: str       # 给 LLM 的高能性格与台词指导
    sample_emotions: List[str] = field(default_factory=list)
    # 离线高能机器人的策略偏好权重
    aggression: float = 0.5   # 进攻/带票倾向
    risk_appetite: float = 0.5  # 赌2号/激进出牌倾向
    caution: float = 0.5      # 优先保命/暗置6号倾向

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "codename": self.codename,
            "archetype": self.archetype,
            "accent_color": self.accent_color,
            "avatar_motif": self.avatar_motif,
            "sample_emotions": list(self.sample_emotions),
        }


@dataclass
class InspectionNote:
    """1号牌私密查验记录（仅出牌者本人与上帝视角可见）。"""
    round_num: int
    target_seat: int
    target_role: Role
    target_camp: str

    def to_dict(self) -> Dict[str, Any]:
        return {
            "round": self.round_num,
            "target_seat": self.target_seat,
            "target_role": self.target_role.value,
            "target_role_zh": self.target_role.label_zh,
            "target_camp": self.target_camp,
            "target_camp_zh": "探险者" if self.target_camp == "explorer" else "干扰者",
        }


@dataclass
class PlayerState:
    seat: int                                # 1..8，后续全程称「{seat}号玩家」
    role: Role
    persona: Persona
    hp: int = 5
    max_hp: int = 5
    alive: bool = True
    eliminated_round: Optional[int] = None
    eliminated_reason: Optional[str] = None  # "hp_zero" | "voted_out"
    hand: List[CardType] = field(default_factory=list)
    public_revealed_role: bool = False       # 仅行动干扰者发动技能公示身份时变为 True
    inspections: List[InspectionNote] = field(default_factory=list)
    last_emotion: str = "平静观察"

    # 当前回合瞬时状态（每轮重置）
    round_hidden_card: Optional[CardType] = None
    round_extra_card5: bool = False
    round_used_any_card: bool = False
    round_has_vote_boost: bool = False
    round_shield_active: bool = False

    @property
    def name(self) -> str:
        return f"{self.seat}号玩家"

    def to_public_dict(self) -> Dict[str, Any]:
        return {
            "seat": self.seat,
            "name": self.name,
            "persona": self.persona.to_dict(),
            "hp": self.hp,
            "max_hp": self.max_hp,
            "alive": self.alive,
            "eliminated_round": self.eliminated_round,
            "eliminated_reason": self.eliminated_reason,
            "hand_count": len(self.hand),
            "public_revealed_role": self.public_revealed_role,
            "visible_role": self.role.value if self.public_revealed_role else None,
            "visible_role_zh": self.role.label_zh if self.public_revealed_role else "未知",
            "last_emotion": self.last_emotion,
            "round_used_any_card": self.round_used_any_card,
            "round_has_vote_boost": self.round_has_vote_boost,
            "round_shield_active": self.round_shield_active,
        }

    def to_god_dict(self) -> Dict[str, Any]:
        d = self.to_public_dict()
        d.update({
            "role": self.role.value,
            "role_zh": self.role.label_zh,
            "camp": self.role.camp,
            "hand": [int(c) for c in self.hand],
            "hand_names": [c.name_zh for c in self.hand],
            "inspections": [n.to_dict() for n in self.inspections],
            "round_hidden_card": int(self.round_hidden_card) if self.round_hidden_card else None,
            "round_extra_card5": self.round_extra_card5,
        })
        return d


@dataclass
class ActionSubmission:
    """一名玩家在阶段1提交的行动决策。"""
    seat: int
    hidden_card: Optional[CardType] = None     # 暗置 0~1 张
    extra_card5: bool = False                  # 是否额外明打 1 张 5 号牌
    thought: str = ""
    emotion: str = "沉思落子"


@dataclass
class StoryBeat:
    """
    统一事件/发言/导演分镜记录（既驱动前端实时渲染，也可直接导出视频分镜剧本）。
    """
    beat_id: int
    round_num: int
    phase: str
    kind: str  # system | pre_mic | action_submit | reveal | skill | resolve | solo_speech | post_mic | vote | elimination | game_over
    title: str
    public_text: str
    speaker_seat: Optional[int] = None
    emotion: Optional[str] = None
    thought: Optional[str] = None              # 仅上帝视角可见的内心博弈 OS
    # 导演机位与视觉特效指令
    camera: str = "wide"                       # wide | closeup | dual | event_reveal | vote_board | confessional
    focus_seats: List[int] = field(default_factory=list)
    links: List[Dict[str, Any]] = field(default_factory=list)  # [{from, to, kind: attack|inspect|vote|shield, label}]
    highlight: Optional[str] = None            # 综艺花字/高光标签，如「🔥 行动干扰者亮身份！」
    sfx_cue: Optional[str] = None              # 视频后期推荐音效提示
    private_to_seats: Optional[List[int]] = None  # 若非 None，仅指定席位和上帝视角可见（如1号暗查结果）
    payload: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self, god_view: bool = True) -> Dict[str, Any]:
        if not god_view and self.private_to_seats is not None:
            # 探险者观战视角屏蔽私密查验内容，保留脱敏提示
            return {
                "beat_id": self.beat_id,
                "round": self.round_num,
                "phase": self.phase,
                "kind": self.kind,
                "title": self.title,
                "public_text": self.payload.get("masked_public_text", "（暗中查验已完成，结果仅出牌者本人知晓）"),
                "speaker_seat": self.speaker_seat,
                "emotion": self.emotion,
                "thought": None,
                "camera": self.camera,
                "focus_seats": list(self.focus_seats),
                "links": [
                    {**lnk, "label": lnk.get("masked_label", lnk.get("label", ""))}
                    for lnk in self.links
                ],
                "highlight": self.highlight,
                "sfx_cue": self.sfx_cue,
                "is_private": True,
                "payload": {},
            }
        return {
            "beat_id": self.beat_id,
            "round": self.round_num,
            "phase": self.phase,
            "kind": self.kind,
            "title": self.title,
            "public_text": self.public_text,
            "speaker_seat": self.speaker_seat,
            "emotion": self.emotion,
            "thought": self.thought if god_view else None,
            "camera": self.camera,
            "focus_seats": list(self.focus_seats),
            "links": list(self.links),
            "highlight": self.highlight,
            "sfx_cue": self.sfx_cue,
            "is_private": self.private_to_seats is not None,
            "payload": self.payload if god_view else self.payload.get("public_payload", {}),
        }


@dataclass
class RoundSummary:
    round_num: int
    event: EventType
    action_saboteur_revealed: bool = False
    played_cards: Dict[int, List[int]] = field(default_factory=dict)  # seat -> [card_ids]
    hp_deltas: Dict[int, int] = field(default_factory=dict)
    eliminated_by_hp: List[int] = field(default_factory=list)
    votes: Dict[int, Optional[int]] = field(default_factory=dict)     # voter -> target(None=弃票)
    vote_weights: Dict[int, float] = field(default_factory=dict)
    vote_tally: Dict[int, float] = field(default_factory=dict)
    eliminated_by_vote: Optional[int] = None
    vote_was_tie: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "round": self.round_num,
            "event": self.event.value,
            "event_zh": self.event.label_zh,
            "action_saboteur_revealed": self.action_saboteur_revealed,
            "played_cards": {str(k): v for k, v in self.played_cards.items()},
            "hp_deltas": {str(k): v for k, v in self.hp_deltas.items()},
            "eliminated_by_hp": list(self.eliminated_by_hp),
            "votes": {str(k): v for k, v in self.votes.items()},
            "vote_weights": {str(k): v for k, v in self.vote_weights.items()},
            "vote_tally": {str(k): v for k, v in self.vote_tally.items()},
            "eliminated_by_vote": self.eliminated_by_vote,
            "vote_was_tie": self.vote_was_tie,
        }


@dataclass
class GameState:
    game_id: str
    seed: int
    players: Dict[int, PlayerState]               # seat (1..8) -> PlayerState
    event_deck: List[EventType]                   # 长度 8，索引 round-1
    action_deck: List[CardType] = field(default_factory=list)
    discard_pile: List[CardType] = field(default_factory=list)
    round_num: int = 1
    phase: Phase = Phase.PRE_OPEN_MIC
    action_saboteur_skill_used: bool = False
    winner: Optional[str] = None                  # "explorer" | "saboteur"
    win_reason: str = ""
    beats: List[StoryBeat] = field(default_factory=list)
    round_summaries: List[RoundSummary] = field(default_factory=list)
    # 供前端当前镜头渲染使用
    current_round_revealed: bool = False
    current_round_event_shown: Optional[EventType] = None
    current_round_submissions: Dict[int, ActionSubmission] = field(default_factory=dict)
    round_plans: List[Dict[str, Any]] = field(default_factory=list)  # 本轮行动前公麦的集体计划提案 [{seat, proposal}]

    def alive_seats(self) -> List[int]:
        return [s for s in range(1, 9) if self.players[s].alive]

    def living_neighbors(self, seat: int) -> List[int]:
        """按存活玩家环状顺延计算相邻席位（最多2人，剩余2人时1人，剩余1人时0人）。"""
        alive = self.alive_seats()
        if seat not in alive or len(alive) <= 1:
            return []
        idx = alive.index(seat)
        left = alive[(idx - 1) % len(alive)]
        right = alive[(idx + 1) % len(alive)]
        if left == right:
            return [left]
        return [left, right]

    def current_event(self) -> EventType:
        return self.event_deck[self.round_num - 1]

    def remaining_event_counts(self, include_current: bool = True) -> Dict[str, int]:
        start = self.round_num - 1 if include_current else self.round_num
        counts = {e.value: 0 for e in EventType}
        for ev in self.event_deck[start:]:
            counts[ev.value] += 1
        return counts

    def next_beat_id(self) -> int:
        return len(self.beats) + 1
