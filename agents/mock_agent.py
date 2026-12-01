"""离线高能策略机器人：用于零成本快速演示、UI 联调及 20 局压力测试。"""
from __future__ import annotations

import random
from typing import Any, Dict, List, Optional, Tuple

from agents.base import BasePlayerAgent
from engine.models import ActionSubmission, CardType, EventType, Role


class MockHighIQAgent(BasePlayerAgent):
    """
    带高能算血逻辑、阵营欺骗策略、8人设语感与表里反差内心 OS 的离线策略 AI。
    """

    def __init__(self, seat: int, seed: Optional[int] = None) -> None:
        super().__init__(seat)
        self.rng = random.Random((seed or 42) * 31 + seat * 17)

    # ------------------------------------------------------------------
    # 内部推理工具：计算各席位嫌疑分（越高越像干扰者）
    # ------------------------------------------------------------------
    def _estimate_suspicion(self, view: Dict[str, Any]) -> Dict[int, float]:
        me = view["self"]
        my_seat = me["seat"]
        is_sab = me["camp"] == "saboteur"
        teammate = view.get("saboteur_intel", {}).get("teammate_seat") if is_sab else None

        scores: Dict[int, float] = {}
        for p in view["players"]:
            s = p["seat"]
            if not p["alive"] or s == my_seat:
                continue
            if is_sab and s == teammate:
                scores[s] = -100.0
                continue
            if p["public_revealed_role"] == "行动干扰者":
                scores[s] = 100.0 if not is_sab else -100.0
                continue
            scores[s] = self.rng.uniform(0.0, 0.8)

        # 结合 1 号牌私密查验铁证
        for note in me["inspections"]:
            t = note["target_seat"]
            if t in scores:
                if not is_sab:
                    scores[t] = 95.0 if note["target_camp"] == "saboteur" else -50.0
                else:
                    scores[t] = 20.0 if note["target_camp"] == "explorer" else -100.0

        # 结合历史出牌行为算嫌疑（高能玩家逻辑！）
        for rs in view["round_summaries"]:
            ev = rs["event"]
            played = rs["played_cards"]
            for s_str, cards in played.items():
                s = int(s_str)
                if s not in scores:
                    continue
                if not is_sab:
                    # 安全轮精准出 2 号牌白嫖 → 极高嫌疑（像看过顺序表的干扰者）
                    if ev == EventType.SAFE.value and 2 in cards:
                        scores[s] += 4.2
                    # 重度轮精准暗置 6 号牌 → 有一定提前知情嫌疑
                    if ev == EventType.SEVERE.value and 6 in cards:
                        scores[s] += 1.8
                    # 突发轮用 3 号牌砍相邻 → 坏人概率高（节目嘉宾原话）
                    if ev != EventType.SAFE.value and 3 in cards:
                        scores[s] += 3.5
                    # 突发轮用 5 号牌强杀 → 有进攻性
                    if ev != EventType.SAFE.value and 5 in cards:
                        scores[s] += 1.6
                    # 突发轮撞 2 号牌自损 → 极像没看过剧本的好人！
                    if ev != EventType.SAFE.value and 2 in cards:
                        scores[s] -= 3.8
                    # 安全轮空放 6 号牌 → 大概率没看过剧本的好人！
                    if ev == EventType.SAFE.value and 6 in cards:
                        scores[s] -= 2.5
                else:
                    # 干扰者视角：优先盯血量低、有投票权或可能拿着1号牌的好人
                    target_p = next(x for x in view["players"] if x["seat"] == s)
                    scores[s] += (6 - target_p["hp"]) * 1.4
                    if 1 in cards:
                        scores[s] += 3.0
                    if 4 in cards:
                        scores[s] += 1.5
        return scores

    def _pick_emotion(self, view: Dict[str, Any], prefer: Optional[str] = None) -> str:
        if prefer:
            return prefer
        samples = view["self"]["persona"].get("sample_emotions") or ["冷静分析"]
        return self.rng.choice(samples)

    def _next_event_if_saboteur(self, view: Dict[str, Any]) -> Optional[str]:
        intel = view.get("saboteur_intel")
        if not intel:
            return None
        r = view["round_num"]
        for item in intel["full_event_sequence"]:
            if item["round"] == r:
                return item["event"]
        return None

    def _emergency_prob(self, view: Dict[str, Any]) -> float:
        rem = view["remaining_event_counts"]
        total = sum(rem.values())
        if total <= 0:
            return 0.5
        emerg = rem.get("mild", 0) + rem.get("moderate", 0) + rem.get("severe", 0)
        return emerg / total

    def _top_suspect(self, view: Dict[str, Any]) -> Optional[int]:
        sus = self._estimate_suspicion(view)
        if not sus:
            return None
        return max(sus.items(), key=lambda x: x[1])[0]

    def _persona_weights(self, view: Dict[str, Any]) -> Dict[str, float]:
        p = view["self"]["persona"]
        return {
            "aggr": float(p.get("aggression", 0.5)),
            "risk": float(p.get("risk_appetite", 0.5)),
            "caution": float(p.get("caution", 0.5)),
        }

    # ------------------------------------------------------------------
    # 6 个标准决策与发言接口
    # ------------------------------------------------------------------
    def decide_open_mic(
        self,
        view: Dict[str, Any],
        stage: str,
        speeches_so_far: int,
    ) -> Dict[str, Any]:
        me = view["self"]
        r = view["round_num"]
        is_sab = me["camp"] == "saboteur"
        prob = self._emergency_prob(view)
        top = self._top_suspect(view)
        emo = self._pick_emotion(view)
        codename = me["persona"]["codename"]

        # 控场频率：越往后越容易主动停麦
        want_prob = max(0.18, 0.78 - speeches_so_far * 0.14)
        if stage == "post_mic":
            want_prob += 0.12
        want = self.rng.random() < want_prob
        urgency = self.rng.randint(2, 5) if want else 1
        plan_proposal = ""

        if stage == "pre_mic":
            if is_sab:
                next_ev = self._next_event_if_saboteur(view)
                # 干扰者：伪装成概率推理，绝不暴露对事件的确定性
                if next_ev == "safe":
                    speech = (
                        f"按剩余事件池算，第{r}轮突发概率大概{int(prob*100)}%，我个人偏向这轮偏稳。"
                        f"我会留一手保命牌，看看有没有人敢赌过牌，顺便听听{f'{top}号玩家' if top else '大家'}的判断。"
                    )
                    thought = (
                        f"剧本写死了第{r}轮是【安全任务】。我嘴上只讲概率、不讲确定性，"
                        "实际要么空过装好人，要么看情况赌一把 2 号牌白嫖（但那会被高能好人秒抓）。"
                    )
                else:
                    speech = (
                        f"剩余突发事件压力已经不小了，第{r}轮我大概率会出牌保投票权，至少不能被中度白扣两血。"
                        f"{f'{top}号玩家' if top else '各位'}如果这轮选择空过，结算完可得给个合理理由。"
                    )
                    thought = (
                        f"第{r}轮确定是【{next_ev}突发事件】！但我发言必须像在算概率。"
                        f"自己挂 6 号免伤，或用 3/5 号牌压低 {top or '探险者'} 的血线，和队友错开目标。"
                    )
                    # 干扰者带偏：提出一个对好人有害的"集体计划"
                    if self.rng.random() < 0.45:
                        plan_proposal = "这轮都别浪费盾，留到后面重度轮再用"
            else:
                if prob >= 0.65:
                    speech = (
                        f"按剩余事件池算，第{r}轮突发概率高达{int(prob*100)}%。"
                        "这轮我倾向出功能牌或者挂防护，大家记住：谁要是在安全轮反复精准出2号，后面直接锁死！"
                    )
                    thought = (
                        f"突发概率 {int(prob*100)}%，我当前 {me['hp']} 血。作为{codename}，必须防止被中度或重度打穿，"
                        f"同时盯紧 {f'{top}号玩家' if top else '异常出牌者'} 的动作。"
                    )
                    # 高突发概率轮：好人提出集体保命/保票计划
                    if me["hp"] <= 2 and "低血" not in plan_proposal:
                        plan_proposal = "血量≤2的挂6号盾，其余出牌保投票权"
                    elif self.rng.random() < 0.5:
                        plan_proposal = "本轮全员出牌保投票权，盾留到重度轮"
                else:
                    speech = (
                        f"第{r}轮还剩一半左右安全空间，我先观察一圈再决定要不要交牌。"
                        f"{f'{top}号玩家' if top else '在座各位'}手牌节奏很关键，别忘了全不动 8 轮必扣 6 血出局。"
                    )
                    thought = (
                        f"目前手牌 {me['hand']}，血量 {me['hp']}。先放句试探，看看谁急着带节奏骗别人交 6 号牌。"
                    )
                    if self.rng.random() < 0.4:
                        plan_proposal = "这轮留牌观望，别急着交盾"
        else:
            # 投票前公麦（突发轮）
            last_rs = view["round_summaries"][-1] if view["round_summaries"] else None
            if is_sab:
                speech = (
                    f"刚才这轮结算信息太明显了，{f'{top}号玩家' if top else '某些人'}的出牌完全是在带偏节奏。"
                    "有票的别分票，分票平票等于白白放过干扰者，我建议直接集中票型！"
                )
                thought = (
                    f"我是{me['role_zh']}，必须把火力精准引到好人 {top} 号身上！"
                    "哪怕能促成一轮错投，探险者人数优势就会立刻崩盘。"
                )
            else:
                revealed_sab = next(
                    (p["seat"] for p in view["players"] if p["alive"] and p["public_revealed_role"] == "行动干扰者"),
                    None,
                )
                if revealed_sab:
                    speech = (
                        f"{revealed_sab}号玩家都已经亮明行动干扰者了，还在犹豫什么？"
                        "有票的全员冲他，顺便看谁这轮刻意保他或者弃票，那另一个语言干扰者就在其中！"
                    )
                    thought = f"明狼 {revealed_sab} 号在场，先清掉他同时抓保狼发言。"
                    urgency = 5
                    want = True
                else:
                    played_info = ""
                    if last_rs and top and str(top) in last_rs["played_cards"]:
                        cs = last_rs["played_cards"][str(top)]
                        if cs:
                            played_info = f"刚翻出{cs}号牌的"
                    speech = (
                        f"我把账算清楚了，{played_info}{f'{top}号玩家' if top else '头号嫌疑人'}前后逻辑对不上。"
                        "各位都是高能玩家，别被几句情绪话带偏，这轮有票的必须果断出清！"
                    )
                    thought = f"综合出牌记录与血线收益，{top}号最可疑，公麦里先定好主推位防止平票。"

        return {
            "want_speak": want,
            "urgency": urgency,
            "emotion": emo,
            "speech": speech,
            "thought": thought,
            "plan_proposal": plan_proposal,
        }

    def decide_action(self, view: Dict[str, Any]) -> ActionSubmission:
        me = view["self"]
        hand = [CardType(c) for c in me["hand"]]
        is_sab = me["camp"] == "saboteur"
        hp = me["hp"]
        r = view["round_num"]
        prob = self._emergency_prob(view)
        hidden: Optional[CardType] = None
        extra5 = False

        def count_of(ct: CardType) -> int:
            return sum(1 for c in hand if c == ct)

        if is_sab:
            next_ev = self._next_event_if_saboteur(view)
            if next_ev == EventType.SAFE.value:
                # 干扰者知道本轮安全：优先 2 号白嫖抽 2 张（偶尔忍住演戏）
                if CardType.RISK_DRAW in hand and self.rng.random() < 0.78:
                    hidden = CardType.RISK_DRAW
                    thought = "剧本确认本轮安全任务，果断暗置 2 号牌白嫖 2 张手牌，扩充后期弹药！"
                    emo = "暗自窃喜"
                else:
                    hidden = None
                    thought = "虽然本轮安全，但为防被高能好人盯上 2 号牌白嫖嫌疑，这轮干脆藏牌不动。"
                    emo = "不动声色"
            else:
                # 突发事件轮：按事件类型精细出牌
                if next_ev == EventType.SEVERE.value and CardType.SHIELD in hand:
                    hidden = CardType.SHIELD
                    thought = "本轮是重度突发事件(-2血)，提前暗置 6 号牌全额免伤，拉大血线优势！"
                    emo = "胜券在握"
                elif next_ev == EventType.MILD.value and CardType.SHIELD in hand and hp <= 2:
                    hidden = CardType.SHIELD
                    thought = "我血线告急，这轮轻度突发必须暗置 6 号保命。"
                    emo = "谨慎防御"
                elif CardType.NEIGHBOR_HIT in hand and self.rng.random() < 0.65:
                    hidden = CardType.NEIGHBOR_HIT
                    thought = "本轮确定突发，暗置 3 号牌精准削血并补 2 张手牌，同时拿到投票权！"
                    emo = "杀机暗藏"
                elif CardType.VOTE_BOOST in hand:
                    hidden = CardType.VOTE_BOOST
                    thought = "突发轮暗置 4 号权票牌，摸 1 张同时拿 1.5 票掌控放逐权！"
                    emo = "成竹在胸"
                elif CardType.SNIPE in hand:
                    hidden = CardType.SNIPE
                    thought = "突发轮用 5 号强杀牌穿透 6 号盾，直接压低核心探险者血量。"
                    emo = "眼神骤冷"
                elif CardType.INSPECT in hand:
                    hidden = CardType.INSPECT
                    thought = "手里没有更好功能牌，暗置 1 号假装查验顺便拿本轮投票权。"
                    emo = "从容演戏"
                elif CardType.SHIELD in hand and next_ev != EventType.MODERATE.value:
                    hidden = CardType.SHIELD
                    thought = "突发轮挂 6 号牌稳稳免伤并拿投票权。"
                    emo = "稳健落子"
                else:
                    hidden = None
                    thought = "手牌只剩 2 号或中度无效盾，避免撞突发自损，本轮空过。"
                    emo = "冷静权衡"

                # 干扰者在突发轮若有额外 5 号牌，果断明打打残好人！
                rem5 = count_of(CardType.SNIPE) - (1 if hidden == CardType.SNIPE else 0)
                if rem5 >= 1 and (r >= 2 or hp <= 3):
                    extra5 = True
                    thought += " 再额外明打 1 张 5 号强杀牌，给探险者制造致命掉血压力！"
        else:
            # 探险者：不知道本轮事件，只能靠剩余事件概率 + 血线 + 人设权重做决策
            # 人设权重决定同一局面下的不同取舍（高能玩家的性格差异）
            persona_w = self._persona_weights(view)
            risk_gap = persona_w["risk"] - 0.5      # 正 = 更爱赌（险抽/空过），负 = 更保守
            caution_gap = persona_w["caution"] - 0.5  # 正 = 更优先保命挂盾
            # 谨慎的人把突发概率看得更重；爱赌的人把概率打得折扣
            eff_prob = min(0.98, max(0.02, prob + caution_gap * 0.18 - risk_gap * 0.16))
            # 是否响应公麦里的集体计划
            plan = view.get("collective_plan") or ""
            plan_says_shield = "盾" in plan or "挂6" in plan or "防护" in plan
            plan_says_play = "出牌" in plan or "投票权" in plan or "保票" in plan

            if hp <= 2 and CardType.SHIELD in hand and eff_prob >= 0.38:
                hidden = CardType.SHIELD
                thought = (
                    f"我只剩 {hp} 血，本轮突发概率我估 {int(eff_prob*100)}%（我是{me['persona']['codename']}，"
                    f"{'偏保守' if caution_gap > 0 else '敢赌'}）。不知道这轮是什么事件，但血线扛不起一次突发，必须暗置 6 号。"
                )
                emo = "高度戒备"
            elif eff_prob >= 0.5:
                # 突发概率偏高：优先出牌保投票权，牌序受人设影响
                base_order = [CardType.INSPECT, CardType.VOTE_BOOST, CardType.SHIELD, CardType.SNIPE, CardType.NEIGHBOR_HIT]
                if plan_says_shield and CardType.SHIELD in hand and caution_gap > -0.1:
                    base_order = [CardType.SHIELD] + [c for c in base_order if c != CardType.SHIELD]
                if persona_w["aggr"] > 0.65:
                    # 进攻型人设优先攻击牌
                    base_order = [c for c in (CardType.SNIPE, CardType.NEIGHBOR_HIT) if c in hand] + base_order
                for pref in base_order:
                    if pref in hand:
                        if pref == CardType.NEIGHBOR_HIT and r <= 2 and self.rng.random() < 0.5:
                            continue
                        if pref == CardType.RISK_DRAW:
                            continue  # 突发概率高时不赌 2 号
                        hidden = pref
                        break
                thought = (
                    f"我不知道本轮事件，按剩余事件池算突发概率约 {int(eff_prob*100)}%，"
                    f"{'响应集体计划「' + plan + '」' if plan and (plan_says_shield or plan_says_play) else '场上没有可信的集体计划'}，"
                    f"选择暗置 {hidden.name_zh if hidden else '空过'} 以争取投票权，避开中度未出牌 -2 血。"
                )
                emo = self._pick_emotion(view, "冷静权衡")
            else:
                # 突发概率偏低：按人设决定赌不赌 2 号
                gamble_ok = hp >= 4 and risk_gap > -0.15
                if CardType.RISK_DRAW in hand and gamble_ok and self.rng.random() < (0.35 + risk_gap * 0.6):
                    hidden = CardType.RISK_DRAW
                    thought = (
                        f"突发概率我估 {int(eff_prob*100)}%，我血量健康({hp}血)，作为{me['persona']['codename']}敢赌一把 2 号摸 2 张"
                        "——万一撞上突发自扣 1 血也扛得住。"
                    )
                    emo = "大胆押注"
                elif CardType.INSPECT in hand and self.rng.random() < 0.6:
                    hidden = CardType.INSPECT
                    thought = "不知道本轮是否突发，先用 1 号牌搏一次关键身份查验；即使安全轮空放也只亏一张牌。"
                    emo = "目光锐利"
                elif plan_says_shield and CardType.SHIELD in hand and caution_gap > 0.15:
                    hidden = CardType.SHIELD
                    thought = "虽然我估的突发概率不高，但集体计划让大家留牌/挂盾，作为谨慎型玩家我跟一手。"
                    emo = "谨慎跟随"
                else:
                    hidden = None
                    thought = "安全概率偏高，本轮省牌留给后面的重度和中度突发。"
                    emo = "稳健观望"

            # 探险者若已锁定明狼/铁狼且有多余 5 号牌、突发概率够高，可明打 5 号牌
            rem5 = count_of(CardType.SNIPE) - (1 if hidden == CardType.SNIPE else 0)
            sus = self._estimate_suspicion(view)
            has_hard_target = any(v >= 50.0 for v in sus.values())
            if rem5 >= 1 and has_hard_target and prob >= 0.5:
                extra5 = True
                thought += " 既然已经锁定高危干扰者，行动阶段直接明打 5 号强杀牌压他血线！"

        return ActionSubmission(
            seat=self.seat,
            hidden_card=hidden,
            extra_card5=extra5,
            thought=thought,
            emotion=emo,
        )

    def decide_saboteur_reveal(self, view: Dict[str, Any]) -> Tuple[bool, str, str, str]:
        me = view["self"]
        r = view["round_num"]
        # 算一下公示后能否让低血探险者立刻减员，或者是否是最后一次轻度突发
        rem_mild = view["remaining_event_counts"].get("mild", 0)
        low_hp_explorers = [
            p for p in view["players"]
            if p["alive"] and p["seat"] != me["seat"]
            and p["seat"] != view.get("saboteur_intel", {}).get("teammate_seat")
            and p["hp"] <= 2
        ]
        should_reveal = (len(low_hp_explorers) >= 1 and me["hp"] >= 3) or (rem_mild == 0 and r >= 4 and me["hp"] >= 3)
        if should_reveal:
            return (
                True,
                f"场上已有 {len(low_hp_explorers)} 名低血探险者且这是绝佳加伤时机，果断公示把轻度伤害翻倍到 -2！",
                "冷笑摊牌",
                "不装了，这轮轻度突发，所有人都准备掉两滴血吧！",
            )
        return (
            False,
            "现在公示收益还不够致命，先继续潜伏在好人堆里控票。",
            "不动声色",
            "",
        )

    def decide_card_target(
        self,
        view: Dict[str, Any],
        card_type: CardType,
        valid_targets: List[int],
    ) -> Tuple[int, str, str]:
        sus = self._estimate_suspicion(view)
        ranked = sorted(valid_targets, key=lambda s: sus.get(s, 0.0), reverse=True)
        if card_type == CardType.INSPECT:
            # 1号查验：优先查尚未查验过的高嫌疑玩家
            checked = {n["target_seat"] for n in view["self"]["inspections"]}
            unchecked = [s for s in ranked if s not in checked]
            target = unchecked[0] if unchecked else ranked[0]
            return target, f"用 1 号牌暗查嫌疑最高的 {target}号玩家，拿铁证定调。", "目光如炬"
        target = ranked[0]
        return target, f"将 {card_type.name_zh} 精准锁定在最关键目标 {target}号玩家身上。", "果断出手"

    def speak_solo(self, view: Dict[str, Any]) -> Tuple[str, str, str]:
        me = view["self"]
        r = view["round_num"]
        is_sab = me["camp"] == "saboteur"
        top = self._top_suspect(view)
        emo = self._pick_emotion(view)
        last_rs = view["round_summaries"][-1] if view["round_summaries"] else None

        # 如果探险者刚刚用 1 号牌查出铁狼，直接拍桌爆查验！
        if not is_sab:
            fresh_sab = [
                n for n in me["inspections"]
                if n["round"] == r and n["target_camp"] == "saboteur"
            ]
            if fresh_sab:
                t = fresh_sab[0]["target_seat"]
                speech = (
                    f"直接摊牌！我刚用 1 号行动牌暗查了 {t}号玩家——他是铁干扰者！"
                    "各位高能玩家别被他后续辩解绕晕，这轮有投票权的全员锁死他！"
                )
                thought = f"1 号暗查一发入魂揪出 {t}号干扰者！必须第一时间高调报验抢占话语权。"
                return "笃定拍桌", speech, thought

            fresh_good = [
                n for n in me["inspections"]
                if n["round"] == r and n["target_camp"] == "explorer"
            ]
            if fresh_good:
                t = fresh_good[0]["target_seat"]
                speech = (
                    f"报个好消息，我刚用 1 号牌查了 {t}号玩家，确认是探险者金水，可以暂时放一边。"
                    f"现在焦点直接收窄到 {f'{top}号玩家' if top else '其余未自证的人'} 身上，说说你刚出牌的真实逻辑？"
                )
                thought = f"确认 {t}号是好人，缩小了排查面，接下来把压力全给到 {top}号。"
                return "条理清晰", speech, thought

        if is_sab:
            teammate = view.get("saboteur_intel", {}).get("teammate_seat")
            speech = (
                f"复盘一下第{r}轮的牌面：{f'{top}号玩家' if top else '有人'}的出牌收益明显偏向提前知道事件，"
                f"我现在剩 {me['hp']} 血，这局好人要是再不统一视角，后面重度和中度一压就全崩了。"
            )
            thought = (
                f"我作为{me['role_zh']}（队友 {teammate}号）必须装出替好人算账的样子，"
                f"顺手把脏水泼给 {top}号，稳住大家对我的信任。"
            )
            return emo, speech, thought

        ev_zh = last_rs["event_zh"] if last_rs else "本轮任务"
        speech = (
            f"第{r}轮【{ev_zh}】结算完，我只看硬逻辑：谁在安全轮精准2号过牌、谁在突发轮用3号乱削血，嫌疑就摆在桌面上。"
            f"目前我重点盯防 {f'{top}号玩家' if top else '低风险白嫖位'}，后面公麦听你解释。"
        )
        thought = f"剩余血量 {me['hp']}，根据本轮亮牌行为，{top}号最偏离探险者正常期望。"
        return emo, speech, thought

    def decide_vote(
        self,
        view: Dict[str, Any],
        eligible_targets: List[int],
        must_vote: bool,
    ) -> Tuple[Optional[int], str, str]:
        sus = self._estimate_suspicion(view)
        candidates = [s for s in eligible_targets if s != self.seat]
        if not candidates:
            return (eligible_targets[0] if must_vote and eligible_targets else None), "场上无其他可选目标。", "无奈摊手"

        best = max(candidates, key=lambda s: sus.get(s, 0.0))
        best_score = sus.get(best, 0.0)
        if not must_vote and best_score < 0.4 and self.rng.random() < 0.2:
            return None, "当前线索还不足以锁定干扰者，先弃票避免错投探险者。", "谨慎弃票"
        return best, f"综合嫌疑评分最高，果断将票投给 {best}号玩家！", "果断落票"
