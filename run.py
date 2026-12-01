# -*- coding: utf-8 -*-
"""《未知探险》一键启动入口（默认启动 Web 演播台，支持 --cli 命令行直接跑完一局）。"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agents.director import GameDirector
from agents.glm_agent import GLMPlayerAgent, GLMTelemetry
from agents.host_agent import GLMHostAgent, MockHostAgent
from agents.mock_agent import MockHighIQAgent
from engine.game_engine import UnknownAdventureEngine
from engine.replay import export_markdown_report, export_storyboard_json
from server.app import load_saved_api_key, run_server


def run_cli(args: argparse.Namespace) -> None:
    engine = UnknownAdventureEngine(seed=args.seed)
    agents = {}
    api_key = load_saved_api_key()
    telemetry = GLMTelemetry()

    for seat in range(1, 9):
        if args.mode == "glm":
            agents[seat] = GLMPlayerAgent(
                seat=seat,
                api_key=api_key,
                model=args.model,
                endpoint_mode=args.endpoint,
                fallback_seed=engine.seed,
                telemetry=telemetry,
            )
        else:
            agents[seat] = MockHighIQAgent(seat=seat, seed=engine.seed)

    host = (
        GLMHostAgent(api_key=api_key, model=args.model, endpoint_mode=args.endpoint, telemetry=telemetry)
        if args.mode == "glm"
        else MockHostAgent()
    )

    def _printer(beat):
        emo = f" [{beat.emotion}]" if beat.emotion else ""
        print(f"[R{beat.round_num} #{beat.beat_id:02d}] {beat.title}{emo}")
        print(f"  {beat.public_text}")
        if beat.highlight:
            print(f"  >>> {beat.highlight}")
        if beat.thought:
            print(f"  (内心博弈) {beat.thought.splitlines()[0]}")

    director = GameDirector(engine=engine, agents=agents, host=host, on_beat=_printer)
    director.run_to_end()

    out_dir = ROOT / "replays"
    out_dir.mkdir(exist_ok=True)
    gid = engine.state.game_id
    md_path = out_dir / f"{gid}_report.md"
    sb_path = out_dir / f"{gid}_storyboard.json"
    md_path.write_text(export_markdown_report(engine.state, god_view=True), encoding="utf-8")
    sb_path.write_text(json.dumps(export_storyboard_json(engine.state), ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n对局已结束，战报已保存至：{md_path}")
    print(f"视频分镜 JSON 已保存至：{sb_path}")
    if args.mode == "glm":
        print(f"GLM 统计：{telemetry.to_dict()}")


def main() -> None:
    parser = argparse.ArgumentParser(description="《未知探险》8-AI 对局演播台")
    parser.add_argument("--host", default="127.0.0.1", help="监听地址（默认 127.0.0.1）")
    parser.add_argument("--port", type=int, default=8765, help="监听端口（默认 8765）")
    parser.add_argument("--cli", action="store_true", help="命令行模式直接模拟一局并导出战报与分镜")
    parser.add_argument("--mode", choices=["mock", "glm"], default="mock", help="CLI 模式下的 AI 类型")
    parser.add_argument("--model", default="glm-4.7", help="GLM 模型名")
    parser.add_argument("--endpoint", choices=["coding", "std"], default="coding", help="GLM 端点类型")
    parser.add_argument("--seed", type=int, default=None, help="随机种子（留空则全随机）")
    args = parser.parse_args()

    if args.cli:
        run_cli(args)
    else:
        run_server(host=args.host, port=args.port)


if __name__ == "__main__":
    main()
