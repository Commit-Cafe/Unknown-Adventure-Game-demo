# -*- coding: utf-8 -*-
"""
pre_push_secret_scan.py — 推送前密钥扫描（只读，不修改任何文件）。
直接从 git 暂存区对象读取将要上传的字节，对每个文件做两类检查：
  1) 精确匹配本机已知密钥（.glm_key / .minimax_key 的实际值）
  2) 正则匹配常见密钥形态（智谱、OpenAI、JWT、AWS、GitHub、私钥块等）
命中任一项即以非零退出码中止推送。
用法：python tools/pre_push_secret_scan.py
"""
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# 仅用于比对的本地密钥文件（绝不打印其内容）
KEY_FILES = [ROOT / ".glm_key", ROOT / ".minimax_key", ROOT.parent / "voicestudio-video" / ".minimax_key"]

PATTERNS = {
    "zhipu_key": re.compile(r"\b[0-9a-f]{32}\.[A-Za-z0-9]{16}\b"),
    "openai_key": re.compile(r"\bsk-[A-Za-z0-9]{20,}\b"),
    "jwt": re.compile(r"\beyJ[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{10,}\b"),
    "aws_access_key": re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    "github_token": re.compile(r"\b(ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{36}\b|\bgithub_pat_[A-Za-z0-9_]{22,}\b"),
    "private_key_block": re.compile(r"-----BEGIN (RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----"),
    "minimax_key": re.compile(r"\beyJ[A-Za-z0-9_-]{40,}\b"),
    "generic_long_hex_secret": re.compile(r"(?i)(api[_-]?key|secret|password|token)\s*[:=]\s*['\"][0-9a-zA-Z._-]{24,}['\"]"),
}

# 明显安全的占位/示例，不算泄露
ALLOW = re.compile(r"^(|your_|<|xxx|XXX|sk-xxxx|填写|TODO)")


def staged_files() -> list:
    out = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True).stdout
    return [p.decode("utf-8") for p in out.split(b"\0") if p]


def staged_bytes(path: str) -> bytes:
    r = subprocess.run(["git", "show", f":{path}"], cwd=ROOT, capture_output=True)
    return r.stdout if r.returncode == 0 else b""


def load_local_secrets() -> list:
    secrets = []
    for kf in KEY_FILES:
        if kf.is_file():
            v = kf.read_text(encoding="utf-8", errors="ignore").strip()
            if len(v) >= 16:
                secrets.append((kf.name, v))
    return secrets


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

    files = staged_files()
    secrets = load_local_secrets()
    print(f"[scan] staged files: {len(files)} | local secret values loaded for exact match: {len(secrets)}")

    leaks = []
    for f in files:
        data = staged_bytes(f)
        if not data:
            continue
        # 1) 精确匹配本机真实密钥
        for name, val in secrets:
            if val.encode("utf-8") in data:
                leaks.append((f, f"EXACT match with local {name}"))
        # 2) 模式匹配
        text = data.decode("utf-8", errors="ignore")
        for pname, pat in PATTERNS.items():
            for m in pat.finditer(text):
                snippet = m.group(0)
                if ALLOW.search(snippet):
                    continue
                leaks.append((f, f"{pname}: {snippet[:6]}…{snippet[-4:]} ({len(snippet)} chars)"))

    if leaks:
        print("\n[ABORT] secrets detected in staged content:")
        for f, why in leaks:
            print(f"  - {f}: {why}")
        return 1

    print("[ok] no secrets found in staged content.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
