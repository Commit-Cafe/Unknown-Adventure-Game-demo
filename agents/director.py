"""AI 对局导演调度器：整合主持人控场、并发玩家决策、实时进度广播与细粒度单拍推进。"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Callable, Dict, List, Optional

from agents.base import BasePlayerAgent, build_player_view
from agents.host_agent import BaseHostAgent, MockHostAgent
from engine.game_engine import UnknownAdventureEngine
from engine.models import ActionSubmission, CardType, Phase, StoryBeat


BeatListener = Callable[[StoryBeat], None]
StatusListener = Callable[[str], None]


class GameDirector:
    """将裁判引擎、主持人与 8 名 AI 玩家串联为观众清晰可见的逐拍导演调度器。"""

    def __init__(
        self,
        engine: UnknownAdventureEngine,
        agents: Dict[int, BasePlayerAgent],
        host: Optional[BaseHostAgent] = None,
        pre_mic_limit: int = 4,
        post_mic_limit: int = 4,
        on_beat: Optional[BeatListener] = None,
        on_status: Optional[StatusListener] = None,
    ) -> None:
        self.engine = engine
        self.agents = agents
        self.host = host or MockHostAgent()
        self.pre_mic_limit = max(1, pre_mic_limit)
        self.post_mic_limit = max(1, post_mic_limit)
        self.on_beat = on_beat
        self.on_status = on_status

        # 阶段内细粒度状态游标（让观众能看到每一步流程推进与主持人控场）
        self._pre_mic_announced = False
        self._post_mic_announced = False
        self._solo_announced = False
        self._vote_called = False
        self._mic_count = 0
        self._mic_mid_moderated = False
        self._mic_speakers_this_stage: List[int] = []
        self._last_mic_speaker: Optional[int] = None
        self._solo_queue: List[int] = []
        self._solo_total = 0
        self._solo_done = 0
        self._emitted_beat_count = len(engine.state.beats)
        self.live_status: str = "就绪 · 点击「下一步」由主持人开启第 1 轮"

    @property
    def is_finished(self) -> bool:
        return self.engine.state.phase == Phase.GAME_OVER

    def _set_status(self, text: str) -> None:
        self.live_status = text
        if self.on_status:
            self.on_status(text)

    def get_progress(self) -> Dict[str, Any]:
        """返回供前端渲染 6 阶段流程推进条与观众预告的实时进度。"""
        st = self.engine.state
        phase = st.phase
        is_safe_revealed = st.current_round_revealed and not st.current_event().is_emergency
        next_hint = self._next_step_hint()
        return {
            "round_num": st.round_num,
            "phase": phase.value,
            "phase_zh": phase.label_zh,
            "live_status": self.live_status,
            "next_hint": next_hint,
            "is_safe_revealed": is_safe_revealed,
            "mic_done": self._mic_count,
            "mic_limit": self.pre_mic_limit if phase == Phase.PRE_OPEN_MIC else self.post_mic_limit,
            "solo_done": self._solo_done,
            "solo_total": self._solo_total or len(st.alive_seats()),
            "solo_next_seat": self._solo_queue[0] if self._solo_queue else None,
        }

    def _next_step_hint(self) -> str:
        st = self.engine.state
        p = st.phase
        if p == Phase.GAME_OVER:
            return "对局已终局，可导出战报或视频分镜"
        if p == Phase.PRE_OPEN_MIC:
            if not self._pre_mic_announced:
                return f"主持人开启第 {st.round_num} 轮行动前公麦"
            if self._mic_count >= self.pre_mic_limit:
                return "主持人收麦并切入暗置行动牌"
            return f"行动前公麦抢麦 ({self._mic_count}/{self.pre_mic_limit})"
        if p == Phase.ACTION_SELECT:
            return f"全员私密暗置行动牌（{len(st.alive_seats())} 名存活玩家）"
        if p == Phase.REVEAL_RESOLVE:
            return f"公布第 {st.round_num} 轮任务并翻牌结算"
        if p == Phase.SOLO_SPEECH:
            if not self._solo_announced:
                return "主持人宣布单独发言顺位"
            if self._solo_queue:
                return f"{self._solo_queue[0]}号玩家单独发言 ({self._solo_done + 1}/{self._solo_total})"
            return "结束单独发言"
        if p == Phase.POST_OPEN_MIC:
            if not self._post_mic_announced:
                return "主持人开启投票前公麦并公布有票名单"
            if self._mic_count >= self.post_mic_limit:
                return "主持人收麦并推进放逐投票"
            return f"投票前公麦辩论 ({self._mic_count}/{self.post_mic_limit})"
        if p == Phase.VOTING:
            if not self._vote_called:
                return "主持人点名有票玩家正式投票"
            return "揭晓放逐票型与淘汰结果"
        return ""

    def _flush_new_beats(self) -> List[StoryBeat]:
        new_beats = self.engine.state.beats[self._emitted_beat_count :]
        self._emitted_beat_count = len(self.engine.state.beats)
        if self.on_beat:
            for b in new_beats:
                self.on_beat(b)
        return new_beats

    def step(self) -> List[StoryBeat]:
        """推进 1 个清晰独立的演出节拍。"""
        state = self.engine.state
        if state.phase == Phase.GAME_OVER:
            self._set_status("对局已结束")
            return []

        if state.phase == Phase.PRE_OPEN_MIC:
            self._step_pre_open_mic()
        elif state.phase == Phase.ACTION_SELECT:
            self._step_action_select()
        elif state.phase == Phase.REVEAL_RESOLVE:
            self._step_reveal_resolve()
        elif state.phase == Phase.SOLO_SPEECH:
            self._step_solo_speech()
        elif state.phase == Phase.POST_OPEN_MIC:
            self._step_post_open_mic()
        elif state.phase == Phase.VOTING:
            self._step_voting()

        if self.is_finished:
            self._set_status("终局揭晓 · 对局完成")
        else:
            self._set_status(f"待推进：{self._next_step_hint()}")
        return self._flush_new_beats()

    def run_to_end(self, max_steps: int = 600) -> List[StoryBeat]:
        """一键跑完整局对局（带安全步数上限防死循环）。"""
        all_new: List[StoryBeat] = []
        steps = 0
        while not self.is_finished and steps < max_steps:
            all_new.extend(self.step())
            steps += 1
        return all_new

    def _reset_round_cursors(self) -> None:
        self._pre_mic_announced = False
        self._post_mic_announced = False
        self._solo_announced = False
        self._vote_called = False
        self._mic_count = 0
        self._mic_mid_moderated = False
        self._mic_speakers_this_stage = []
        self._last_mic_speaker = None
        self._solo_queue = []
        self._solo_total = 0
        self._solo_done = 0

    # ------------------------------------------------------------------
    # 各阶段单拍调度（主持人全程控场引导）
    # ------------------------------------------------------------------
    def _step_pre_open_mic(self) -> None:
        state = self.engine.state
        if not self._pre_mic_announced:
            self._set_status(f"主持人正在开启第 {state.round_num} 轮行动前公麦...")
            emo, speech, hl = self.host.open_pre_mic(state)
            self.engine.record_host(
                title=f"主持人 · 第 {state.round_num} 轮开场",
                speech=speech,
                emotion=emo,
                camera="wide",
                highlight=hl,
                sfx_cue="host_open",
            )
            self._pre_mic_announced = True
            return

        self._step_open_mic_body(stage="pre_mic", limit=self.pre_mic_limit)

    def _step_post_open_mic(self) -> None:
        state = self.engine.state
        if not self._post_mic_announced:
            self._set_status("主持人正在开启投票前公麦并公布有投票权名单...")
            eligible = self.engine.get_eligible_voters()
            boost = [s for s in eligible if state.players[s].round_has_vote_boost]
            emo, speech, hl = self.host.open_post_mic(state, eligible, boost)
            self.engine.record_host(
                title=f"主持人 · 第 {state.round_num} 轮投票前公麦",
                speech=speech,
                emotion=emo,
                camera="wide",
                focus_seats=eligible or state.alive_seats(),
                highlight=hl,
                sfx_cue="host_cue",
            )
            self._post_mic_announced = True
            return

        self._step_open_mic_body(stage="post_mic", limit=self.post_mic_limit)

    def _step_open_mic_body(self, stage: str, limit: int) -> None:
        state = self.engine.state
        alive = state.alive_seats()

        # 公麦达到上限 → 主持人果断收麦并切到下一阶段
        if self._mic_count >= limit or not alive:
            self._host_close_mic(stage)
            return

        # 公麦中段（例如已说完 2 条且上限 >= 4）→ 主持人插话维持秩序、防止跑偏
        if not self._mic_mid_moderated and limit >= 4 and self._mic_count == limit // 2:
            self._set_status("主持人正在维持公麦秩序并梳理交锋焦点...")
            emo, speech, hl = self.host.moderate_mic_mid(state, stage, self._mic_speakers_this_stage)
            self.engine.record_host(
                title="主持人 · 维持公麦秩序",
                speech=speech,
                emotion=emo,
                camera="wide",
                focus_seats=self._mic_speakers_this_stage[-2:] or alive,
                highlight=hl,
                sfx_cue="host_order",
            )
            self._mic_mid_moderated = True
            return

        candidates = [s for s in alive if s != self._last_mic_speaker] or alive
        if len(candidates) > 3:
            candidates = self.engine.rng.sample(candidates, 3)

        stage_label = "行动前公麦" if stage == "pre_mic" else "投票前公麦"
        self._set_status(f"{stage_label}：正在询问 {', '.join(f'{s}号' for s in candidates)} 抢麦意向...")

        bids: List[tuple] = []
        with ThreadPoolExecutor(max_workers=len(candidates)) as pool:
            futs = {
                pool.submit(
                    self.agents[s].decide_open_mic,
                    build_player_view(state, s),
                    stage,
                    self._mic_count,
                ): s
                for s in candidates
            }
            for fut in as_completed(futs):
                seat = futs[fut]
                try:
                    res = fut.result()
                except Exception:
                    continue
                if res.get("want_speak") and res.get("speech"):
                    bids.append((int(res.get("urgency", 3)), self.engine.rng.random(), seat, res))

        if not bids:
            self._host_close_mic(stage)
            return

        bids.sort(key=lambda x: (x[0], x[1]), reverse=True)
        _, _, winner_seat, winner_res = bids[0]
        self._mic_count += 1
        self._last_mic_speaker = winner_seat
        self._mic_speakers_this_stage.append(winner_seat)
        plan_prop = str(winner_res.get("plan_proposal") or "").strip()
        hl = None
        if stage == "pre_mic" and plan_prop:
            state.round_plans.append({"seat": winner_seat, "proposal": plan_prop})
            hl = f"{winner_seat}号提案：{plan_prop}"
        self.engine.record_speech(
            seat=winner_seat,
            kind=stage,
            emotion=winner_res.get("emotion", "插话表态"),
            speech=winner_res["speech"],
            thought=winner_res.get("thought", ""),
            camera="closeup",
            highlight=hl,
        )

    def _host_close_mic(self, stage: str) -> None:
        state = self.engine.state
        self._set_status("主持人正在收麦并推进下一阶段...")
        emo, speech, hl = self.host.close_mic_and_advance(state, stage)
        title = (
            f"主持人 · 第 {state.round_num} 轮收麦进入暗置"
            if stage == "pre_mic"
            else f"主持人 · 第 {state.round_num} 轮收麦进入投票"
        )
        self.engine.record_host(
            title=title,
            speech=speech,
            emotion=emo,
            camera="wide",
            highlight=hl,
            sfx_cue="host_gavel",
        )
        self._mic_count = 0
        self._mic_mid_moderated = False
        self._mic_speakers_this_stage = []
        self._last_mic_speaker = None
        if stage == "pre_mic":
            self.engine.finish_pre_open_mic()
        else:
            self.engine.finish_post_open_mic()

    def _step_action_select(self) -> None:
        state = self.engine.state
        alive = state.alive_seats()
        self._set_status(f"全员私密决策中：{len(alive)} 名存活玩家正在选择暗置行动牌...")
        submissions: List[ActionSubmission] = []

        with ThreadPoolExecutor(max_workers=max(1, len(alive))) as pool:
            futs = {
                pool.submit(self.agents[s].decide_action, build_player_view(state, s)): s
                for s in alive
            }
            for fut in as_completed(futs):
                seat = futs[fut]
                try:
                    sub = fut.result()
                    self.engine.validate_submission(sub)
                except Exception:
                    sub = ActionSubmission(
                        seat=seat, hidden_card=None, extra_card5=False, thought="容错空过", emotion="沉默"
                    )
                submissions.append(sub)

        self.engine.submit_actions(submissions)

    def _step_reveal_resolve(self) -> None:
        self._set_status(f"正在揭晓第 {self.engine.state.round_num} 轮任务牌并结算全员牌效与体力...")

        def _ask_reveal(st, seat):
            self._set_status(f"轻度突发事件：正在询问行动干扰者 {seat}号玩家 是否公示身份...")
            return self.agents[seat].decide_saboteur_reveal(build_player_view(st, seat))

        def _ask_target(st, seat, card_type: CardType, valid_targets: List[int]):
            self._set_status(f"{seat}号玩家 正在为 {card_type.name_zh} 选择目标...")
            return self.agents[seat].decide_card_target(build_player_view(st, seat), card_type, valid_targets)

        self.engine.resolve_round(
            ask_action_saboteur_reveal=_ask_reveal,
            ask_card_target=_ask_target,
        )
        if self.engine.state.phase == Phase.SOLO_SPEECH:
            self._solo_queue = self.engine.get_solo_speech_order()
            self._solo_total = len(self._solo_queue)
            self._solo_done = 0
            self._solo_announced = False

    def _step_solo_speech(self) -> None:
        state = self.engine.state
        if not self._solo_announced:
            if not self._solo_queue:
                self._solo_queue = self.engine.get_solo_speech_order()
                self._solo_total = len(self._solo_queue)
                self._solo_done = 0
            self._set_status("主持人正在宣布单独发言顺位与纪律...")
            emo, speech, hl = self.host.open_solo_speech(state, list(self._solo_queue))
            self.engine.record_host(
                title=f"主持人 · 第 {state.round_num} 轮单独发言点名",
                speech=speech,
                emotion=emo,
                camera="wide",
                focus_seats=self._solo_queue[:1],
                highlight=hl,
                sfx_cue="host_cue",
            )
            self._solo_announced = True
            return

        while self._solo_queue and not state.players[self._solo_queue[0]].alive:
            self._solo_queue.pop(0)

        if not self._solo_queue:
            self._finish_solo_and_prepare()
            return

        seat = self._solo_queue.pop(0)
        self._solo_done += 1
        self._set_status(f"单独发言 ({self._solo_done}/{self._solo_total})：正在等待 {seat}号玩家 发言...")
        emotion, speech, thought = self.agents[seat].speak_solo(build_player_view(state, seat))
        self.engine.record_speech(
            seat=seat,
            kind="solo_speech",
            emotion=emotion,
            speech=speech,
            thought=thought,
            camera="closeup",
        )

        if not self._solo_queue:
            self._finish_solo_and_prepare()

    def _finish_solo_and_prepare(self) -> None:
        prev_round = self.engine.state.round_num
        self.engine.finish_solo_speech()
        if self.engine.state.round_num != prev_round:
            # 安全轮已直接进入下一轮，重置新轮游标
            self._reset_round_cursors()
        else:
            # 突发轮进入投票前公麦，重置公麦游标
            self._post_mic_announced = False
            self._mic_count = 0
            self._mic_mid_moderated = False
            self._mic_speakers_this_stage = []
            self._last_mic_speaker = None

    def _step_voting(self) -> None:
        state = self.engine.state
        eligible = self.engine.get_eligible_voters()
        boost = [s for s in eligible if state.players[s].round_has_vote_boost]

        if not self._vote_called:
            self._set_status("主持人正在宣布投票资格与 1.5 票权重...")
            emo, speech, hl = self.host.call_voting(state, eligible, boost)
            self.engine.record_host(
                title=f"主持人 · 第 {state.round_num} 轮正式唱票",
                speech=speech,
                emotion=emo,
                camera="vote_board",
                focus_seats=eligible or state.alive_seats(),
                highlight=hl,
                sfx_cue="host_vote",
            )
            self._vote_called = True
            if not eligible:
                # 无人有投票权直接结算跳过
                self.engine.resolve_voting(votes={}, vote_thoughts={})
                self._reset_round_cursors()
            return

        alive_targets = state.alive_seats()
        self._set_status(f"放逐投票中：等待 {len(eligible)} 名有票玩家落票...")
        votes: Dict[int, Optional[int]] = {}
        thoughts: Dict[int, str] = {}

        if eligible:
            with ThreadPoolExecutor(max_workers=max(1, len(eligible))) as pool:
                futs = {}
                for voter in eligible:
                    must_vote = state.players[voter].round_has_vote_boost
                    futs[
                        pool.submit(
                            self.agents[voter].decide_vote,
                            build_player_view(state, voter),
                            alive_targets,
                            must_vote,
                        )
                    ] = voter
                for fut in as_completed(futs):
                    voter = futs[fut]
                    try:
                        target, thought, _emo = fut.result()
                    except Exception:
                        target, thought = None, "投票兜底"
                    votes[voter] = target
                    thoughts[voter] = thought

        self.engine.resolve_voting(votes=votes, vote_thoughts=thoughts)
        self._reset_round_cursors()
