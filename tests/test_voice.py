"""MiniMax Voice Design、TTS 合成、限流重试、情感映射与磁盘缓存单元测试。"""
from __future__ import annotations

import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from voice.minimax_tts import (
    VoiceRegistry,
    design_voice,
    map_emotion_to_minimax,
    sanitize_tts_text,
    synthesize,
)


class TestMiniMaxVoice(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = Path(tempfile.mkdtemp(prefix="ua_voice_test_"))

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def test_emotion_mapping_and_sanitize(self):
        self.assertEqual(map_emotion_to_minimax("意味深长地笑"), "happy")
        self.assertEqual(map_emotion_to_minimax("犀利质问"), "angry")
        self.assertEqual(map_emotion_to_minimax("高度戒备"), "fearful")
        self.assertEqual(map_emotion_to_minimax("恍然大悟"), "surprised")
        self.assertEqual(map_emotion_to_minimax("冷静推演"), "calm")
        self.assertEqual(sanitize_tts_text("第一句；第二句\n第三句"), "第一句，第二句，第三句")

    def test_design_voice_hex_decode_and_rate_limit_retry(self):
        fake_audio = b"ID3\x03\x00" + b"\x11\x22" * 80
        resp_1002 = MagicMock()
        resp_1002.json.return_value = {"base_resp": {"status_code": 1002, "status_msg": "rate limit"}}
        resp_ok = MagicMock()
        resp_ok.json.return_value = {
            "voice_id": "ua_fox_v1",
            "trial_audio": fake_audio.hex(),
            "base_resp": {"status_code": 0, "status_msg": "success"},
        }

        with patch("voice.minimax_tts.requests.post", side_effect=[resp_1002, resp_ok]) as mock_post, patch(
            "voice.minimax_tts.time.sleep", return_value=None
        ):
            vid, audio_bytes = design_voice(
                prompt="温润青年男声",
                preview_text="测试预览台词",
                voice_id="ua_fox_v1",
                api_key="dummy_mmx_key",
            )

        self.assertEqual(vid, "ua_fox_v1")
        self.assertEqual(audio_bytes, fake_audio)
        self.assertEqual(mock_post.call_count, 2)

    def test_synthesize_speed_1_1_and_disk_cache_hit(self):
        fake_mp3 = b"ID3\x04\x00" + b"\xaa\xbb" * 100
        resp_ok = MagicMock()
        resp_ok.json.return_value = {
            "data": {"audio": fake_mp3.hex()},
            "extra_info": {"audio_length": 4320, "usage_characters": 28},
            "base_resp": {"status_code": 0, "status_msg": "success"},
        }

        with patch("voice.minimax_tts.requests.post", return_value=resp_ok) as mock_post:
            r1 = synthesize(
                "各位听我分析一下血线。",
                "ua_calculator_v1",
                speed=1.1,
                emotion="calm",
                api_key="dummy_mmx_key",
                cache_dir=self.tmp_dir,
            )
            r2 = synthesize(
                "各位听我分析一下血线。",
                "ua_calculator_v1",
                speed=1.1,
                emotion="calm",
                api_key="dummy_mmx_key",
                cache_dir=self.tmp_dir,
            )

        self.assertFalse(r1["cached"])
        self.assertTrue(r2["cached"])
        self.assertEqual(r1["duration_ms"], 4320)
        self.assertEqual(r2["duration_ms"], 4320)
        self.assertEqual(r1["audio_bytes"], fake_mp3)
        self.assertEqual(r2["audio_bytes"], fake_mp3)
        self.assertEqual(mock_post.call_count, 1)

    def test_voice_registry_has_9_roles_and_fallback(self):
        reg = VoiceRegistry()
        items = reg.list_public()
        self.assertEqual(len(items), 9)
        ids = {x["id"] for x in items}
        self.assertIn("host", ids)
        self.assertIn("calculator", ids)
        self.assertIn("fox", ids)
        vid, _ = reg.get_active_voice_id("calculator")
        self.assertTrue(bool(vid))


if __name__ == "__main__":
    unittest.main()
