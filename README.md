# PvZ Roof AI

**Garden Hub WASM 屋顶无尽已完成 50 旗。** 第 27 局从 50 阳光、15 个空花盆开始，连续完成 25 轮、500 波，结算时有 10 门炮、5 辆清理车和 5,415 阳光。五倍速无声录像 `Videos/roof-50-flags-5x.mp4` 约 21 分 26 秒，含开局选卡和 24 次换卡。录像只保存在本机。

**这局 AI 用了什么？** 规则控制器决定先做哪件事，决策树建议樱桃炸弹的投放时机，分组中位数模型预测炮弹飞行期间敌人会走多远。两类模型都在开局前训练好。**第 27 局没有使用神经网络、PPO 或 GAN。** 控制器读取当前局的结构化状态，尚未在纯视觉条件或 EA 官方客户端验证。

第 10 至 34 局共测试 21 个版本，每局从开局到结束固定策略。其中 1 局达标，另有 1 局到 49 旗。第 27 局使用 v1.13，当前的 v1.20 实测 47 旗。各局的出怪与控制器不同，这批开发记录不能估计某个固定版本的胜率。

[技术方案](docs/design.md) · [数据格式与回执](docs/replay-format.md) · [逐旗成绩](benchmarks/wasm-flags.csv) · [逐波决策](benchmarks/wasm-decisions.csv) · [成片核验](benchmarks/wasm-video.json) · [25 局实测](benchmarks/wasm-attempts.csv) · [最后一轮对照](benchmarks/wasm-endings.csv) · [实战位移误差](benchmarks/wasm-forecast.csv)

## 系统架构

![模拟器短局训练决策树，历史 WASM 轨迹拟合位移表。规则控制器读状态、选动作、发送输入，再用下一次观测核对回执。](docs/diagrams/system.svg)

