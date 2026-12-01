"""端到端 20 局完整对局模拟压力测试与复盘/分镜导出验证。"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agents.director import GameDirector
from agents.mock_agent import MockHighIQAgent
from engine.game_engine import UnknownAdventureEngine
from engine.models import Phase
from engine.replay import export_markdown_report, export_storyboard_json


class TestEndToEndSimulation(unittest.TestCase):
    def test_20_full_games_complete_cleanly(self):
        winners = {"explorer": 0, "saboteur": 0}
        for i in range(20):
            seed = 5000 + i
            eng = UnknownAdventureEngine(seed=seed)
            agents = {s: MockHighIQAgent(seat=s, seed=seed) for s in range(1, 9)}
            director = GameDirector(engine=eng, agents=agents, pre_mic_limit=3, post_mic_limit=3)
            director.run_to_end(max_steps=400)

            self.assertEqual(eng.state.phase, Phase.GAME_OVER, f"seed={seed} 未正常终局")
            self.assertIn(eng.state.winner, ("explorer", "saboteur"))
            winners[eng.state.winner] += 1

            # 校验发言都带有情感词和内心 OS
            speech_beats = [b for b in eng.state.beats if b.kind in ("pre_mic", "solo_speech", "post_mic")]
            self.assertGreater(len(speech_beats), 5)
            for b in speech_beats:
                self.assertTrue(bool(b.emotion), f"发言缺少情感词: beat #{b.beat_id}")
                self.assertTrue(bool(b.public_text))
                self.assertTrue(bool(b.thought))

            # 校验分镜 JSON 与 Markdown 战报导出
            if i == 0:
                sb = export_storyboard_json(eng.state)
                self.assertEqual(len(sb["cast"]), 8)
                self.assertGreater(len(sb["shots"]), 10)
                self.assertGreater(sb["estimated_total_sec"], 30.0)
                md = export_markdown_report(eng.state, god_view=True)
                self.assertIn("8 名 AI 演员表", md)
                self.assertIn("内心博弈 OS", md)

        # 确认双阵营在 20 局里都有统计记录（至少总计 20 局）
        self.assertEqual(winners["explorer"] + winners["saboteur"], 20)


if __name__ == "__main__":
    unittest.main()
