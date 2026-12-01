"""GLM 大模型客户端与高能 AI 玩家（支持标准 API 与 Coding Plan 端点、限流退避、并发控制与调用统计）。"""
from __future__ import annotations

import json
import os
import re
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Tuple

import requests

from agents.base import BasePlayerAgent
from agents.mock_agent import MockHighIQAgent
from engine.models import ActionSubmission, CardType

STD_BASE = "https://open.bigmodel.cn/api/paas/v4"
CODING_BASE = "https://open.bigmodel.cn/api/coding/paas/v4"

# 控制并发度，兼顾快速响应与避免触发智谱 429 限流
_GLM_SEMAPHORE = threading.BoundedSemaphore(6)


@dataclass
class GLMTelemetry:
    """实时追踪本局 GLM 接口调用健康度与消耗，杜绝静默失败。"""
    calls_ok: int = 0
    calls_failed: int = 0
    fallback_count: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    last_error: str = ""
    last_latency_ms: int = 0
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def record_ok(self, latency_ms: int, usage: Optional[Dict[str, Any]] = None) -> None:
        with self._lock:
            self.calls_ok += 1
            self.last_latency_ms = latency_ms
            self.last_error = ""
            if usage:
                self.prompt_tokens += int(usage.get("prompt_tokens") or 0)
                self.completion_tokens += int(usage.get("completion_tokens") or 0)

    def record_error(self, err: str) -> None:
        with self._lock:
            self.calls_failed += 1
            self.last_error = err[:240]

    def record_fallback(self, reason: str) -> None:
        with self._lock:
            self.fallback_count += 1
            if reason:
                self.last_error = reason[:240]

    def to_dict(self) -> Dict[str, Any]:
        with self._lock:
            return {
                "calls_ok": self.calls_ok,
                "calls_failed": self.calls_failed,
                "fallback_count": self.fallback_count,
                "prompt_tokens": self.prompt_tokens,
                "completion_tokens": self.completion_tokens,
                "last_error": self.last_error,
                "last_latency_ms": self.last_latency_ms,
            }


def resolve_base_url(endpoint_mode: str, custom_base_url: Optional[str] = None) -> str:
    if custom_base_url and custom_base_url.strip():
        return custom_base_url.strip().rstrip("/")
    if endpoint_mode == "coding":
        return CODING_BASE
    return STD_BASE


def extract_json_object(raw: str) -> Dict[str, Any]:
    """容错解析 LLM 返回的 JSON（支持剥离 ```json 围栏或前后说明文字）。"""
    text = (raw or "").strip()
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, flags=re.S)
    if fence:
        text = fence.group(1)
    else:
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end != -1 and end > start:
            text = text[start : end + 1]
    return json.loads(text)