[PvZ-Emulator](https://github.com/FinBird/PvZ-Emulator/tree/198b2155c88a92e7dc057180e2876f167b23aab9) 负责短局训练和同种子对照。[Garden Hub](https://github.com/TakeshiKaneshivo/pvz-garden-hub/tree/0fff2b71bc482d18ea952a61b3661a03a76f5b7d) 的 WASM 游客局负责整局实测，Vue 回放页展示已记录的结果。

| 决策 | 算法逻辑 | 第 27 局的证据 |
| --- | --- | --- |
| [何时投樱桃炸弹](scripts/policy.py) | 每个种子比较 11 个时点与跳过，按多撑了多少帧训练深度至多 3 的树。[执行前](live/timing.mjs)再查空盆、冷却、阳光和目标密度。 | 500 波各有一次建议。十炮阵占用中心格，整局经该分支投放 0 次。 |
| [炮弹瞄在哪里](scripts/lead.py) | 按类型、减速、位置和移动速度查 380 帧位移中位数。[常规炮击](live/lead.mjs)搜索威胁覆盖最大的落点，近身救场单独计算。 | 1,081 发已确认炮击中，197 发与假设目标静止时瞄准点不同。可在 [第 15 轮第 19 波](benchmarks/wasm-decisions.csv#L300) 看到横坐标从 388 调到 288。 |
| [何时执行](https://github.com/YicongCao/PvZ-Roof-AI/blob/5105a2a7c6f04c0fc0e849f2b424758f1c2a0efc/live/policy.mjs#L113-L139) | 优先防守，再拾取、投放或补阵。每次最多发一个动作，下一次完整观测核对是否生效。 | 发出 1,082 次开炮指令，1,081 次确认炮已离开就绪状态。回执只证明发射，无法判定击杀。 |

### 深度学习方案（待实验）

先让模型处理局部补防。拟用**行为克隆**（BC）学习合法示范，再用**带动作掩码的近端策略优化**（PPO）在模拟器里按防守结果微调。选卡、拾取和炮击继续由规则负责。生成对抗网络（GAN）的判别器不能直接衡量守住了多少旗，暂不纳入训练。

<details>
<summary>查看网络结构、动作范围与评估方式</summary>

![拟将最近四次观测送入共享全连接网络，分别输出动作分数和状态价值，经过行为克隆、带掩码 PPO 和独立盲测。](docs/diagrams/learning.svg)

共享网络有两层，每层 128 个单元。策略头对 450 种投放、90 种铲除和等待共 541 个动作打分，屏蔽非法选项后再选择。价值头估计未来回报，帮助策略判断这次选择比预期好多少。冻结模型后，先用相同模拟种子和原策略比较，再用独立 WASM 整局检验 50 旗达标率。

</details>

[设计文档](docs/design.md) 第 2、3 节拆解实机决策和瞄准计算，第 5 节给出训练目标、奖励、动作掩码与对照实验。

## 在 Mac 上查看

双击 **启动策略回放.command**。本地有与索引匹配的影片时直接打开实机录像，点「看结算」可暂停在结尾，速度按原局经过时间标注。关闭录像后可对比相同种子的两种投放时机。切换到种子 417 可检查决策树的判断和出手。空格播放或暂停，左右方向键逐采样移动，按住 Shift 跳到相邻事件。也可以直接点右侧事件。

| 成片时间 | 观察点 |
| --- | --- |
| 02:10 | 首次开炮，第二轮第 10 波 |
| 05:06 | 第 5 轮第 9 波首次建成十炮阵 |
| 12:54.8 | 第 5 路跳跳僵尸越过前排，瞄准点由静止假设下的 388 改为 288 |
| 19:50.7 | 第 46 旗前后只剩 8 门炮，第 48 旗前已修复 |
| 20:40 | 完成 48 旗，最后一次换卡 |
| 21:25 | 游戏底栏显示 50 旗完成 |

两份 MP4 均可在 Mac 上播放。51 个章节使用未指定语言的标签，按语言筛选的播放器可能不显示章节。回放页直接读取逐旗记录，可以跳到任一旗。

- **新对照** 在本地运行两种自定时机、空等策略和决策树。服务只监听 `127.0.0.1`，在终端按 Control+C 退出。
- **实机录像** 通过「关键时刻」跳到首次开炮、建造第十门炮、预判调整或最后一轮。展开菜单可切换到逐旗章节、预判开炮、决策树投放、紧急防守或阵型调整。「预判改变瞄准点」对照同一局面下静止目标与实际发射的横坐标。只列出本局实际出现的类别。`Videos/` 下有与索引大小和 SHA-256 一致的本地 MP4 时自动关联。视频本身和原始对局日志仅留在本机。
- **离线查看** 直接用浏览器打开 `dist/roof-replay.html` 可浏览 5 组模拟器记录、导入 JSON、手动选择匹配的本机录像。`dist/design.html` 是独立可打印的技术方案。
- **带影片的离线回放** 如已有完整录像，可运行 `make preview`。将生成的 `dist/local/index.html` 和 `dist/local/match.mp4` 放在一起，双击网页就能直接播放。此版缩至 896 像素宽，保留全部视频帧与章节。原始分辨率的成片仍在 `Videos/`。

在 `dist/design.html` 的「实机结果与回放」中点选局号，展开逐波对照。比如第 30 局从第 6 波起丢炮，第 11 波时未能开火。选择第 27 局可单独检查录像对应的数据。

## 从源码构建

验证环境为 Apple Silicon、Xcode 命令行工具的 Apple Clang 21、Python 3.15、Node 26 和 npm 12。需支持 C++23 和 `<format>` 的标准库。建议 Python 3.11+、Node 24+。首次构建需要联网获取上游代码和 npm 依赖。

```sh
make test
make report
make reproduce
make serve
```

`scripts/dependencies.py` 固定两个上游提交，Garden Hub 只检出代码和文档。若这两个同名目录已经存在，脚本会先检查提交和工作区，保留原有文件。`scripts/frontend.py` 把新增页面、游客局记录按钮和大厅入口应用到 `.build/hub/web` 的副本。原始检出保持干净。回放页只显示模拟器已记录的状态，无需原版素材。`make reproduce` 重跑固定时机搜索、决策树训练和位移模型拟合，并对比存档实验结果。

```sh
python3 scripts/replay.py examples/paired.json --seed 98 -o runs/pair-98.json
python3 scripts/policy.py --seed 417 --out runs
```

## 在录制这批对局的 Mac 上复核

先确认本机有第 10 到 34 局的原始日志和完整的项目 Git 历史。以下命令会生成新文件，保留已提交的对照表。第 20 局起保存了每发炮击的目标短轨迹，支持复核实际发射时的位移误差。

```sh
out="$(mktemp -d "$PWD/runs/verify.XXXXXXXX")"
python3 scripts/trials.py runs/guest/match{10..34} --out "$out/attempts.csv" --waves "$out/endings.csv"
python3 scripts/forecast.py runs/guest/match{20..34} --out "$out/forecast.csv"
for name in attempts endings forecast; do
  cmp "$out/$name.csv" "benchmarks/wasm-$name.csv"
done
```

## 用录屏时的策略再开一局

实机流程另需 Chrome 或 Playwright Chromium、支持 libx264、libvorbis 及 libass 的 FFmpeg、ffprobe。可用 `CHROMIUM_PATH` 选择浏览器。运行前留出约 8 GB 空间。第 27 局用的是 `roof-v1.13`，其 10 个运行文件和 3 个模型与提交 [5105a2a](https://github.com/YicongCao/PvZ-Roof-AI/commit/5105a2a7c6f04c0fc0e849f2b424758f1c2a0efc) 的哈希一致。以下命令在当前项目下单独导出这个版本，保留现有工作区。需要本地 Git 包含该提交。再次开局的出怪和结果会变化。

```sh
make live-install
mkdir -p .build
runroot="$(mktemp -d "$PWD/.build/v113.XXXXXXXX")"
git archive 5105a2a7c6f04c0fc0e849f2b424758f1c2a0efc live benchmarks/policy-tree.json benchmarks/lead.json benchmarks/pogo.json | tar -xf - -C "$runroot"
ln -s "$PWD/live/node_modules" "$runroot/live/node_modules"
echo "$runroot/runs/guest/guest-50"
AIM_MODEL=pogo FORMATION=ten GOAL=50 caffeinate -i node "$runroot/live/run.mjs" guest-50
python3 scripts/footage.py "$runroot/runs/guest/guest-50"
```

## 测试工作区中的新策略

在项目根目录运行。每次用新的英文或数字目录名。

```sh
make live-install
AIM_MODEL=pogo FORMATION=guarded GOAL=50 caffeinate -i node live/run.mjs guest-50
python3 scripts/footage.py runs/guest/guest-50
```

`GOAL=2` 可做首轮冒烟测试。默认目标为 50。运行器创建全新的匿名浏览器环境，选择全解锁预设的屋顶无尽，确认 50 阳光、15 个空花盆与 5 辆清理车。策略只控制鼠标与上游卡槽快捷键。观测利用游戏的状态接口与当前游客局保存快照，能看到精确血量等数值。它没有训练屏幕图像识别，也不加载既有战局、写入资源值或提交排行榜。控制器单次成功不代表反复尝试时的成功率。

- `live/browser.mjs` 限定站点和资源版本，阻止音乐数据下载，并提供必要的本地静音占位。若上游更换部署，需要先核对接口和资源分块。项目不分发游戏、录屏、个人存档或素材。
- `live/policy.mjs` 与 `live/tactics.mjs` 负责开局、收入、防守、换卡。`live/timing.mjs` 使用模拟器决策树，`live/lead.mjs` 使用实机观测预测炮击提前量。
- 默认阵型为 `classic`。使用 `FORMATION=rear GOAL=50 caffeinate -i node live/run.mjs rear-50` 可独立试验把前排炮后移两列的方案。`FORMATION=ten` 选择十炮布局，在成型后按波次分上下两组发射。`FORMATION=guarded` 把十炮阵中的两株保护伞移到第一列。所有布局都从同样的空花盆开局，阵型在开局后固定。新局的敌人组合会变化。
- `AIM_MODEL=pogo` 为可选的跳跳僵尸专用位移表和瞄准余量。默认 `classic` 仍用原表。录像的策略版本和每份模型的摘要保存在同一局的 `run.json` 中，旧局不会随新模型改变。
- `scripts/footage.py` 先核对是否为连续一局，再生成 5 倍速无声 MP4。只检查日志时可加 `--check`，对成功局逐帧比对原片与成片用 `--compare`。成功标准是 `summary.json` 中 `result=goal` 且 `highest=50`，并通过计旗、波次与影片核验。
- `python3 scripts/evidence.py runs/guest/guest-50 --out runs/decisions.csv` 从核验通过的成功局导出逐波模型证据，包含决策树投放、预判开炮及与静止目标的对照。v1.6 起可以用原始轨迹核对每次确认发射的瞄准位置。
- `python3 scripts/review.py runs/guest/guest-50` 可随时列出已完成旗数与对应阵型。要将另一份**已核验的完整轮次**作为默认录像，运行 `python3 scripts/showcase.py runs/guest/guest-50` 后重新 `make build report`。此步骤会更新 `benchmarks/wasm.json` 和 `benchmarks/wasm-flags.csv`，并在本机 `Videos/` 复制一份对应成片。不会覆盖同名不同内容的影片。
