"""演播室「主持人（Host）」模块：积极推动游玩进程、维护发言秩序、串场引导观众视角。"""
from __future__ import annotations

import json
from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional, Tuple

from agents.glm_agent import GLMTelemetry, call_glm_json, resolve_base_url
from engine.models import GameState


def _public_host_context(state: GameState) -> Dict[str, Any]:
    """给主持人的公开场上上下文（主持人只讲公开信息，绝不剧透未公布的未来事件与底牌）。"""
    alive = state.alive_seats()
    rem = state.remaining_event_counts(include_current=not state.current_round_revealed)
    recent = [
        {
            "round": b.round_num,
            "kind": b.kind,
            "speaker": f"{b.speaker_seat}号玩家" if b.speaker_seat else "主持人",
            "text": b.payload.get("masked_public_text", b.public_text) if b.private_to_seats else b.public_text,
        }
        for b in state.beats[-8:]
    ]
    return {
        "round_num": state.round_num,
        "total_rounds": 8,
        "phase": state.phase.label_zh,
        "alive_seats": alive,
        "alive_count": len(alive),
        "remaining_event_counts": rem,
        "players_hp": {f"{s}号": state.players[s].hp for s in alive},
        "recent_events": recent,
    }


class BaseHostAgent(ABC):
    """主持人控场接口，统一返回 (emotion, speech, highlight_or_None)。"""

    @abstractmethod
    def open_pre_mic(self, state: GameState) -> Tuple[str, str, Optional[str]]:
        """宣布本轮开始与行动前公麦开启。"""

    @abstractmethod
    def moderate_mic_mid(self, state: GameState, stage: str, speakers: List[int]) -> Tuple[str, str, Optional[str]]:
        """公麦中途维持秩序、总结焦点并提醒剩余抢麦时间。"""

    @abstractmethod
    def close_mic_and_advance(self, state: GameState, stage: str) -> Tuple[str, str, Optional[str]]:
        """果断收麦维持秩序，推动进入下一阶段（暗置行动牌 / 投票淘汰）。"""

    @abstractmethod
    def open_solo_speech(self, state: GameState, order: List[int]) -> Tuple[str, str, Optional[str]]:
        """宣布单独发言开始并明确点名顺位，维持发言纪律。"""

    @abstractmethod
    def open_post_mic(self, state: GameState, eligible_voters: List[int], boost_seats: List[int]) -> Tuple[str, str, Optional[str]]:
        """突发轮单独发言完毕，开启投票前公麦并公布有票名单。"""

    @abstractmethod
    def call_voting(self, state: GameState, eligible_voters: List[int], boost_seats: List[int]) -> Tuple[str, str, Optional[str]]:
        """正式催票并重申 4 号 1.5 票与平票规则。"""


