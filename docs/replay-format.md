# 策略回放和实战记录格式

## 生成模拟对照

用 `python3 scripts/replay.py examples/paired.json --seed 98 -o runs/test-98.json` 生成。把结果拖到回放页。命令默认拒绝覆盖，若已确认可替换自己生成的文件，可加 `--force`。

```json
{
  "seed": 98,
  "limit": 12000,
  "stride": 10,
  "policies": [
    {"id": "early", "label": "13 秒投放", "actions": [[1300, 0, 2, 6]]},
    {"id": "hold", "label": "不投放", "actions": []}
  ]
}
```

- 每份计划 1 至 8 个策略，`seed` 是无符号 32 位整数。`limit` 最多 12,000 帧。`stride` 为 5 至 100 帧。逻辑频率 100 Hz。
- 每次动作是 `[tick, slot, row, col]`，四项从零开始。示例对应第 13 秒使用首个卡槽，在第 3 路第 7 列投放。每个策略最多 1,200 次，时刻严格递增且小于 `limit`。等待用时间间隔表达。
- 十个卡槽按顺序为樱桃炸弹、花盆、卷心菜投手、向日葵、坚果、窝瓜、火爆辣椒、西瓜投手、南瓜头、玉米投手。`roof-pults-v1` 使用人工预设阵型，位置详见 [设计说明](design.md)。
- 页面读取本地 JSON，上限 16 MiB。坐标、枚举、引擎版本、单位编号、相邻采样间距、动作与回执均做校验。结构校验无法证明外部导入数据的来源。

## 模拟器记录

`pvz-roof-replay` 版本 1 顶层携带 `engine`、`revision`、`mode`、`scenario`、`deck`、`seed`、`tickHz`、`stride`、`limit`、`runs`。每个策略保留原计划和 `frames`、`events`、`ticks`、`result`、`ignored`。决策树另带观察帧 `decision.t` 和条件分支 `decision.path`。

| 快照字段 | 含义 |
| --- | --- |
| `t, wave, sun` | 逻辑帧、引擎波次、当前可用阳光 |
| `cd` | 十卡槽的剩余冷却帧数 |
| `enemies` | 每项为相对 ID、类型、路、横坐标、生命、最大生命、两层护甲 |
| `plants` | 每项为相对 ID、类型、路、列、生命、最大生命 |
| `shots` | 每项为类型、路、横坐标 |

初始帧、事件和终局都有对应快照。拖动时寻找小于等于当前时刻的最后一个快照。失守、采集截止与上游轮末分别记为 `lost`、`cutoff`、`round_end`。超出终局未执行的动作计入 `ignored`。

- `plant` 或 `reject` 的参数是卡槽、路、列、上游动作掩码、实扣阳光、动作前冷却。掩码和回执分开记录。
- `wave` 带当前波次。`drop` 表示单帧活跃敌人减少至少 3 个，参数为前后数量。人数变化可能有多种原因。
- 逐帧键跳到两组的下一个采样时刻，较短的一组在终局停留。点击事件可直接检查决策依据和失败回执。

## Garden Hub 进度

`garden-roof-checkpoints` 版本 1 仅支持 `mode=15`、`source="guest"`。每一行含 `ms`（从开始记录起的毫秒数）、`stage`（从 0 开始的轮次）、`wave`（0 为选卡或准备、1 至 20 为战斗）、`flags`（引擎已结算的旗数）。导入后单独显示，可查漏采情况。手动采集可能从中途开始。用于验收的自动录像额外要求从 0 到目标逐旗连续。

`benchmarks/wasm.json` 的 `film` 记录本次选入的录像文件名、字节数、摘要、时长和控制器统计，供回放页定位。实机章节以 `ms / 5000` 换算为视频秒数。仅选卡、波次和旗数硬对齐，未把两个引擎的随机过程混在一起。

## 实机单局目录

`runs/guest/<id>/` 每次新建，不会从原有目录继续。

| 文件 | 用途 |
| --- | --- |
| `run.json`、`summary.json` | 开始与结束、目标、WASM 版本、策略源码摘要、实得旗数和采集统计 |
| `events.ndjson` | 开局校验、换卡、波次、旗数、错误与终局 |
| `observations.ndjson`、`current.json` | 约每秒及非收集动作前的棋盘状态、最近一次落盘状态 |
| `decisions.ndjson` | 决策树的观察、路径和本波建议时刻。早期开发局可能缺少此文件 |
| `inputs.ndjson`、`receipts.ndjson` | 按 `seq` 对应请求与后续观测。回执是根据下一帧变化推断，收集物消失不保证已经入账 |
| `frames.csv`、`capture.mkv` | 原始采集的单调墙钟与按 30 fps 封装的静音画面 |
| `checkpoints.json`、`verification.json` | 可导入的逐波事件、计旗时刻、动作确认数、视频与各份底稿 SHA-256 |
| `roof-XX-flags-5x.mp4` | 5 倍速成片，含底部状态栏和逐旗章节 |

不同的结束状态需分开处理。成功为 `goal`，失守为 `lost`，失去画面为 `interrupted`。超时终止后保留最后一次采集时间，不能算达标。早期版本若因渲染器停滞未能写出结束摘要，可以对有明确异常事件且帧数匹配的原片运行 `python3 scripts/footage.py runs/guest/<id> --partial`。该模式始终标成中断，不会补写成功摘要。

运行 `python3 scripts/review.py runs/guest/<id>` 可查看逐旗统计。每行的资源和阵型取自该旗完成前最近一次棋盘观测，时间差记录为 `sampleLagMs`。动作列统计上一个计旗时刻到本次计旗之前的命令及确认次数，`predicted` 是使用位移预测的有效炮击，`tree` 是确认的树策略投放。默认影片的统计可在 `benchmarks/wasm-flags.csv` 中查看。录像时间和采样时间均以毫秒记录。

每次录制只使用一次性游客环境。保存结构化观测，项目不包含游戏安装包、存档、音乐或登录信息。
