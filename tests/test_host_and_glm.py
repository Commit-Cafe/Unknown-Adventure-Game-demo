"""主持人控场流程、6阶段观众进度追踪与 GLM 客户端容错单元测试。"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agents.director import GameDirector
from agents.glm_agent import GLMTelemetry, call_glm_json, extract_json_object
from agents.host_agent import MockHostAgent
from agents.mock_agent import MockHighIQAgent
from engine.game_engine import UnknownAdventureEngine
from engine.models import EventType, Phase


class TestHostAndGLM(unittest.TestCase):
    def test_host_drives_all_stages_and_order_in_emergency_round(self):
        eng = UnknownAdventureEngine(seed=7777)
        eng.state.event_deck[0] = EventType.MILD  # 确保第 1 轮走完整 6 阶段
        agents = {s: MockHighIQAgent(seat=s, seed=7777) for s in range(1, 9)}
        director = GameDirector(
            engine=eng,
            agents=agents,
            host=MockHostAgent(),
            pre_mic_limit=4,
            post_mic_limit=4,
        )

        # 第 1 拍必为主持人开场宣布行动前公麦
        beats1 = director.step()
        self.assertEqual(len(beats1), 1)
        self.assertEqual(beats1[0].kind, "host")
        self.assertIn("行动前公麦", beats1[0].public_text)
        prog = director.get_progress()
        self.assertEqual(prog["phase"], "pre_open_mic")
        self.assertTrue(bool(prog["next_hint"]))

        # 跑完第 1 轮直到进入第 2 轮或终局
        safety = 0
        while eng.state.round_num == 1 and not director.is_finished and safety < 60:
            director.step()
            safety += 1

        r1_hosts = [b for b in eng.state.beats if b.round_num == 1 and b.kind == "host"]
        titles = " | ".join(b.title for b in r1_hosts)
        self.assertIn("开场", titles)
        self.assertIn("收麦进入暗置", titles)
        self.assertIn("单独发言点名", titles)
        self.assertIn("投票前公麦", titles)
        self.assertIn("正式唱票", titles)

    def test_extract_json_handles_fences_and_noise(self):
        raw = '思考完毕：\n```json\n{"emotion": "冷静", "speech": "我投3号"}\n```'
        parsed = extract_json_object(raw)
        self.assertEqual(parsed["emotion"], "冷静")
        self.assertEqual(parsed["speech"], "我投3号")

    def test_call_glm_json_supports_reasoning_content_and_429_retry(self):
        tele = GLMTelemetry()
        resp_429 = MagicMock(status_code=429, text="rate limited")
        resp_ok = MagicMock(status_code=200)
        resp_ok.json.return_value = {
            "choices": [
                {
                    "message": {
                        "content": "",
                        "reasoning_content": '{"emotion":"笃定","speech":"测试通过"}',
                    }
                }
            ],
            "usage": {"prompt_tokens": 120, "completion_tokens": 40},
        }

        with patch("agents.glm_agent.requests.post", side_effect=[resp_429, resp_ok]), patch(
            "agents.glm_agent.time.sleep", return_value=None
        ):
            parsed, err = call_glm_json(
                base_url="https://open.bigmodel.cn/api/coding/paas/v4",
                api_key="dummy_key",
                model="glm-4.7-flash",
                messages=[{"role": "user", "content": "hi"}],
                telemetry=tele,
            )

        self.assertEqual(err, "")
        self.assertIsNotNone(parsed)
        self.assertEqual(parsed["speech"], "测试通过")
        stats = tele.to_dict()
        self.assertEqual(stats["calls_ok"], 1)
        self.assertEqual(stats["prompt_tokens"], 120)

    def test_call_glm_json_401_fails_fast_and_records_telemetry(self):
        tele = GLMTelemetry()
        resp_401 = MagicMock(status_code=401, text='{"error":"invalid key"}')
        with patch("agents.glm_agent.requests.post", return_value=resp_401):
            parsed, err = call_glm_json(
                base_url="https://open.bigmodel.cn/api/coding/paas/v4",
                api_key="bad_key",
                model="glm-4.7-flash",
                messages=[{"role": "user", "content": "hi"}],
                telemetry=tele,
            )
        self.assertIsNone(parsed)
        self.assertIn("401", err)
        stats = tele.to_dict()
        self.assertEqual(stats["fallback_count"], 1)
        self.assertIn("401", stats["last_error"])


if __name__ == "__main__":
    unittest.main()
