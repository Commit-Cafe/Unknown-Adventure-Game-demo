# -*- coding: utf-8 -*-
"""
一键通过 MiniMax Voice Design API 为 8 套人设 + 1 名主持人定制专属声线，
保存 voice_id 至 voice/voices.json，并生成 1.1 倍速试听音频到 voice/previews/<id>.mp3。

用法：
    python voice/design_voices.py                  # 为所有尚未定制 voice_id 的角色生成专属声线
    python voice/design_voices.py --only fox       # 仅单独重做某个角色的声线
    python voice/design_voices.py --regenerate     # 全部重新定制 9 条声线
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from voice.minimax_tts import (
    DEFAULT_SPEED,
    PREVIEW_DIR,
    VoiceRegistry,
    design_voice,
    resolve_minimax_api_key,
    synthesize,
)


def main() -> None:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

    parser = argparse.ArgumentParser(description="使用 MiniMax Voice Design 定制 8+1 专属声线，或基于系统音色生成 1.1x 试听音频")
    parser.add_argument("--only", default="", help="只处理指定角色 ID（如 calculator / hunter / fox / host）")
    parser.add_argument("--regenerate", action="store_true", help="即使已有 voice_id 也强制重新定制")
    parser.add_argument("--previews-only", action="store_true", help="跳过 Voice Design，使用当前生效音色生成 1.1x 试听音频")
    parser.add_argument("--speed", type=float, default=DEFAULT_SPEED, help="试听与激活语速（默认 1.1）")
    args = parser.parse_args()

    key = resolve_minimax_api_key()
    if not key:
        sys.exit("错误：未找到 MiniMax API Key（请设置 MINIMAX_API_KEY 或创建 .minimax_key）。")

    reg = VoiceRegistry()
    PREVIEW_DIR.mkdir(parents=True, exist_ok=True)
    all_entries = reg.list_public()

    targets = [e for e in all_entries if not args.only or e["id"] == args.only]
    if not targets:
        valid = ", ".join(e["id"] for e in all_entries)
        sys.exit(f"未找到角色 '{args.only}'，可选值：{valid}")

    for idx, item in enumerate(targets, 1):
        pid = item["id"]
        if args.previews_only:
            vid = item["voice_id"]
            print(f"[{idx}/{len(targets)}] 正在合成 {pid}（{item['label']} · {vid}）1.1x 试听...", flush=True)
            t0 = time.monotonic()
            synth_res = synthesize(
                text=item["preview_text"],
                voice_id=vid,
                speed=args.speed,
                emotion="calm",
                pitch=int(item.get("pitch") or 0),
                api_key=key,
                use_cache=False,
            )
            preview_name = f"{pid}.mp3"
            (PREVIEW_DIR / preview_name).write_bytes(synth_res["audio_bytes"])
            ms = int((time.monotonic() - t0) * 1000)
            print(f"    OK 时长={(synth_res['duration_ms'] / 1000):.1f}s | 耗时 {ms}ms -> previews/{preview_name}", flush=True)
            time.sleep(0.5)
            continue

        if item["is_custom"] and not args.regenerate and not args.only:
            print(f"[{idx}/{len(targets)}] 跳过 {pid}（{item['label']}），已有定制 voice_id={item['voice_id']}")
            continue

        custom_id = f"ua_{pid}_v1"
        print(f"[{idx}/{len(targets)}] 正在设计 {pid}（{item['label']} · {item['gender']}）...", flush=True)
        t0 = time.monotonic()
        vid, trial_bytes = design_voice(
            prompt=item["prompt"],
            preview_text=item["preview_text"],
            voice_id=custom_id if not args.regenerate else f"ua_{pid}_{int(time.time()) % 10000}",
            api_key=key,
        )
        # 用 1.1 倍速做一次真实 TTS 合成：既按 MiniMax 规范激活音色，又生成准确的 1.1x 试听文件
        synth_res = synthesize(
            text=item["preview_text"],
            voice_id=vid,
            speed=args.speed,
            emotion="calm",
            pitch=int(item.get("pitch") or 0),
            api_key=key,
            use_cache=False,
        )
        preview_name = f"{pid}.mp3"
        (PREVIEW_DIR / preview_name).write_bytes(synth_res["audio_bytes"] or trial_bytes)
        reg.set_custom_voice_id(pid, vid, preview_file=preview_name)
        ms = int((time.monotonic() - t0) * 1000)
        print(
            f"    OK voice_id={vid} | 1.1x 时长={(synth_res['duration_ms'] / 1000):.1f}s | 耗时 {ms}ms -> previews/{preview_name}",
            flush=True,
        )
        time.sleep(1.0)

    print("\n全部声线定制完成，配置已写入 voice/voices.json。")


if __name__ == "__main__":
    main()