class MockHostAgent(BaseHostAgent):
    """节奏利落、秩序感强的离线专业脑综主持人。"""

    def open_pre_mic(self, state: GameState) -> Tuple[str, str, Optional[str]]:
        r = state.round_num
        alive_n = len(state.alive_seats())
        rem = state.remaining_event_counts(include_current=True)
        emerg_n = rem["mild"] + rem["moderate"] + rem["severe"]
        if r == 1:
            return (
                "沉稳开场",
                f"欢迎来到《未知探险》！8 名玩家已随机落座并抽取 4 张初始行动牌。现在正式进入第 1 轮【行动前公麦】，各位可以试探局势、交流出牌意向，请举手依次发言、注意秩序。",
                "第 1 轮开局 · 行动前公麦开启",
            )
        return (
            "利落串场",
            f"现在进入第 {r} / 8 轮，场上剩余 {alive_n} 名存活玩家，未揭晓任务还剩安全 {rem['safe']} 次、突发事件 {emerg_n} 次。下面开启【行动前公麦】，请大家讨论本轮出牌思路，注意控制节奏。",
            f"第 {r} 轮开始 · 存活 {alive_n} 人",
        )

    def moderate_mic_mid(self, state: GameState, stage: str, speakers: List[int]) -> Tuple[str, str, Optional[str]]:
        who = "、".join(f"{s}号" for s in speakers[-2:]) if speakers else "几位玩家"
        if stage == "pre_mic":
            plan_note = ""
            if state.round_plans:
                plans = "；".join(f"{x['seat']}号提议「{x['proposal']}」" for x in state.round_plans[-2:])
                plan_note = f"目前台面上已有出牌计划提案：{plans}。"
            return (
                "控场提醒",
                f"好，请保持场面秩序。刚才 {who} 的表态已经明确。{plan_note}行动前公麦时间过半，赞成还是反对这套思路、或者有其他判断的玩家请抓紧举手。",
                "计划提案汇总" if state.round_plans else None,
            )
        return (
            "维持秩序",
            f"各位先停一下，不要同时插话。刚才 {who} 已经抛出了核心质疑，投票前公麦仅剩最后发言机会，请直奔主题、给有投票权的玩家明确理由。",
            None,
        )

    def close_mic_and_advance(self, state: GameState, stage: str) -> Tuple[str, str, Optional[str]]:
        if stage == "pre_mic":
            return (
                "果断切场",
                f"时间到！第 {state.round_num} 轮行动前公麦结束，请全场立刻安静。现在进入【私密行动决策】阶段——每人可暗置 0～1 张行动牌，持有 5 号强杀牌的玩家可选择额外直接明打 1 张，请落子。",
                f"第 {state.round_num} 轮 · 进入暗置行动牌",
            )
        return (
            "收麦催票",
            f"投票前公麦到此结束，请停止讨论！现在进入第 {state.round_num} 轮【放逐投票】阶段，请全场保持安静。",
            None,
        )

    def open_solo_speech(self, state: GameState, order: List[int]) -> Tuple[str, str, Optional[str]]:
        order_str = " → ".join(f"{s}号" for s in order)
        first = order[0] if order else 1
        ev = state.current_event()
        tip = "本轮为突发事件，发言结束后将进入投票前公麦与放逐投票。" if ev.is_emergency else "本轮为安全任务，单独发言结束后直接进入下一轮。"
        return (
            "点名主持",
            f"本轮结算完毕，下面进入【全员单独发言】环节。发言顺位为：{order_str}。请其余玩家保持安静、不得插话。先请 {first}号玩家 发言！{tip}",
            f"单独发言开始 · 首位 {first}号玩家",
        )

    def open_post_mic(
        self,
        state: GameState,
        eligible_voters: List[int],
        boost_seats: List[int],
    ) -> Tuple[str, str, Optional[str]]:
        voters_str = "、".join(f"{s}号" for s in eligible_voters) if eligible_voters else "无"
        boost_note = (
            f"（其中 {'、'.join(f'{s}号' for s in boost_seats)} 持有 4 号牌，为 1.5 票且不可弃票）"
            if boost_seats
            else ""
        )
        return (
            "引导辩论",
            f"全员单独发言完毕！现在进入【投票前公麦自由辩论】。提醒大家：本轮有投票权的玩家为 {voters_str}{boost_note}。请有序抢麦对线，帮大家锁定放逐目标。",
            f"投票前公麦 · {len(eligible_voters)} 人持投票权",
        )

    def call_voting(
        self,
        state: GameState,
        eligible_voters: List[int],
        boost_seats: List[int],
    ) -> Tuple[str, str, Optional[str]]:
        if not eligible_voters:
            return (
                "宣判跳过",
                "本轮突发事件无存活的出牌玩家，因此无人拥有投票权，直接跳过放逐投票环节。",
                None,
            )
        voters_str = "、".join(f"{s}号" for s in eligible_voters)
        boost_str = (
            f" 特别提醒：{'、'.join(f'{s}号' for s in boost_seats)} 本轮为 1.5 票且不可弃票。"
            if boost_seats
            else ""
        )
        return (
            "正式唱票",
            f"现在请有投票权的 {voters_str} 同步提交放逐投票！{boost_str}得票严格最高者出局且不公开身份，平票则无人出局，请落票。",
            f"第 {state.round_num} 轮放逐投票开始",
        )


