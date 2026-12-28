# MUST × ENERGYFY 单题基准

在同一台 Windows 主机上比较两个 Agent 从零制作意大利展台的能力。任务书在 [task.md](task.md)。两边均指定 GPT-6.3 Astra 和 high。先运行编译好的 Tura balanced，再运行 Codex CLI。各自独立生成，第二个工作目录到第一轮结束才创建。脚本不提供场景、排版、渲染代码或上轮解答。

## 输入

把原始 `MUST3月意大利展.zip` 放在仓库同级的 `3d task` 中，或用 `--source` 指定目录。只读取压缩包里的 1 份展台要求、1 份展机 XLSX、1 份展位图和 2 份 Logo PDF。原目录中的聊天截图、旧工程及压缩包中的系统文件均不传入。两边都能读取同一份 `tools.json`，其中只有工具可执行文件路径。脚本以 SHA-256 校验任务、工具路径和输入字节。

## 运行

需要 Python 3.11+、Pillow、numpy、openpyxl、pypdf、reportlab、Blender 4.5、FFmpeg、Poppler 的 pdftoppm、PowerShell、Git 以及能访问所选模型的 Codex 登录。Tura 使用项目自带的 Codex 登录适配。先按照仓库的构建说明构建 CLI、router、runtime、session_db 及命令程序，把它们和图形工具放入 PATH。可以使用 `--tura` 指定 tura_exec 的路径。

在仓库根目录运行以下命令。每组测试必须用新的输出目录。无 `--out` 时使用仓库同级 `tura-3d-benchmark` 里的时间戳子目录。

```powershell
$bench = 'benchmark/3d/must_d3'
$run = Join-Path (Split-Path -Parent (Get-Location).Path) 'tura-3d-benchmark/my-run'
python "$bench/run.py" --out $run --prepare-only
python "$bench/run.py" --out $run --resume --codex-sandbox danger-full-access
python "$bench/audit.py" $run
python "$bench/compare.py" $run
```

本地 3D 工具需要能执行 PowerShell 和原生程序。本次实测两边都使用本机权限。此配置下目录限制和禁用联网属于任务约束，未做操作系统层隔离。仅在受信任的专用环境下向本地 Agent 提供该权限。复跑脚本默认给 Codex 使用 `workspace-write`，上例显式选择与此次实测相同的权限。它只影响当前进程。Tura 默认使用原生 router 和系统 shell。没有改写全局配置。运行会消耗登录账号的模型用量，记录文件和本地数据库可能含客户资料，请勿随仓库发布。

`--prepare-only` 只准备数据。`--resume` 只会跳过已有 metrics.json 的轮次，不会覆盖已有工作目录。每边计时 60 分钟，计入模型等待、工具执行、出图、编码及 Agent 自检。预检、构建、准备输入和独立验收不在此时间内。超时或中断时核查本轮后台渲染是否仍在运行，避免将后续产物计入本轮。工具版本、缓存状态、机器负荷和生成随机性都会影响结果。

## 计量与验收

- 每边的工作目录为 `tura` 和 `codex`。在 `records/<agent>/` 下分别保存启动信息、JSONL、标准错误、最终答复、metrics.json 和独立的 audit.json。以进程退出时的交付目录哈希为准。
- 合计为输入加输出。缓存命中已在输入内，推理已在输出内。另列未缓存输入加输出。只采用实际返回的用量，缺失数据不计为零。比较差值为 Tura 减 Codex，百分比以 Codex 为基准。Tura 还从本轮会话数据库复核 usage 和手册加载情况。
- audit.py 使用禁用自动执行的 Blender 后台进程读取对象、相机运动采样和依赖，解码静帧并比对 ZIP，解析及栅格化 PDF，使用 FFmpeg 解码全部视频帧。画面不同不证明机位不同，视频帧变化也不证明使用了三维相机。需结合工程、脚本和画面人工核对。
- compare.py 在结果根目录生成 compare.html 和 comparison.json。页面可离线打开。图号用于并排浏览，不要求机位相同。人工复核应关注双品牌主次、展机图文对应、九款尺寸位置、通道、净储物面积、餐饮计算以及工程和交付物的一致性。

## 单独迭代 Tura Fast

沿用前面同一题、模型、推理强度、输入包和 60 分钟上限。每次启动独立的 Fast 会话，指定 `--agent fast --model codex/gpt-6.3-astra --reasoning-effort high`。Fast 是 direct 的别名。首请求预加载 `native_3d,editorial`，不启用加速计费。研究代码放在仓库，运行输出放在仓库外。用有完整计量的历史测试作为参照，开始前保存原始工作树快照。

```powershell
$bench = 'benchmark/3d/must_d3'
$reference = Join-Path (Split-Path -Parent (Get-Location).Path) 'tura-3d-benchmark/D3-260-01'
$series = Join-Path (Split-Path -Parent (Get-Location).Path) 'tura-3d-benchmark/new-series'
python "$bench/versions_fast.py" snapshot $series base
python "$bench/trace_fast.py" $reference --output "$series/base"
```

每轮从最近保留版开始。修改代码和手册，运行测试并重新构建程序。将本轮所有二进制放入同一专用目录。以下示例由仓库根目录执行，按次替换 r1 至 r5。

```powershell
$v = 'r1'
$root = Join-Path $series $v
python "$bench/versions_fast.py" snapshot $series $v
python "$bench/fast.py" $root --reference $reference --tura (Get-Command tura_exec).Source
python "$bench/trace_fast.py" $root
python "$bench/audit.py" $root --agent tura
```

先读 `records/tura/calls.csv` 和 `trace.json`，定位低命中、前缀变化、工具错误及重复调用。对照 `records/tura/scene.json`、效果图、平面、视频帧和 PDF 核对方案。记录观察后再执行以下命令。发现影响交付的缺陷时加 `--issue 简述`，多项可重复。selector 只处理两次快照之间的 agents 和 crates 实验源文件，在回滚前检查当前文件字节是否符合本次快照。使用专用工作树，快照之间不要混入其他改动。编译产物独立保存，回滚后重新构建。

```powershell
python "$bench/gate_fast.py" $root --review '填写本轮实际核验记录'
python "$bench/versions_fast.py" select $series $v
```

任一项交付检查失败或时间、估算费用任一增加超过 5% 时回退。费用采用每百万 token 8 / 0.40 / 40 美元的固定实验费率，仅累计可测的未缓存输入、缓存输入及输出。缺失请求单列。首轮以历史版为参照，后续与最近保留版比较。不同版本每个只有一次观测。完成五轮后执行 `python "$bench/report_fast.py" $series`，打开 `index.html` 切换画面或点击柱形查看实际批次。