def call_glm_json(
    *,
    base_url: str,
    api_key: str,
    model: str,
    messages: List[Dict[str, str]],
    temperature: float = 0.72,
    max_tokens: int = 420,
    timeout: int = 45,
    fast_mode: bool = True,
    validator: Optional[Callable[[Dict[str, Any]], Tuple[bool, str]]] = None,
    max_retries: int = 2,
    telemetry: Optional[GLMTelemetry] = None,
) -> Tuple[Optional[Dict[str, Any]], str]:
    """
    通用 GLM 结构化 JSON 调用函数：
    - 默认开启 fast_mode（向 glm-4.7 / glm-5 传入 thinking.type=disabled，响应从 ~4s 压到 ~1.2s）
    - 并发信号量限流（最多 6 并发）
    - 429 / 5xx 指数退避重试；若自定义端点不支持 thinking 字段返回 400 则自动降级重试
    - 校验失败时把原因回喂模型修正
    返回 (parsed_dict_or_None, error_message)
    """
    key = (api_key or "").strip()
    if not key:
        err = "未配置 GLM API Key"
        if telemetry:
            telemetry.record_fallback(err)
        return None, err

    conv = list(messages)
    last_err = ""
    use_fast_thinking = fast_mode

    for attempt in range(max_retries + 1):
        if attempt > 0 and last_err:
            conv.append({
                "role": "user",
                "content": f"上次回复未通过格式或规则校验（原因：{last_err}）。请严格只输出单个合法 JSON 对象，不要包含多余解释。",
            })

        http_data = None
        t0 = time.monotonic()
        for net_try in range(3):
            try:
                body: Dict[str, Any] = {
                    "model": model,
                    "messages": conv,
                    "temperature": temperature,
                    "max_tokens": max_tokens,
                }
                if use_fast_thinking:
                    body["thinking"] = {"type": "disabled"}

                with _GLM_SEMAPHORE:
                    resp = requests.post(
                        f"{base_url}/chat/completions",
                        headers={
                            "Authorization": f"Bearer {key}",
                            "Content-Type": "application/json",
                        },
                        json=body,
                        timeout=timeout,
                    )
                if resp.status_code == 400 and use_fast_thinking and "thinking" in resp.text.lower():
                    # 兼容不支持 thinking 参数的旧模型/自定义端点
                    use_fast_thinking = False
                    continue
                if resp.status_code in (429, 500, 502, 503, 504):
                    last_err = f"HTTP {resp.status_code}: {resp.text[:160]}"
                    if telemetry:
                        telemetry.record_error(last_err)
                    time.sleep(1.0 * (2 ** net_try))
                    continue
                if resp.status_code != 200:
                    last_err = f"HTTP {resp.status_code}: {resp.text[:180]}"
                    if telemetry:
                        telemetry.record_error(last_err)
                    if resp.status_code in (401, 403):
                        if telemetry:
                            telemetry.record_fallback(last_err)
                        return None, last_err
                    break
                http_data = resp.json()
                break
            except Exception as exc:
                last_err = f"请求异常: {exc}"
                if telemetry:
                    telemetry.record_error(last_err)
                time.sleep(0.8 * (net_try + 1))

        if http_data is None:
            continue

        latency_ms = int((time.monotonic() - t0) * 1000)
        msg = (http_data.get("choices") or [{}])[0].get("message") or {}
        content = (msg.get("content") or "").strip()
        if not content and msg.get("reasoning_content"):
            content = str(msg.get("reasoning_content")).strip()

        try:
            parsed = extract_json_object(content)
        except Exception as exc:
            last_err = f"JSON 解析失败: {exc}"
            if telemetry:
                telemetry.record_error(last_err)
            continue

        if validator is not None:
            ok, reason = validator(parsed)
            if not ok:
                last_err = reason
                if telemetry:
                    telemetry.record_error(f"规则校验失败: {reason}")
                continue

        if telemetry:
            telemetry.record_ok(latency_ms=latency_ms, usage=http_data.get("usage"))
        return parsed, ""

    if telemetry:
        telemetry.record_fallback(last_err or "GLM 连续校验失败")
    return None, last_err or "GLM 调用失败"


def test_glm_connection(
    api_key: str,
    model: str = "glm-4.7",
    endpoint_mode: str = "coding",
    custom_base_url: Optional[str] = None,
    timeout: int = 25,
) -> Tuple[bool, str]:
    """测试 GLM API Key、端点与模型连通性（开启快速响应）。"""
    key = (api_key or os.environ.get("GLM_API_KEY") or "").strip()
    if not key:
        return False, "未提供 GLM API Key（未填写且本地 .glm_key / 环境变量均为空）。"
    base = resolve_base_url(endpoint_mode, custom_base_url)
    t0 = time.monotonic()
    try:
        resp = requests.post(
            f"{base}/chat/completions",
            headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
            json={
                "model": model,
                "messages": [{"role": "user", "content": "请只回复两个字：连通"}],
                "max_tokens": 32,
                "temperature": 0.1,
                "thinking": {"type": "disabled"},
            },
            timeout=timeout,
        )
        ms = int((time.monotonic() - t0) * 1000)
        if resp.status_code != 200:
            return False, f"HTTP {resp.status_code}: {resp.text[:260]}"
        data = resp.json()
        msg_obj = (data.get("choices") or [{}])[0].get("message") or {}
        content = (msg_obj.get("content") or msg_obj.get("reasoning_content") or "").strip()
        return True, f"连接成功（{model} · {ms}ms），返回：{content[:40] or 'OK'}"
    except Exception as exc:
        return False, f"连接异常：{exc}"