class GLMHostAgent(BaseHostAgent):
    """接入 GLM 大模型的演播室专业主持人（自动控场、点评节奏、绝不剧透底牌）。"""

    HOST_SYSTEM_PROMPT = (
        "你是推理综艺节目《未知探险》的现场主持人（像齐思钧、何炅那样松弛机敏、口语自然又很有控场力）。\n"
        "你的职责与说话风格：\n"
        "1. 用真人现场说话的口吻推进每轮 6 个阶段，自然接一下桌上的气氛，让观众随时听懂接下来要干嘛。\n"
        "2. 维护牌桌秩序，提醒别抢话、点名发言顺位、清晰报出有投票权的玩家和 1.5 票规则。\n"
        "3. 严格只依据公开信息主持，绝不泄露未公布的底牌或隐藏身份。\n"
        "4. 说话要自然接地气，禁用破折号（——）、冒号列表（如“安全4、轻度2”）和播音说明书腔！用大白话念出来（例如“现在还剩四次安全、四次突发”），长度控制在 30~75 字。\n"
        '5. 严格只输出 JSON：{"emotion": "2-5字主持状态词", "speech": "自然口语主持词"}'
    )

    def __init__(
        self,
        api_key: str,
        model: str = "glm-4.7",
        endpoint_mode: str = "coding",
        custom_base_url: Optional[str] = None,
        telemetry: Optional[GLMTelemetry] = None,
    ) -> None:
        self.api_key = api_key
        self.model = model
        self.base_url = resolve_base_url(endpoint_mode, custom_base_url)
        self.telemetry = telemetry
        self.fallback = MockHostAgent()

    def _ask_host(
        self,
        state: GameState,
        instruction: str,
        default_tuple: Tuple[str, str, Optional[str]],
    ) -> Tuple[str, str, Optional[str]]:
        ctx = _public_host_context(state)
        res, _err = call_glm_json(
            base_url=self.base_url,
            api_key=self.api_key,
            model=self.model,
            messages=[
                {"role": "system", "content": self.HOST_SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": f"【当前公开场上信息】\n{json.dumps(ctx, ensure_ascii=False)}\n\n【本步主持任务】\n{instruction}",
                },
            ],
            temperature=0.62,
            max_tokens=280,
            timeout=35,
            fast_mode=True,
            validator=lambda d: (bool(str(d.get("speech", "")).strip()), "speech 不能为空"),
            max_retries=1,
            telemetry=self.telemetry,
        )
        if res is None:
            return default_tuple
        return (
            str(res.get("emotion") or default_tuple[0])[:10],
            str(res.get("speech") or default_tuple[1]).strip(),
            default_tuple[2],
        )

    def open_pre_mic(self, state: GameState) -> Tuple[str, str, Optional[str]]:
        fb = self.fallback.open_pre_mic(state)
        return self._ask_host(
            state,
            f"现在开启第 {state.round_num} / 8 轮【行动前公麦自由讨论】，请报出当前存活人数与剩余事件池，引导大家讨论出牌意向并保持发言秩序。",
            fb,
        )

    def moderate_mic_mid(self, state: GameState, stage: str, speakers: List[int]) -> Tuple[str, str, Optional[str]]:
        fb = self.fallback.moderate_mic_mid(state, stage, speakers)
        stage_zh = "行动前公麦" if stage == "pre_mic" else "投票前公麦"
        plan_hint = ""
        if stage == "pre_mic" and state.round_plans:
            plans = "；".join(f"{x['seat']}号提议「{x['proposal']}」" for x in state.round_plans[-3:])
            plan_hint = f"台面上已出现集体出牌计划提案：{plans}，请顺带汇总这些提案并提醒大家表态是否跟进。"
        return self._ask_host(
            state,
            f"当前处于【{stage_zh}】中段，刚才发言的有 {speakers} 号玩家。{plan_hint}请插话维持场面秩序、简短提炼交锋点并提醒大家抓紧最后抢麦时间。",
            fb,
        )

    def close_mic_and_advance(self, state: GameState, stage: str) -> Tuple[str, str, Optional[str]]:
        fb = self.fallback.close_mic_and_advance(state, stage)
        next_step = "私密暗置行动牌（可额外明打1张5号牌）" if stage == "pre_mic" else "放逐投票"
        return self._ask_host(
            state,
            f"请果断叫停公麦讨论、维持安静秩序，正式推进到下一阶段：{next_step}。",
            fb,
        )

    def open_solo_speech(self, state: GameState, order: List[int]) -> Tuple[str, str, Optional[str]]:
        fb = self.fallback.open_solo_speech(state, order)
        order_str = "→".join(f"{s}号" for s in order)
        return self._ask_host(
            state,
            f"本轮结算刚完成，请正式开启【全员单独发言】，明确宣布顺位（{order_str}），强调其余人不得插话，并点名首位 {order[0]}号玩家发言。",
            fb,
        )

    def open_post_mic(
        self,
        state: GameState,
        eligible_voters: List[int],
        boost_seats: List[int],
    ) -> Tuple[str, str, Optional[str]]:
        fb = self.fallback.open_post_mic(state, eligible_voters, boost_seats)
        return self._ask_host(
            state,
            f"全员单独发言已结束，请开启【投票前公麦自由辩论】，明确念出有投票权席位 {eligible_voters}（4号1.5票不可弃票席位：{boost_seats or '无'}），引导有序辩论。",
            fb,
        )

    def call_voting(
        self,
        state: GameState,
        eligible_voters: List[int],
        boost_seats: List[int],
    ) -> Tuple[str, str, Optional[str]]:
        fb = self.fallback.call_voting(state, eligible_voters, boost_seats)
        if not eligible_voters:
            return fb
        return self._ask_host(
            state,
            f"请宣布正式进入【放逐投票】，点名有票玩家 {eligible_voters} 落票（其中 {boost_seats or '无'} 为 1.5 票不可弃票），重申平票无人出局。",
            fb,
        )
