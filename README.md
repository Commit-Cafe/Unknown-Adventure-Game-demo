# 未知探险 · 8-AI 高能博弈演播台

> 一档可以「看」的 AI 推理综艺：8 名 GLM 大模型玩家 + 1 名 AI 主持人，围绕**信息差**展开非对称阵营博弈，配备 **MiniMax 角色语音**、**Three.js 3D 演播室**与 **1～8 人真人联机模式**。
>
> 规则依据芒果 TV《名侦探学院 · 未知探险》逐帧核准，所有边界细则已补全锁定。

![Python](https://img.shields.io/badge/Python-3.10%2B-3776ab) ![Three.js](https://img.shields.io/badge/Three.js-r16-000000) ![License](https://img.shields.io/badge/License-MIT-green) ![Tests](https://img.shields.io/badge/Tests-28%20passed-brightgreen) ![Release](https://img.shields.io/badge/Release-v1.0.0-blue)

---

## 🎬 3 分钟看懂规则

[![《未知探险》游戏规则说明视频](docs/media/rules-demo-poster.jpg)](https://github.com/Commit-Cafe/Unknown-Adventure-Game-demo/releases/download/v1.0.0/unknown-adventure-rules.mp4)

<p align="center">
  <a href="https://github.com/Commit-Cafe/Unknown-Adventure-Game-demo/releases/download/v1.0.0/unknown-adventure-rules.mp4"><b>▶ 观看视频</b></a>
  &nbsp;·&nbsp;
  <a href="https://github.com/Commit-Cafe/Unknown-Adventure-Game-demo/releases/tag/v1.0.0">Release 下载（含 SRT 字幕）</a>
  &nbsp;·&nbsp;
  <a href="docs/规则书.md">文字版规则书</a>
</p>

> 1920×1080 · 2 分 58 秒 · 中文配音 + 字幕。点击上方封面即可在线播放。
>
> **章节**：0:00 开场钩子 · 0:13 阵营与资源 · 0:26 核心信息差 · 0:44 一轮六步 · 0:59 八轮任务配置 · 1:20 1～3 号牌 · 1:37 4～6 号牌 · 1:56 投票与出局 · 2:12 体力账 · 2:29 胜负判定

---

## 一、为什么值得一看

| 亮点 | 说明 |
|---|---|
| **真正的信息差博弈** | 只有 2 名干扰者提前看穿全部 8 轮任务顺序；6 名探险者只能靠剩余事件概率与对手出牌行为反推。出牌纪律、身份保密与人格一致性全部写入 AI 提示词，并由确定性裁判引擎强制执行 |
| **严格视角隔离** | `build_player_view` 保证每个 AI/真人只能看到自己合法可见的信息；探险者永远拿不到他人手牌、私查结果与未来事件 |
| **会控场的 AI 主持人** | 开轮串场、公麦中场维持秩序并汇总「集体出牌计划提案」、果断收麦、点名单独发言顺位、公布有票名单与 1.5 票权重 |
| **真人感角色语音** | 8 套人设 + 主持人各配专属 MiniMax 声线（1.1x 语速、情感词驱动 emotion 参数），**单独发言播完才进入下一位** |
| **像真人的聊天口吻** | 禁用破折号/冒号排比/书面腔，每人绑定真实口头禅与真人示范句；脑子算得极深，嘴上像牌桌随口聊出来 |
| **2D / 3D 双演播室** | 2D 浅色极简牌桌 + Three.js 精修 3D 演播厅（差异化角色配饰、动态表情、实体翻牌、3D 战术弧线、6 号翡翠护盾穹顶、电影感导演运镜），一键切换 |
| **真人也能上桌** | 房间大厅支持 1～8 名真人入座（局域网多设备 `/play` 或同机热座），空位由 AI 自动补齐 |
| **为做视频而生** | 16:9 录屏纯净模式、上帝/探险者视角一键切换、历史分镜回放、一键导出 Markdown 战报与 `storyboard.json` 视频分镜 |

---

## 二、5 分钟快速开始

### 环境要求
- Python **3.10+**
- 无需 Node.js、无需构建工具（前端为原生 ES Module，Three.js 已内置）

### 安装与启动
```bash
git clone https://github.com/Commit-Cafe/Unknown-Adventure-Game-demo.git
cd Unknown-Adventure-Game-demo
pip install -r requirements.txt
python run.py
```
浏览器打开 **http://127.0.0.1:8765** 即可。不配置任何 Key 时默认以**离线高能策略 AI**运行，可直接体验完整流程。

### 配置大模型与语音（可选）
```bash
cp .env.example .env      # 填入 GLM_API_KEY / MINIMAX_API_KEY
```
也可以直接在 Web 界面 **「设置 / 新局」** 中填写：
- **GLM API Key**：在 [open.bigmodel.cn](https://open.bigmodel.cn) 控制台生成；端点选 `GLM Coding Plan`（订阅制）或 `智谱标准 API`（按量）；默认模型 `glm-4.7`，内置 `thinking: disabled` 快速响应（实测单次 ~1.2s）
- **MiniMax API Key**：用于角色语音；未配置时自动静默降级为纯文本推进

Key 默认保存到项目根目录 `.glm_key` / `.minimax_key`，**已被 `.gitignore` 忽略，绝不会被提交**。

---

## 三、怎么玩

### 3.1 纯观战（最常见）
1. 顶栏点击 **「下一步」** 或 **「自动播放」**
2. 用 **「上帝视角 / 探险者视角」** 切换是否看到身份与 AI 内心博弈
3. 用 **「2D 牌桌 / 3D 演播室」** 切换呈现方式
4. 点击 **「16:9 录屏」** 进入纯净录制模式：`Space` 单步、`P` 自动/暂停、`G` 切视角、`Esc` 退出

### 3.2 真人上桌
1. 顶栏 **「真人模式」** → **「创建真人房间」**（选择空位由 GLM 或离线 AI 补齐）
2. 好友用手机/电脑打开 **`http://<你的局域网IP>:8765/play`** 输入房间码加入；或点 **「+ 添加本地真人玩家」** 同机多开
3. **「随机抽号并开始真人对局」**：所有人随机分到 1～8 号秘密席位
4. 每位真人在自己的 `/play` 页面查看**专属身份、手牌、干扰者机密情报**并完成公麦发言、暗置行动牌、选目标、单独发言、投票

> 真人页面默认开启防偷窥，可点 **「防偷窥：隐藏身份」** 遮挡敏感信息。

### 3.3 命令行跑一局
```bash
python run.py --cli --mode mock --seed 20261202   # 离线 AI，秒出完整战报
python run.py --cli --mode glm                     # 真实 GLM 对局
```
战报与视频分镜自动保存在 `replays/`。

---

## 四、游戏规则速览

| 项目 | 内容 |
|---|---|
| 阵营 | **6 探险者** vs **2 干扰者**（语言干扰者 + 行动干扰者） |
| 核心信息差 | 干扰者互知队友并**提前掌握全部 8 轮任务顺序**；探险者不知情 |
| 资源 | 每人 **5 体力**、开局 **4 张行动牌**；牌库 6 种 × 10 张 = 60 张 |
| 任务 | 8 轮：安全 ×4、轻度 ×2（全员 -1）、中度 ×1（出牌 -1 / 未出 -2）、重度 ×1（全员 -2） |
| 行动牌 | 1 号暗查 / 2 号险抽 / 3 号邻击 / 4 号权票（1.5 票不可弃）/ 5 号强杀（无视 6 号，可额外明打）/ 6 号防护（提前暗置全额免伤） |
| 单轮流程 | 行动前公麦 → 暗置行动牌 → 公布与结算 → 全员单独发言 → （突发轮）投票前公麦 → 投票淘汰 |
| 胜负 | 任一阵营全灭对方胜；全员出局判干扰者胜；8 轮结束存活多者胜，**持平探险者胜** |

完整规则见 **[docs/规则书.md](docs/规则书.md)**，游玩与视频制作流程见 **[docs/流程书.md](docs/流程书.md)**。

---

## 五、8 名 AI 玩家

| 人设 | 风格 | 口头禅 | 声线 |
|---|---|---|---|
| 精密算师 | 逻辑精算控 | 「等一下我算算啊」 | `male-qn-jingying` 精英青年 |
| 锋利猎手 | 强势进攻型 | 「我就直问你一句」 | `male-qn-badao` 霸道青年 |
| 微笑狐狸 | 笑面套话型 | 「哎别紧张嘛」 | `Chinese (Mandarin)_Gentleman` 温润男声 |
| 沉稳定海 | 大局统领型 | 「行了行了听我说一句」 | `Chinese (Mandarin)_Male_Announcer` 播报男声 |
| 敏锐直觉派 | 动机测谎型 | 「哎不对啊」 | `female-yujie` 御姐 |
| 高危赌徒 | 激进心理战 | 「怕啥呀」 | `male-qn-qingse` 青涩青年 |
| 务实防线 | 保守精算型 | 「我先说好啊」 | `Chinese (Mandarin)_Mature_Woman` 成熟御姐 |
| 控场辩手 | 快攻拆解型 | 「停停停」 | `female-shaonv` 少女 |

主持人使用 `presenter_male` 专业男主持声线。所有声线均经 MiniMax 官方 `/v1/get_voice` 元数据核对性别与描述。

> **关于 Voice Design**：`voice/design_voices.py` 已实现 MiniMax Voice Design 定制声线全流程。若你的 MiniMax 套餐包含该接口，运行 `python voice/design_voices.py` 即可为 9 个角色生成专属声线；否则自动回退到上表的官方系统音色（`python voice/design_voices.py --previews-only` 仅生成试听音频）。

---

## 六、项目结构

```
unknown-adventure/
├── run.py                    # 一键启动入口（Web 服务 / CLI 模式）
├── engine/                   # 确定性裁判引擎
│   ├── game_engine.py        #   规则状态机：发牌、结算、出局、胜负
│   ├── models.py             #   数据模型与「分镜 Beat」记录
│   ├── personas.py           #   8 套人设与口语指纹
│   └── replay.py             #   战报 / storyboard.json 导出
├── agents/                   # AI 与真人玩家
│   ├── base.py               #   Agent 接口 + 严格视角隔离
│   ├── glm_agent.py          #   GLM 大模型玩家（限流退避、遥测）
│   ├── mock_agent.py         #   离线高能策略机器人
│   ├── host_agent.py         #   AI 主持人（GLM / 离线）
│   ├── human_agent.py        #   真人玩家（等待 /play 端输入）
│   └── director.py           #   导演调度器（主持人控场 + 分拍推进）
├── voice/                    # MiniMax 语音
│   ├── minimax_tts.py        #   TTS 客户端、缓存、情感映射
│   ├── design_voices.py      #   Voice Design 一键定制声线
│   └── voices.json           #   9 角色声线配置
├── server/
│   ├── app.py                #   HTTP + SSE 演播室服务
│   └── lobby.py              #   真人模式房间大厅
├── web/                      # 原生前端（无构建）
│   ├── index.html / app.js / styles.css   # 主演播台
│   ├── studio3d.js           #   Three.js 3D 演播室
│   ├── play.html / play.js / play.css     # 真人玩家操作台
│   └── vendor/three/         #   Three.js（MIT）
├── docs/                     # 规则书、流程书
├── tests/                    # 28 项单元 / 集成测试
└── .github/workflows/ci.yml  # 测试 + 密钥泄露扫描
```

---

## 七、测试

```bash
python -m unittest discover -s tests -v
```
28 项测试全部**离线运行，无需任何 API Key**，覆盖：
- 规则引擎全边界（6 种牌、行动干扰者公示、平票、4 分支胜负、牌库重洗）
- 严格视角隔离（探险者绝不泄露他人身份/手牌/未来事件/内心 OS）
- 20 局端到端完整模拟压测
- 主持人 6 阶段全流程控场
- GLM 客户端（429 退避、思考型模型解析、401 遥测）
- MiniMax 语音（Voice Design hex 解码、限流重试、缓存命中、情感映射）
- 阵营差异化提示词与「集体计划提案」
- 真人模式（房间生命周期、1 真人 + 7 AI 完整对局、输入超时兜底）

---

## 八、技术要点

- **零第三方 Web 依赖**：后端基于 Python 标准库 `ThreadingHTTPServer` + SSE 实时推送；前端原生 ES Module。
- **确定性裁判**：所有随机性由引擎 `random.Random(seed)` 控制，相同种子可完整复现一局，便于反复录屏。
- **语音门控**：单独发言 Beat 携带 `audio_url`，前端 `fetch(Blob)` 单例播放 + `BroadcastChannel` 跨标签页互斥，播完回调 `/api/speech-done` 才推进下一位。
- **限流与容错**：GLM 4 并发信号量 + 429/5xx 指数退避；MiniMax 单调用间隔 0.6s + 磁盘哈希缓存；任何 AI 调用失败均回退离线策略机器人并在顶栏**显式告警**，绝不静默吞错。

---

## 九、致谢与声明

- 规则来源：芒果 TV《名侦探学院 · 未知探险》（本项目的规则整理、全部代码、提示词与 UI 均为独立实现，与节目方无关）
- 大模型：[智谱 GLM](https://open.bigmodel.cn)
- 语音：[MiniMax](https://www.minimaxi.com)
- 3D：[Three.js](https://threejs.org)（MIT License，已随仓库内置）

## License

[MIT](LICENSE) © 2026 tanghulu-chuan
