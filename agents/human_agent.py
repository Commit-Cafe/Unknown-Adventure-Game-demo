"""真人玩家 Agent（实现与 AI 相同的 BasePlayerAgent 接口，无缝接入 1~8 人真人/AI 混排对局）。"""
from __future__ import annotations

import threading
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Tuple

from agents.base import BasePlayerAgent
from engine.models import ActionSubmission, CardType


@dataclass
class PendingHumanPrompt:
    prompt_id: str
    seat: int
    kind: str  # open_mic | action | saboteur_reveal | card_target | solo_speech | vote
    title: str
    description: str
    options: Dict[str, Any] = field(default_factory=dict)
    event: threading.Event = field(default_factory=threading.Event, repr=False)
    response: Optional[Dict[str, Any]] = None
    cancelled: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "prompt_id": self.prompt_id,
            "seat": self.seat,
            "kind": self.kind,
            "title": self.title,
            "description": self.description,
            "options": self.options,
        }


class HumanInputHub:
    """管理所有真人席位的待办交互请求（线程安全，支持 8 名真人并发暗置与投票）。"""

    def __init__(self, on_change: Optional[Callable[[], None]] = None) -> None:
        self._lock = threading.RLock()
        self._pending: Dict[int, PendingHumanPrompt] = {}  # seat -> PendingHumanPrompt
        self._on_change = on_change

    def request_input(
        self,
        seat: int,
        kind: str,
        title: str,
        description: str,
        options: Dict[str, Any],
        timeout: float = 300.0,
    ) -> Optional[Dict[str, Any]]:
        prompt = PendingHumanPrompt(
            prompt_id=f"hp_{uuid.uuid4().hex[:8]}",
            seat=seat,
            kind=kind,
            title=title,
            description=description,
            options=options,
        )
        with self._lock:
            self._pending[seat] = prompt
        if self._on_change:
            self._on_change()

        signaled = prompt.event.wait(timeout=timeout)
        with self._lock:
            if self._pending.get(seat) is prompt:
                del self._pending[seat]
        if self._on_change:
            self._on_change()
        if not signaled or prompt.cancelled:
            return None
        return prompt.response

    def submit(self, seat: int, prompt_id: str, payload: Dict[str, Any]) -> Tuple[bool, str]:
        with self._lock:
            prompt = self._pending.get(seat)
            if prompt is None:
                return False, "当前没有等待该席位的操作"
            if prompt_id and prompt.prompt_id != prompt_id:
                return False, "操作已过期，请刷新页面"
            prompt.response = payload
            prompt.event.set()
            return True, "ok"

    def get_prompt_for_seat(self, seat: int) -> Optional[Dict[str, Any]]:
        with self._lock:
            p = self._pending.get(seat)
            return p.to_dict() if p else None

    def list_waiting_seats(self) -> List[Dict[str, Any]]:
        with self._lock:
            return [p.to_dict() for p in self._pending.values()]

    def cancel_all(self) -> None:
        with self._lock:
            for p in list(self._pending.values()):
                p.cancelled = True
                p.event.set()
            self._pending.clear()
        if self._on_change:
            self._on_change()