RULES_BRIEF = """【《未知探险》核心规则（严格遵守）】
- 8人局：6探险者 vs 2干扰者（1语言干扰者无硬技能 + 1行动干扰者）。全场互称「1号玩家～8号玩家」，环状相邻(出局顺延)。
- 仅2名干扰者互知队友并提前看到全部8轮任务顺序；探险者不知道未来顺序，只能通过剩余事件计数与对手出牌反推。
- 初始5体力、随机4张牌；8轮事件固定包含：4安全、2轻度(全员-1；行动干扰者可公示身份改为-2)、1中度(出牌-1/未出牌-2，不可被6号抵消)、1重度(全员-2)。
- 6种行动牌：
  1号:突发时暗查任一存活玩家身份(仅本人知晓)
  2号:安全轮抽2张；突发轮自扣1血
  3号:突发时扣存活相邻1血并抽2张
  4号:突发时抽1张，本轮投票1.5票且不可弃票
  5号:突发时扣任一存活玩家1血(不可被6号抵消)；且行动阶段可额外直接明打1张
  6号:须提前暗置(安全轮空放)，生效时全额抵消除5号牌和中度突发外造成的全部扣血
- 单轮流程：行动前公麦 → 暗置0~1张(可额外明打1张5号) → 公布任务与结算 → 全员单独发言 → (仅突发事件)投票前公麦 → 投票淘汰(仅本轮出牌且存活者有票，平票无人出局，出局不公开身份)。
- 胜负：全员出局判干扰者胜；任一阵营全出局对方胜；8轮结束存活人数多者胜，持平探险者胜。"""


CAMP_EXPLORER_GUIDE = """【你的阵营出牌纪律：探险者（信息劣势方）】
- 关键事实：你【不知道】本轮是安全任务还是突发事件，也不知道未来任何一轮的事件顺序。只有 2 名干扰者提前掌握全部 8 轮顺序。
- 你唯一的信息来源：剩余事件计数（remaining_event_counts）→ 推算本轮突发概率；对手的历史出牌模式（安全轮精准出 2 号白嫖、突发轮精准挂 6 号盾的人高度可疑，因为那需要提前知道事件）。
- 出牌决策框架（每轮按顺序自问）：
  ① 血线评估：我现在几血？若突发会扣多少？重度轮全员 -2，血线 ≤ 2 时必须优先考虑 6 号盾保命。
  ② 中度突发惩罚：中度轮未出牌者 -2、出牌者 -1（不可被 6 号抵消）→ 突发概率高的轮次即使出 1 号/4 号这种弱牌，也比空过少扣 1 血。
  ③ 牌的时机：6 号盾留给突发概率最高、且自己血线最危险的轮次；2 号牌（安全抽 2 张、突发自扣 1 血）只在突发概率低且血量健康时赌；4 号权票在突发轮价值最高（投票权 + 1.5 票）。
  ④ 投票权：只有本轮出牌的玩家才能投票 → 突发轮空过等于放弃放逐权，容易被干扰者带票。
- 集体计划：行动前公麦是你和好人队友协调出牌的唯一机会。你可以提出或支持一套集体方案（例如"本轮全员挂盾""都出 4 号保票权""低血的留盾、高血的出攻击牌"），让好人出牌形成合力。
  但记住：干扰者也在听。任何公开计划都可能被他们利用（例如你们说好全员挂盾，他们就可以在确定的安全轮白嫖过牌）。计划要留弹性，发言不要把自己下一轮的确定动作完全锁死。"""

CAMP_SABOTEUR_GUIDE = """【你的阵营出牌纪律：干扰者（信息优势方）】
- 关键事实：你和队友【提前知道全部 8 轮事件顺序】（saboteur_intel.full_event_sequence），这是你们唯一的、也是最致命的优势。
- 出牌纪律（不露馅优先于贪收益）：
  ① 安全轮出 2 号白嫖 2 张牌 = 最强嫌疑行为，高能好人会直接锁定"只有看过剧本的人才敢确定安全"。非必要不出；要出也必须配合"我按概率赌的"表演，且不要连续多轮这么做。
  ② 伪装概率推理：发言时永远以"剩余事件计数 / 突发概率 / 血线"等好人视角的语言推理，绝不表现出对事件的确定性（禁止说"这轮肯定安全"之类的话）。
  ③ 好人证明：在确定的轻度突发轮故意空放 6 号盾（安全轮挂盾空放 = "我没看过剧本"的强证明），或主动撞一次 2 号自损，用小亏换取信任。
  ④ 精准挂盾的时机：重度突发轮挂 6 号盾收益最大但也最显眼；只在血线确实危险、或场上已有其他好人也挂盾（可以混进去）时使用。
  ⑤ 配合队友：与队友错开攻击目标、错开抢麦节奏，避免两人同时针对同一好人形成"双狼打包"的明显模式；必要时不惜卖掉队友一部分信任来保自己。
  ⑥ 行动干扰者技能：轻度突发事件可公示身份使全员扣血变 2 点，但你会立刻暴露成明狼。只在能直接打死/打残低血好人、或已是最后一次轻度突发时使用。
- 胜负目标：让探险者体力尽早耗尽，或通过投票错投好人；8 轮结束时存活人数多于探险者（注意：人数持平是探险者胜）。"""

