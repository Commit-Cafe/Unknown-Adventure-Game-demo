"""对局复盘战报（Markdown）与视频编导分镜脚本（Storyboard JSON）导出器。"""
from __future__ import annotations

from typing import Any, Dict, List

from engine.models import GameState


def estimate_shot_duration_sec(text: str, kind: str) -> float:
    """按中文口播语速（约 4.5 字/秒）与镜头类型估算视频分镜建议时长。"""
    char_len = len((text or "").strip())
    if kind in ("pre_mic", "solo_speech", "post_mic"):
        return round(max(3.0, min(18.0, char_len / 4.5 + 1.2)), 1)
    if kind in ("reveal", "skill", "elimination", "vote", "game_over"):
        return round(max(3.5, min(10.0, char_len / 6.0 + 2.0)), 1)
    return round(max(2.5, min(8.0, char_len / 7.0 + 1.5)), 1)


def export_game_json(state: GameState, god_view: bool = True) -> Dict[str, Any]:
    """导出完整对局状态 JSON（支持上帝视角或探险者脱敏视角）。"""
    return {
        "game_id": state.game_id,
        "seed": state.seed,
        "round_num": state.round_num,
        "phase": state.phase.value,
        "phase_zh": state.phase.label_zh,
        "winner": state.winner,
        "win_reason": state.win_reason,
        "deck_remaining": len(state.action_deck),
        "discard_count": len(state.discard_pile),
        "action_saboteur_skill_used": state.action_saboteur_skill_used,
        "event_deck": (
            [{"round": i + 1, "event": e.value, "event_zh": e.label_zh} for i, e in enumerate(state.event_deck)]
            if god_view
            else [
                {
                    "round": i + 1,
                    "event": e.value if (i + 1 < state.round_num or (i + 1 == state.round_num and state.current_round_revealed)) else "unknown",
                    "event_zh": e.label_zh if (i + 1 < state.round_num or (i + 1 == state.round_num and state.current_round_revealed)) else "未知任务",
                }
                for i, e in enumerate(state.event_deck)
            ]
        ),
        "remaining_event_counts": state.remaining_event_counts(include_current=not state.current_round_revealed),
        "players": [
            state.players[s].to_god_dict() if god_view else state.players[s].to_public_dict()
            for s in range(1, 9)
        ],
        "round_summaries": [r.to_dict() for r in state.round_summaries],
        "beats": [b.to_dict(god_view=god_view) for b in state.beats],
    }


def export_storyboard_json(state: GameState) -> Dict[str, Any]:
    """
    导出专供后期视频制作（录屏剪辑 / Remotion / 配音字幕）的分镜脚本 JSON。
    始终使用上帝视角，保留全部内心独白、推荐机位、音效 Cue 与高光切片点。
    """
    cast = []
    for s in range(1, 9):
        p = state.players[s]
        cast.append({
            "seat": p.seat,
            "name": p.name,
            "codename": p.persona.codename,
            "archetype": p.persona.archetype,
            "accent_color": p.persona.accent_color,
            "avatar_motif": p.persona.avatar_motif,
            "role": p.role.value,
            "role_zh": p.role.label_zh,
            "camp": p.role.camp,
            "final_alive": p.alive,
            "final_hp": p.hp,
        })

    shots: List[Dict[str, Any]] = []
    highlights: List[Dict[str, Any]] = []
    cursor_sec = 0.0

    for b in state.beats:
        dur = estimate_shot_duration_sec(b.public_text, b.kind)
        shot = {
            "shot_id": b.beat_id,
            "start_sec": round(cursor_sec, 1),
            "duration_sec": dur,
            "round": b.round_num,
            "phase": b.phase,
            "kind": b.kind,
            "camera": b.camera,
            "focus_seats": list(b.focus_seats),
            "speaker_seat": b.speaker_seat,
            "speaker_name": f"{b.speaker_seat}号玩家" if b.speaker_seat else "系统旁白",
            "emotion": b.emotion,
            "subtitle": b.public_text,
            "god_inner_os": b.thought,
            "table_links": list(b.links),
            "variety_caption": b.highlight,
            "sfx_cue": b.sfx_cue,
            "audio_url": b.payload.get("audio_url"),
            "voice_persona": b.payload.get("voice_persona"),
            "voice_speed": b.payload.get("voice_speed"),
        }
        shots.append(shot)
        if b.highlight:
            highlights.append({
                "shot_id": b.beat_id,
                "start_sec": round(cursor_sec, 1),
                "round": b.round_num,
                "caption": b.highlight,
                "summary": b.public_text[:80],
            })
        cursor_sec += dur

    return {
        "title": f"《未知探险》8-AI 高能博弈局 #{state.game_id}",
        "game_id": state.game_id,
        "seed": state.seed,
        "estimated_total_sec": round(cursor_sec, 1),
        "winner": state.winner,
        "win_reason": state.win_reason,
        "event_sequence": [
            {"round": i + 1, "event": e.value, "event_zh": e.label_zh}
            for i, e in enumerate(state.event_deck)
        ],
        "cast": cast,
        "highlights": highlights,
        "shots": shots,
    }