class HumanPlayerAgent(BasePlayerAgent):
    """由真实人类通过 /play 操作端驱动的玩家 Agent。"""

    def __init__(self, seat: int, nickname: str, hub: HumanInputHub, timeout: float = 300.0) -> None:
        super().__init__(seat)
        self.nickname = nickname
        self.hub = hub
        self.timeout = timeout

    def decide_open_mic(
        self,
        view: Dict[str, Any],
        stage: str,
        speeches_so_far: int,
    ) -> Dict[str, Any]:
        stage_zh = "行动前公麦" if stage == "pre_mic" else "投票前公麦"
        resp = self.hub.request_input(
            seat=self.seat,
            kind="open_mic",
            title=f"第 {view['round_num']} 轮 · {stage_zh}抢麦",
            description="决定是否举手发言（可选择沉默跳过；行动前公麦可顺便提出集体计划）。",
            options={
                "stage": stage,
                "speeches_so_far": speeches_so_far,
                "allow_plan": stage == "pre_mic",
            },
            timeout=self.timeout,
        )
        if not resp or not resp.get("want_speak"):
            return {"want_speak": False, "urgency": 1, "emotion": "沉默观察", "speech": "", "thought": "本步选择沉默过麦", "plan_proposal": ""}
        return {
            "want_speak": True,
            "urgency": int(resp.get("urgency", 4)),
            "emotion": str(resp.get("emotion") or "认真表态")[:12],
            "speech": str(resp.get("speech") or "").strip() or "我先观察一下大家的反应。",
            "thought": str(resp.get("thought") or "（真人玩家私密想法）").strip(),
            "plan_proposal": str(resp.get("plan_proposal") or "").strip()[:40],
        }

    def decide_action(self, view: Dict[str, Any]) -> ActionSubmission:
        hand = list(view["self"]["hand"])
        resp = self.hub.request_input(
            seat=self.seat,
            kind="action",
            title=f"第 {view['round_num']} 轮 · 私密暗置行动牌",
            description="选择 0~1 张手牌暗置；若手牌含 5 号强杀牌，还可额外勾选直接明打 1 张 5 号牌。",
            options={
                "hand": hand,
                "hand_detail": view["self"]["hand_detail"],
                "can_extra_card5": 5 in hand,
                "card5_count": hand.count(5),
            },
            timeout=self.timeout,
        )
        if not resp:
            return ActionSubmission(seat=self.seat, hidden_card=None, extra_card5=False, thought="超时空过", emotion="沉默")

        hc_raw = resp.get("hidden_card")
        hc = CardType(int(hc_raw)) if hc_raw is not None and str(hc_raw).strip() != "" else None
        ex5 = bool(resp.get("extra_card5", False))
        # 安全兜底校验：避免前端传非法双5
        temp = list(hand)
        if hc is not None:
            if int(hc) in temp:
                temp.remove(int(hc))
            else:
                hc = None
        if ex5 and 5 not in temp:
            ex5 = False

        return ActionSubmission(
            seat=self.seat,
            hidden_card=hc,
            extra_card5=ex5,
            thought=str(resp.get("thought") or "（真人玩家战术落子）").strip(),
            emotion=str(resp.get("emotion") or "沉思落子")[:12],
        )

    def decide_saboteur_reveal(self, view: Dict[str, Any]) -> Tuple[bool, str, str, str]:
        resp = self.hub.request_input(
            seat=self.seat,
            kind="saboteur_reveal",
            title="行动干扰者技能窗口 · 轻度突发事件",
            description="你可以选择现在公示【行动干扰者】身份，使本轮全员扣血由 1 点升级为 2 点；或继续潜伏。",
            options={},
            timeout=self.timeout,
        )
        if not resp or not resp.get("reveal"):
            return False, "选择继续潜伏", "不动声色", ""
        return (
            True,
            str(resp.get("thought") or "果断公示加伤").strip(),
            str(resp.get("emotion") or "冷笑摊牌")[:12],
            str(resp.get("speech") or "不装了，这轮扣两点体力吧！").strip(),
        )

    def decide_card_target(
        self,
        view: Dict[str, Any],
        card_type: CardType,
        valid_targets: List[int],
    ) -> Tuple[int, str, str]:
        resp = self.hub.request_input(
            seat=self.seat,
            kind="card_target",
            title=f"选择【{card_type.name_zh}】的目标",
            description=f"效果：{card_type.short_desc}。请从合法席位中选择 1 名玩家。",
            options={
                "card_type": int(card_type),
                "card_name": card_type.name_zh,
                "valid_targets": list(valid_targets),
            },
            timeout=self.timeout,
        )
        if resp and resp.get("target_seat") is not None:
            try:
                t = int(resp["target_seat"])
                if t in valid_targets:
                    return t, str(resp.get("thought") or f"选择目标 {t}号"), str(resp.get("emotion") or "果断出手")[:12]
            except Exception:
                pass
        return valid_targets[0], "默认目标", "果断出手"

    def speak_solo(self, view: Dict[str, Any]) -> Tuple[str, str, str]:
        resp = self.hub.request_input(
            seat=self.seat,
            kind="solo_speech",
            title=f"第 {view['round_num']} 轮 · 轮到你单独发言",
            description="现在是你的专属单独发言时间，全场静听。输入你的发言与情绪状态。",
            options={"round": view["round_num"]},
            timeout=self.timeout,
        )
        if not resp:
            return "平静表态", "这轮我先观察一下大家的出牌，暂时过。", "（超时自动过麦）"
        return (
            str(resp.get("emotion") or "冷静表态")[:12],
            str(resp.get("speech") or "").strip() or "我暂时没有更多补充，先听下一位说。",
            str(resp.get("thought") or "（真人玩家内心想法）").strip(),
        )

    def decide_vote(
        self,
        view: Dict[str, Any],
        eligible_targets: List[int],
        must_vote: bool,
    ) -> Tuple[Optional[int], str, str]:
        resp = self.hub.request_input(
            seat=self.seat,
            kind="vote",
            title=f"第 {view['round_num']} 轮 · 放逐投票",
            description=(
                "你本轮使用了 4 号权票牌（1.5票），【不可弃票】！请选择 1 名存活玩家投票。"
                if must_vote
                else "请选择 1 名存活玩家投票放逐，或选择弃票。"
            ),
            options={
                "eligible_targets": list(eligible_targets),
                "must_vote": must_vote,
                "vote_weight": 1.5 if must_vote else 1.0,
            },
            timeout=self.timeout,
        )
        if not resp:
            return (eligible_targets[0] if must_vote and eligible_targets else None), "超时默认投票", "沉默"
        raw = resp.get("target_seat")
        if raw is None or str(raw).strip() == "":
            if must_vote and eligible_targets:
                others = [s for s in eligible_targets if s != self.seat]
                return (others[0] if others else eligible_targets[0]), "4号牌不可弃票", "果断落票"
            return None, str(resp.get("thought") or "选择弃票"), str(resp.get("emotion") or "谨慎弃票")[:12]
        try:
            t = int(raw)
            if t in eligible_targets:
                return t, str(resp.get("thought") or f"投票给 {t}号"), str(resp.get("emotion") or "果断落票")[:12]
        except Exception:
            pass
        return (eligible_targets[0] if must_vote and eligible_targets else None), "默认投票", "沉默"