IDENTITY_AND_PERSONA_RULES = """【身份保密准则（硬约束）】
- 探险者：非必要不主动自报"我是探险者"。在这张牌桌上，口头自称好人没有任何说服力（干扰者也会这么说），反而会让攻击性牌（3 号/5 号）和投票集中到你身上。只有当你手握 1 号查验铁证、或需要引导投票时，才用逻辑与出牌记录来自证。
- 干扰者：绝对不可以自曝身份或暗示自己知道事件顺序。唯一的例外是行动干扰者按规则发动"公示身份"技能。被 1 号查杀或被逼问时：用出牌记录反咬查验者（"你查我是想骗票"）、转移焦点到另一个高嫌疑玩家，绝不慌张承认。
- 出局玩家身份不公开：任何人出局后，其真实身份都不会揭晓，你可以利用这一点继续误导（例如把已出局的探险者说成"被投出去的干扰者"）。

【人格一致性硬约束】
- 你的公开发言必须严格贴合本席位人设的口吻、嘴癖与脾气，参照你人设里的「真人说话范例」去聊，不能 8 个人听起来像同一个人。
- 身份与人设是两回事：无论你是探险者还是干扰者，都要用你人设的聊天方式去演，绝不因为身份切换而变成机械播报。
- 情感状态词（emotion）也要符合人设：冷静型人设不会"暴怒"，激进型人设不会"唯唯诺诺"。

【真人聊天说话准则（极重要！直接决定语音听感）】
1. 像 8 个熟人围坐在一张桌子旁边玩边聊那样说话，绝不要像念稿、写论文或做报告！
2. 严禁 AI 书面腔：
   - 禁止使用破折号（——）、冒号定调（如“先定个调：”“我的分析如下：”）、分号、括号、第一第二排比、以及 `1/8` 这种书面分数（说“八分之一”或“概率不大”）。
   - 禁止公文/机器词（严禁出现“综合来看”“收益期望”“逻辑闭环”“形成合力”“战略维度”“重点观察对象”“对此我持保留态度”）。
3. 必须说活人聊天的短句大白话：
   - 善用自然接话与口语连接词（如“哎等等”“不是”“说实话”“行吧”“那你想啊”“刚才3号说得对，但是…”），回应前面刚发言的人，不要自说自话像单口朗诵。
   - 把高能推理藏在松弛的聊天口吻里——脑子算得极深，但嘴上说出来像真人在牌桌随口聊出来的。
   - 称呼他人用自然的「3号」或「3号玩家」，不要叫人设外号。
4. 长度贴合真实说话：公麦插话短促像抢话接茬（25~65字）；单独发言流畅讲完两三句核心观点即可（45~95字），绝不长篇大论。"""


