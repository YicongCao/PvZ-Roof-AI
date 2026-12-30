# PvZ Roof AI

**Garden Hub WASM 屋顶无尽已验证自动完成 50 旗。** 第 27 局（`roof-v1.13`）从 50 阳光、15 个空花盆和 5 辆清理车开局，连续完成 25 轮、500 波，结算时保有 10 门炮、5 辆清理车与 5,415 阳光。五倍速无声录像 `Videos/roof-50-flags-5x.mp4` 约 21 分 26 秒（含开局选卡与 24 次换卡，仅存本机）。

本项目采用**两阶段演进路线**，明确区分「已达成 50 旗的实机系统」与「下一阶段待训练的深度学习架构」：

| 阶段 | 状态 | 核心架构与算法 | 作用范围 |
| --- | --- | --- | --- |
| **阶段一 · 混合规则 + 统计学习** | **已实机完成 50 旗**（第 27 局） | 六级优先级规则控制器 + 樱桃时点决策树（深 ≤ 3） + 分组中位数位移回归 + 80 点落点评分 | 整局实机控制（开局、选卡、炮击瞄准与维护）；**未用神经网络、PPO 或 GAN** |
| **阶段二 · 深度强化学习** | **方案已定 · 待训练** | 4 帧结构化编码 + 共享双层 128 单元 MLP Actor-Critic + 541 维合法性动作掩码 + 加权 BC → 带掩码 PPO + GAE | 先接管高危局部补防（放盆/垫材/反制/铲种）；另设独立二元头研究「开炮 vs 留炮」 |

> 观测与统计边界：实机控制器读取当前游客局的结构化状态（不读未来出怪表，不改写存档或提交排行榜），尚未在纯视觉条件或 EA 官方客户端核验。第 10–34 局共记录 25 局开发实验（覆盖 21 个固定策略版本，1 局达标 50 旗、1 局 49 旗，当前 `v1.20` 实测 47 旗），因各局出怪与版本不同，不代表固定版本胜率。

[完整技术方案](docs/design.md) · [数据格式与回执](docs/replay-format.md) · [逐旗成绩](benchmarks/wasm-flags.csv) · [逐波决策](benchmarks/wasm-decisions.csv) · [成片核验](benchmarks/wasm-video.json) · [25 局实测](benchmarks/wasm-attempts.csv) · [最后一轮对照](benchmarks/wasm-endings.csv) · [实战位移误差](benchmarks/wasm-forecast.csv)

---

## 系统架构总览

### 一、已验证 50 旗的混合控制架构（阶段一）