def export_markdown_report(state: GameState, god_view: bool = True) -> str:
    """导出结构化复盘战报 + 视频编导剪辑提纲（Markdown）。"""
    lines: List[str] = []
    view_label = "上帝视角完整复盘" if god_view else "探险者视角观战复盘"
    lines.append(f"# 《未知探险》对局战报与编导脚本（{view_label}）")
    lines.append("")
    lines.append(f"- **对局编号**：`{state.game_id}`（随机种子：`{state.seed}`）")
    if state.winner:
        win_zh = "探险者阵营" if state.winner == "explorer" else "干扰者阵营"
        lines.append(f"- **最终结果**：**{win_zh}获胜** — {state.win_reason}")
    else:
        lines.append(f"- **当前进度**：第 {state.round_num} 轮 · {state.phase.label_zh}")

    if god_view:
        seq = " → ".join(f"R{i+1} {e.label_zh}" for i, e in enumerate(state.event_deck))
        lines.append(f"- **8 轮任务顺序**：{seq}")

    lines.append("")
    lines.append("## 一、8 名 AI 演员表与终局状态")
    lines.append("")
    if god_view:
        lines.append("| 席位 | 性格人设 | 真实身份 | 最终状态 | 剩余体力 |")
        lines.append("|---|---|---|---|---:|")
        for s in range(1, 9):
            p = state.players[s]
            status = "存活" if p.alive else f"第{p.eliminated_round}轮出局({'体力归零' if p.eliminated_reason == 'hp_zero' else '投票放逐'})"
            lines.append(f"| {p.name} | {p.persona.codename}（{p.persona.archetype}） | **{p.role.label_zh}** | {status} | {p.hp} |")
    else:
        lines.append("| 席位 | 性格人设 | 公开身份 | 当前状态 | 剩余体力 |")
        lines.append("|---|---|---|---|---:|")
        for s in range(1, 9):
            p = state.players[s]
            vis = p.role.label_zh if p.public_revealed_role else "未知"
            status = "存活" if p.alive else f"第{p.eliminated_round}轮出局"
            lines.append(f"| {p.name} | {p.persona.codename} | {vis} | {status} | {p.hp} |")

    # 高光名场面清单（方便编导剪辑片头钩子）
    highlights = [b for b in state.beats if b.highlight]
    if highlights:
        lines.append("")
        lines.append("## 二、导演高光名场面（推荐剪辑切片）")
        lines.append("")
        for h in highlights:
            lines.append(f"- **第 {h.round_num} 轮 · Shot #{h.beat_id}** `{h.camera}` — {h.highlight}")

    lines.append("")
    lines.append("## 三、逐轮分镜与对局实录")
    current_r = 0
    for b in state.beats:
        if b.round_num != current_r:
            current_r = b.round_num
            lines.append("")
            lines.append(f"### 第 {current_r} 轮")
            lines.append("")

        bd = b.to_dict(god_view=god_view)
        cam_tag = f"`机位:{bd['camera']}`"
        sfx_tag = f" `音效:{bd['sfx_cue']}`" if bd.get("sfx_cue") else ""
        emo_tag = f" **`[{bd['emotion']}]`**" if bd.get("emotion") else ""
        hl_tag = f" — **{bd['highlight']}**" if bd.get("highlight") else ""

        lines.append(f"**#{bd['beat_id']} {bd['title']}**{emo_tag} ({cam_tag}{sfx_tag}){hl_tag}")
        lines.append(f"> {bd['public_text']}")
        if god_view and bd.get("thought"):
            thought_clean = bd["thought"].replace("\n", " / ")
            lines.append(f"> *🧠 [内心博弈 OS]*：{thought_clean}")
        lines.append("")

    return "\n".join(lines)