class GLMPlayerAgent(BasePlayerAgent):
    """接入智谱 GLM 模型的脑综级高能 AI 玩家。"""

    def __init__(
        self,
        seat: int,
        api_key: str,
        model: str = "glm-4.7",
        endpoint_mode: str = "coding",
        custom_base_url: Optional[str] = None,
        temperature: float = 0.72,
        timeout: int = 45,
        fallback_seed: Optional[int] = None,
        telemetry: Optional[GLMTelemetry] = None,
    ) -> None:
        super().__init__(seat)
        self.api_key = (api_key or os.environ.get("GLM_API_KEY") or "").strip()
        self.model = model
        self.base_url = resolve_base_url(endpoint_mode, custom_base_url)
        self.temperature = temperature
        self.timeout = timeout
        self.telemetry = telemetry
        self.fallback = MockHighIQAgent(seat=seat, seed=fallback_seed)

    def _build_system_prompt(self, view: Dict[str, Any]) -> str:
        me = view["self"]
        persona = me["persona"]
        is_saboteur = me["camp"] == "saboteur"
        camp_strategy = CAMP_SABOTEUR_GUIDE if is_saboteur else CAMP_EXPLORER_GUIDE
        return (
            f"你正在参加一档脑力推理综艺《未知探险》，你的编号是【{me['name']}】。\n"
            f"你的性格人设：【{persona['codename']}（{persona['archetype']}）】— {persona['style_guide']}\n"
            f"你的真实身份：【{me['role_zh']}】。\n\n"
            f"{RULES_BRIEF}\n\n"
            f"{camp_strategy}\n\n"
            f"{IDENTITY_AND_PERSONA_RULES}\n\n"
            f"【高能博弈与输出格式】\n"
            f"1. 你默认自己和其余 7 名对手都是极聪明的高能玩家，会算血、会演戏、会反咬，绝不把对手当傻瓜。\n"
            f"2. 你的内心博弈（thought）仅供上帝视角观众看，请大胆写清你的真实盘算、怀疑对象或表里反差（嘴上和气聊天、心里已经盘算好怎么下刀）。\n"
            f"3. 每次发言带一个自然贴合人设的 2~6 字情感状态词（emotion），可参考：{persona['sample_emotions']}。\n"
            f"4. 严格输出单个合法 JSON 对象，不要输出任何 JSON 以外的解释文字。"
        )

    def _call_json(
        self,
        view: Dict[str, Any],
        task_prompt: str,
        validator: Optional[Callable[[Dict[str, Any]], Tuple[bool, str]]] = None,
    ) -> Tuple[Optional[Dict[str, Any]], str]:
        messages = [
            {"role": "system", "content": self._build_system_prompt(view)},
            {
                "role": "user",
                "content": (
                    f"【当前你合法可见的牌局状态 JSON】\n{json.dumps(view, ensure_ascii=False)}\n\n"
                    f"【本步指令】\n{task_prompt}"
                ),
            },
        ]
        return call_glm_json(
            base_url=self.base_url,
            api_key=self.api_key,
            model=self.model,
            messages=messages,
            temperature=self.temperature,
            max_tokens=420,
            timeout=self.timeout,
            fast_mode=True,
            validator=validator,
            max_retries=2,
            telemetry=self.telemetry,
        )

    # ------------------------------------------------------------------
    # 6 个接口实现
    # ------------------------------------------------------------------
    def decide_open_mic(
        self,
        view: Dict[str, Any],
        stage: str,
        speeches_so_far: int,
    ) -> Dict[str, Any]:
        stage_desc = (
            "行动前公麦自由讨论（讨论对本轮安全/突发的判断、试探他人或表态自己打算出什么牌；好人阵营可在此协调集体出牌计划）"
            if stage == "pre_mic"
            else "投票前公麦自由辩论（针对刚结算的亮牌与扣血进行质询、反驳、拉票）"
        )
        plan_rule = (
            "\n如果你想在行动前公麦提出或支持一套集体出牌方案，请填 plan_proposal（≤30字，例如「低血挂盾、高血出4号保票」「本轮全员留牌」）；"
            "若只是试探或表态没有具体方案，填 null。干扰者也可以提方案带偏节奏，但要伪装成好人视角。"
            if stage == "pre_mic"
            else ""
        )
        prompt = (
            f"现在是【{stage_desc}】，本阶段已有 {speeches_so_far} 条发言。{plan_rule}\n"
            "请决定你现在是否要举手抢麦发言（如果已说够或想保持低调可以 want_speak=false）。\n"
            '输出 JSON：{"want_speak": true/false, "urgency": 1-5整数, "emotion": "2-6字情感状态词", '
            '"speech": "25-65字自然真人插话聊天(直接接前面人的话茬，禁用破折号/冒号/书面语；不发言可留空)", "thought": "30-90字上帝视角真实内心博弈", '
            '"plan_proposal": "集体出牌方案(≤30字)或null"}'
        )

        def _val(d: Dict[str, Any]) -> Tuple[bool, str]:
            if "want_speak" not in d:
                return False, "缺少 want_speak"
            if d.get("want_speak") and not str(d.get("speech", "")).strip():
                return False, "want_speak=true 时 speech 不能为空"
            return True, ""

        res, err = self._call_json(view, prompt, validator=_val)
        if res is None:
            fb = self.fallback.decide_open_mic(view, stage, speeches_so_far)
            fb["thought"] = f"[GLM回退:{err}] {fb.get('thought', '')}"
            return fb

        plan = str(res.get("plan_proposal") or "").strip()
        if plan.lower() in ("null", "none", "无"):
            plan = ""
        return {
            "want_speak": bool(res.get("want_speak", False)),
            "urgency": max(1, min(5, int(res.get("urgency", 3)))),
            "emotion": str(res.get("emotion") or "若有所思")[:12],
            "speech": str(res.get("speech") or "").strip(),
            "thought": str(res.get("thought") or "").strip(),
            "plan_proposal": plan[:40],
        }

    def decide_action(self, view: Dict[str, Any]) -> ActionSubmission:
        hand = list(view["self"]["hand"])
        can_extra5 = 5 in hand
        prompt = (
            f"现在是第 {view['round_num']} 轮【私密行动决策阶段】。\n"
            f"重要：你{'已经从剧本知道' if view['self']['camp'] == 'saboteur' else '并不知道'}本轮事件类型，"
            f"{'请按已知事件做最优决策，但要考虑这手牌在好人眼里像不像看过剧本。' if view['self']['camp'] == 'saboteur' else '请基于剩余事件计数推算突发概率，并结合自己的血线与行动前公麦里大家讨论的集体计划做决策。'}\n"
            f"你的当前手牌列表（可重复）：{hand}。\n"
            "你可以选择：\n"
            "- hidden_card: 从你手牌中选 1 张暗置（填牌号整数 1~6），或填 null 表示不暗置；\n"
            f"- extra_card5: 是否额外直接明打 1 张 5 号强杀牌（true/false；当前手牌是否含5号: {can_extra5}；"
            "注意：如果 hidden_card=5 且 extra_card5=true，则手牌里必须至少有两张 5 号牌）。\n"
            '输出 JSON：{"hidden_card": 1-6整数或null, "extra_card5": true/false, '
            '"emotion": "2-6字情感词", "thought": "40-100字真实战术盘算"}'
        )

        def _val(d: Dict[str, Any]) -> Tuple[bool, str]:
            hc = d.get("hidden_card", None)
            ex5 = bool(d.get("extra_card5", False))
            temp = list(hand)
            if hc is not None:
                try:
                    hc_int = int(hc)
                except Exception:
                    return False, "hidden_card 必须是整数或 null"
                if hc_int not in temp:
                    return False, f"你手牌 {hand} 中没有 {hc_int} 号牌"
                temp.remove(hc_int)
            if ex5 and 5 not in temp:
                return False, f"剩余手牌 {temp} 中没有多余的 5 号牌用于额外明打"
            return True, ""

        res, err = self._call_json(view, prompt, validator=_val)
        if res is None:
            fb = self.fallback.decide_action(view)
            fb.thought = f"[GLM回退:{err}] {fb.thought}"
            return fb

        hc_val = res.get("hidden_card", None)
        return ActionSubmission(
            seat=self.seat,
            hidden_card=CardType(int(hc_val)) if hc_val is not None else None,
            extra_card5=bool(res.get("extra_card5", False)),
            thought=str(res.get("thought") or "").strip(),
            emotion=str(res.get("emotion") or "沉思落子")[:12],
        )

    def decide_saboteur_reveal(self, view: Dict[str, Any]) -> Tuple[bool, str, str, str]:
        prompt = (
            "本轮揭晓为【轻度突发事件】！你是【行动干扰者】，且尚未公示过身份。\n"
            "主持人正在询问你：是否现在公示身份，使本轮全员扣血从 1 点升级为 2 点（但你会立刻暴露成明狼）；或继续潜伏？\n"
            '输出 JSON：{"reveal": true/false, "emotion": "2-6字情感词", '
            '"speech": "若公示，说一句霸气摊牌台词(20-60字)；否则留空", "thought": "40-90字收益权衡"}'
        )
        res, err = self._call_json(view, prompt, validator=lambda d: ("reveal" in d, "缺少 reveal"))
        if res is None:
            r, th, emo, sp = self.fallback.decide_saboteur_reveal(view)
            return r, f"[GLM回退:{err}] {th}", emo, sp
        return (
            bool(res.get("reveal", False)),
            str(res.get("thought") or "").strip(),
            str(res.get("emotion") or "冷笑摊牌")[:12],
            str(res.get("speech") or "").strip(),
        )

    def decide_card_target(
        self,
        view: Dict[str, Any],
        card_type: CardType,
        valid_targets: List[int],
    ) -> Tuple[int, str, str]:
        prompt = (
            f"你打出的【{card_type.name_zh}（{card_type.short_desc}）】正在结算！\n"
            f"请从合法目标席位 {valid_targets} 中选择 1 个目标。\n"
            '输出 JSON：{"target_seat": 合法席位整数, "emotion": "2-6字情感词", "thought": "30-80字选择理由"}'
        )

        def _val(d: Dict[str, Any]) -> Tuple[bool, str]:
            try:
                t = int(d.get("target_seat"))
            except Exception:
                return False, "target_seat 必须是整数"
            if t not in valid_targets:
                return False, f"target_seat 必须在 {valid_targets} 之中"
            return True, ""

        res, err = self._call_json(view, prompt, validator=_val)
        if res is None:
            t, th, emo = self.fallback.decide_card_target(view, card_type, valid_targets)
            return t, f"[GLM回退:{err}] {th}", emo
        return (
            int(res["target_seat"]),
            str(res.get("thought") or "").strip(),
            str(res.get("emotion") or "果断出手")[:12],
        )

    def speak_solo(self, view: Dict[str, Any]) -> Tuple[str, str, str]:
        prompt = (
            f"现在是第 {view['round_num']} 轮【全员单独发言阶段】，主持人刚刚点名轮到你发言。\n"
            "请像真人坐在牌桌旁一样，顺着刚才大家的亮牌、扣血和前面玩家说过的话自然聊出你的判断与试探（严禁书面朗诵腔、禁止破折号和冒号排比）。\n"
            '输出 JSON：{"emotion": "2-6字情感状态词", "speech": "45-95字自然口语真人发言", "thought": "40-100字上帝视角真实内心OS"}'
        )
        res, err = self._call_json(
            view,
            prompt,
            validator=lambda d: (bool(str(d.get("speech", "")).strip()), "speech 不能为空"),
        )
        if res is None:
            emo, sp, th = self.fallback.speak_solo(view)
            return emo, sp, f"[GLM回退:{err}] {th}"
        return (
            str(res.get("emotion") or "冷静分析")[:12],
            str(res.get("speech") or "").strip(),
            str(res.get("thought") or "").strip(),
        )

    def decide_vote(
        self,
        view: Dict[str, Any],
        eligible_targets: List[int],
        must_vote: bool,
    ) -> Tuple[Optional[int], str, str]:
        abstain_rule = (
            "你本轮使用了 4 号权票牌（1.5票），【绝对不可弃票】！"
            if must_vote
            else "你可以投给任意合法存活目标，或填 null 表示弃票。"
        )
        prompt = (
            f"现在是第 {view['round_num']} 轮【放逐投票阶段】，主持人正催促有投票权的玩家落票。\n"
            f"合法投票目标席位：{eligible_targets}。{abstain_rule}\n"
            '输出 JSON：{"target_seat": 席位整数或null, "emotion": "2-6字情感词", "thought": "30-90字真实投票考量"}'
        )

        def _val(d: Dict[str, Any]) -> Tuple[bool, str]:
            t = d.get("target_seat", None)
            if t is None:
                if must_vote:
                    return False, "你使用了4号牌，不可弃票，必须选一个合法席位"
                return True, ""
            try:
                ti = int(t)
            except Exception:
                return False, "target_seat 必须是整数或 null"
            if ti not in eligible_targets:
                return False, f"target_seat 必须在 {eligible_targets} 中"
            return True, ""

        res, err = self._call_json(view, prompt, validator=_val)
        if res is None:
            t, th, emo = self.fallback.decide_vote(view, eligible_targets, must_vote)
            return t, f"[GLM回退:{err}] {th}", emo
        t_val = res.get("target_seat", None)
        return (
            int(t_val) if t_val is not None else None,
            str(res.get("thought") or "").strip(),
            str(res.get("emotion") or "果断落票")[:12],
        )