[PvZ-Emulator](https://github.com/FinBird/PvZ-Emulator/tree/198b2155c88a92e7dc057180e2876f167b23aab9) 负责短局反事实对照与决策树训练；[Garden Hub](https://github.com/TakeshiKaneshivo/pvz-garden-hub/tree/0fff2b71bc482d18ea952a61b3661a03a76f5b7d) WASM 游客局负责整局实战；离线训练产出的三个 JSON 文件在开局时冻结加载，实机每步至多提交 1 个键鼠动作并凭下一帧观测核对回执。

![阶段一：已验证 50 旗的混合规则与统计学习系统架构。展示离线建模与冻结产物层、Garden Hub WASM 实机闭环控制层（观测回执、短期记忆、六级优先级仲裁栈、阳光闸门与键鼠执行）以及独立审计回放层。](docs/diagrams/system.svg)

| 决策模块 | 算法与代码位置 | 第 27 局实机证据 |
| --- | --- | --- |
| **樱桃投放时机** | [`scripts/policy.py`](scripts/policy.py) 在 256 个种子上比较 11 个时点与跳过，按存活帧增益训练深度 ≤ 3 的决策树；[`live/timing.mjs`](live/timing.mjs) 实机复核空盆、冷却、阳光与目标密度 | 500 波均有推理建议；因十炮阵占满中心第 3 路第 7 列，经该分支实际投放 0 次 |
| **炮击提前量与落点** | [`scripts/lead.py`](scripts/lead.py) 按「类型 / 减速 / 位置区间 / 近期步速」拟合 380 帧位移中位数（6 级回退）；[`live/lead.mjs`](live/lead.mjs) 枚举 80 点评分，近身救场单独计算 | 1,081 发确认炮击的瞄准横坐标 100% 可复算，其中 197 发因位移预测改变落点；见[第 15 轮第 19 波](benchmarks/wasm-decisions.csv#L300)横坐标由 `388 → 288` |
| **优先级仲裁与回执** | [`live/policy.mjs`](https://github.com/YicongCao/PvZ-Roof-AI/blob/5105a2a7c6f04c0fc0e849f2b424758f1c2a0efc/live/policy.mjs#L113-L139) 按「防空/冰冻 → 近身跳跳 → 配对炮击 → 拾取 → 树樱桃 → 建阵维护」仲裁并叠加阳光应急闸门 | 发出 1,082 次开炮指令，1,081 次确认炮离开就绪态 `37`（回执验证发射，不直接等同击杀） |

---

### 二、下一阶段深度学习架构（阶段二 · 待训练）

阶段一的 25 局实测表明，后期失守主要来自**高阳光下的多路炮位雪崩**（第 29、30、32 局）与**无清理车路跳跳空窗期**（第 33 局）。因此阶段二设计了**带动作掩码的 Actor-Critic 深度策略网络**，以混合控制边界先接管高危局部补防，并解耦验证留炮策略。

#### 1. 网络结构、541 维动作掩码与混合控制边界

![阶段二：局部防守深度学习网络与混合控制架构。展示 4 帧结构化状态编码、共享双层 128 单元 tanh MLP、541 维带合法性掩码门控的策略头与标量价值头、动作空间拆解以及与现有 50 旗控制器的混合接管边界。](docs/diagrams/learning.svg)

| 架构组件 | 设计规格 | 关键机制说明 |
| --- | --- | --- |
| **输入编码** `S_t` | 每 10 逻辑帧（危机提前唤醒）拼接最近 **4 帧**结构化观测 | 含 5×9 格植物/花盆/耐久、5 路分距离敌人威胁桶、10 卡槽费/冷、阳光、清理车、在途炮弹与 `Δt`；**严格排除未来出怪与随机种子** |
| **共享骨干网络** | 双层全连接 **MLP**：`Linear(D_in → 128) + tanh → Linear(128 → 128) + tanh` | 输出 128 维共享隐表示 `h_t`，兼顾多路威胁表达与 Mac 毫秒级推理延迟 |
| **策略头（Actor）+ 掩码门控** | `Linear(128 → 541)` + 环境合法性掩码 `m ∈ {0,1}⁵⁴¹` → `Masked Softmax π(a \| s, m)` | 非法动作 logit 置 `−∞`（校验费用、冷却、空盆依赖、占位与冰道）；训练按概率采样，评估与实机取合法 `argmax` |
| **价值头（Critic）** | `Linear(128 → 1)` 输出标量 `V(s)` | 训练期用于计算 GAE 优势与回报目标；**实机部署可裁除**，仅运行策略头 |
| **541 维离散动作空间** | `0` 等待（1）· `1..450` 种植（10×45）· `451..495` 常规铲除（45）· `496..540` 铲外层（45） | 格索引 `g = 9r + c`；**不含开炮**，开炮由规则与位移表保持，留炮另做独立二元实验 |
| **混合接管边界** | 神经网络管局部补防 · 规则保留选卡/拾取/炮击瞄准 · 独立二元头测「立即开炮 vs 保留一发」 | 推理超时或快照失效时即时回退原 50 旗规则，保证下限不劣化 |

#### 2. 两阶段训练闭环（BC → Maskable PPO）与盲测验收

![阶段二：从行为克隆（BC）到带掩码 PPO 的训练与盲测闭环。包含 Stage 1 合法示范采集与加权行为克隆、Stage 2 多进程隔离 C++ 模拟器与带掩码 PPO-Clip 联合更新、Stage 3 五组消融对照与模拟/WASM 独立盲测，以及 GAN 与 GAIL 的选型边界。](docs/diagrams/training.svg)

- **Stage 1 · 加权行为克隆（BC）：** 在补防节点同步采集 `(s, m, a*)` 合法示范（剔除被拒动作，按整局切分集合），最小化 `−w · log π(a* | s, m)`（下调连续等待权重）初始化共享 MLP 与策略头，并冻结「仅 BC」基线。
- **Stage 2 · 多进程带掩码 PPO + GAE：** 多进程隔离 C++ PvZ-Emulator（规避上游全局对象 ID，实现 Gymnasium `action_masks()` 并区分 `terminated`/`truncated`），用 GAE 估计优势 `A_t`，同掩码下最大化 PPO-Clip 目标并联合训练价值头与熵正则。
- **Stage 3 · 消融与独立盲测：** 同条件对比 `原规则 / 仅 BC / 仅 Maskable PPO / BC + Maskable PPO / 无掩码 PPO` 五组策略，优胜版本冻结后进入 **100 个未见模拟种子（初期门槛 ≥ 80/100）** 与 **20 局独立 WASM 游客局（初期门槛 ≥ 16/20）**。
- **对抗学习选型边界：** 经典 **GAN** 的判别器无法直接优化守旗与炮位存活等序贯目标，暂不纳入；仅当高质量示范充足但 BC 仍存在显著状态分布偏移时，再将 **GAIL** 作为条件消融分支评估。

> 详细数学推导、第 27 局 `388 → 288` 炮击复算、25 局交互式对比与完整训练协议见 [**设计文档 `docs/design.md`**](docs/design.md)（离线可打印版：`dist/design.html`）。

---

## 第 27 局录像观察点与 Mac 本地回放

双击根目录的 **`启动策略回放.command`**。本机存在匹配录像时自动关联，支持「看结算」暂停结尾、按关键事件或逐旗章节跳转；关闭录像后可切换同种子双策略对照（如种子 `417` 核查决策树判断）。快捷键：空格播放/暂停、左右方向键逐帧移动、`Shift + 方向键` 跳至相邻事件。

| 成片时间（5×） | 观察点 |
| --- | --- |
| `02:10` | 首次开炮（第 2 轮第 10 波） |
| `05:06` | 第 5 轮第 9 波首次建成十炮阵 |
| `12:54.8` | 第 5 路跳跳越过前排，提前量模型将瞄准横坐标从 `388` 改为 `288` |
| `19:50.7` | 第 46 旗前后丢失 2 门炮，第 48 旗前自动修复 |
| `20:40` | 完成 48 旗，进入最后一次换卡 |
| `21:25` | 游戏底栏结算 **50 旗完成** |

- **离线查看：** 直接打开 `dist/roof-replay.html` 可浏览 5 组模拟器记录、导入 JSON 或手动选择本机 MP4；`dist/design.html` 是含全部架构图与 25 局交互图表的离线技术方案（点击局号可展开逐波对照，如第 30 局第 6 波起丢炮）。
- **便携录像回放：** 已有完整录像时运行 `make preview`，生成的 `dist/local/index.html` 与 `dist/local/match.mp4`（896px 宽，保留全部帧与 51 章节）放在一起即可双击直播。
- **本机对照服务：** 回放页的「新对照」仅监听 `127.0.0.1`，可在终端 `Control+C` 退出。两份 MP4 章节均带 `und` 语言标签，Mac 原生播放器与 AVFoundation 均可准确跳转。

---

## 构建、复现与实机运行

验证环境：Apple Silicon、Apple Clang 21（需 C++23 与 `<format>`）、Python 3.15（建议 3.11+）、Node 26（建议 24+）、npm 12。首次构建需联网拉取锁定版本的上游仓库与 npm 依赖。

### 1. 构建、测试与模型复现

```sh
make test        # 构建前端并运行全量 Python + Node 单元测试
make report      # 生成离线可打印技术方案 dist/design.html
make reproduce   # 重跑时点搜索、决策树与位移模型，并与 benchmarks/ 逐字节比对
make serve       # 启动本地回放与对照服务
```

单独运行模拟器对照与决策树示例：

```sh
python3 scripts/replay.py examples/paired.json --seed 98 -o runs/pair-98.json
python3 scripts/policy.py --seed 417 --out runs
```

### 2. 复核 25 局原始实机日志（需录制机本地日志）

```sh
out="$(mktemp -d "$PWD/runs/verify.XXXXXXXX")"
python3 scripts/trials.py runs/guest/match{10..34} --out "$out/attempts.csv" --waves "$out/endings.csv"
python3 scripts/forecast.py runs/guest/match{20..34} --out "$out/forecast.csv"
for name in attempts endings forecast; do
  cmp "$out/$name.csv" "benchmarks/wasm-$name.csv"
done
```

### 3. 实机自动运行（工作区最新策略 / 复跑 50 旗 `v1.13`）

实机流程另需 Chrome 或 Playwright Chromium（可用 `CHROMIUM_PATH` 指定）、支持 `libx264/libvorbis/libass` 的 FFmpeg 与 ffprobe，并预留约 8 GB 磁盘空间。运行器每次创建全新匿名游客环境，从 50 阳光、15 空盆、5 清理车开局，仅发送普通鼠标与卡槽快捷键。

```sh
# 运行当前工作区策略（GOAL=2 可做首轮冒烟测试；默认 GOAL=50）
make live-install
AIM_MODEL=pogo FORMATION=guarded GOAL=50 caffeinate -i node live/run.mjs guest-50
python3 scripts/footage.py runs/guest/guest-50
```

导出并单独复跑第 27 局录屏所用的冻结版本 `roof-v1.13`（提交 [5105a2a](https://github.com/YicongCao/PvZ-Roof-AI/commit/5105a2a7c6f04c0fc0e849f2b424758f1c2a0efc)，不影响当前工作区；新局出怪随机）：

```sh
make live-install && mkdir -p .build
runroot="$(mktemp -d "$PWD/.build/v113.XXXXXXXX")"
git archive 5105a2a7c6f04c0fc0e849f2b424758f1c2a0efc live benchmarks/policy-tree.json benchmarks/lead.json benchmarks/pogo.json | tar -xf - -C "$runroot"
ln -s "$PWD/live/node_modules" "$runroot/live/node_modules"
AIM_MODEL=pogo FORMATION=ten GOAL=50 caffeinate -i node "$runroot/live/run.mjs" guest-50
python3 scripts/footage.py "$runroot/runs/guest/guest-50"
```

#### 常用环境变量与核验脚本

- `FORMATION`：`classic`（默认八炮）/ `rear`（后置八炮）/ `ten`（十炮分路齐射）/ `guarded`（十炮五路全护伞）。
- `AIM_MODEL`：`classic`（默认通用表）/ `pogo`（启用跳跳专用位移表与跳跃余量）。策略版本与模型摘要均记入当次 `run.json`。
- `live/browser.mjs` 锁定目标站点与资源版本、禁用音乐加载；项目不分发游戏本体、录屏、个人存档或原版素材。
- `scripts/footage.py --check` / `--compare`：核对连续单局、50 旗完成口径及逐帧 SSIM；`scripts/evidence.py` 导出逐波模型证据；`scripts/review.py` 查看逐旗阵型；`scripts/showcase.py` 将已核验新局设为默认录像（随后执行 `make build report`）。

### 4. 跨盘迁移录制工作区（macOS）

`runs/guest/<id>/` 下的原片、日志和 `Videos/` 下的成片都由 Git 忽略。重新克隆仓库会缺少这些材料，逐帧复核还需要原始的 `capture.mkv`。

1. 等待录制和训练结束，确认目标卷已挂载且空间足够。用 `ditto --rsrc --extattr --acl --qtn "$src" "$dst"` 将整个项目复制到不存在的目标目录，保留原件。
2. 在打开副本前，按相对路径逐文件比对 SHA-256，另核对符号链接的目标。Git 可能刷新 `.git/index` 的缓存，复查时用 `git ls-files --stage` 比较暂存内容，用 `git status --porcelain -uall` 核对本地改动，并在目标目录运行 `git fsck --full`。
3. 使用 Paseo 时，若旧会话挂在共享父目录下，只迁移本项目的工作区和会话。切换后从原工作区新开终端，确认 `pwd -P` 和 `git rev-parse --show-toplevel` 都指向目标卷，能读取同一局的 `summary.json` 和 `capture.mkv` 后再移除旧副本。任一步失败都保留原件，切回原目录。
