# 3D 展台基准 · D3-260

同一台 Windows 主机、同一份展台任务和五份输入文件。每次从空场景开始，60 分钟内交付 Blender 工程、12 张效果图、平面与视口、20 秒漫游、提案和报价。以下是 2026 年 12 月 19 日的历史实测。每个配置只跑了一次，结果受缓存、模型响应和渲染方案影响。

[任务书](3d/must_d3/task.md) · [复跑与验收](3d/must_d3/README.md) · [Fast 测试规则](3d/Fast-D3-5/PROTOCOL.md)

## Tura Balanced 与 Codex CLI

两边均使用 GPT-6.3 Astra 和 high 推理强度。Tura 先跑，Codex 后跑。两套交付均通过文件检查。Codex 快 13 分 50 秒，Tura 总 token 少 21.0%。Codex 的缓存命中比例更高，因此未缓存输入更少。

| 指标 | Tura Balanced | Codex CLI |
| --- | ---: | ---: |
| 用时（秒） | 3,068.531 | 2,238.515 |
| 输入 token | 6,456,121 | 8,191,722 |
| 其中缓存命中 | 5,786,152 | 8,080,265 |
| 未缓存输入 | 669,969 | 111,457 |
| 输出 token | 56,153 | 49,277 |
| 输入与输出合计 | 6,512,274 | 8,240,999 |

![Tura 和 Codex 的展台主视角](3d/D3-260-01/overview.png)

[并排查看平面图](3d/D3-260-01/plans.png) · [计量与差值 JSON](3d/D3-260-01/comparison.json)

## Tura Fast 五轮迭代

每轮独立运行，首轮以历史 Balanced 为参照，之后与最近保留版比较。交付未通过，或耗时、估算费用任一增加超过 5%，就回滚。五轮均通过交付检查。最终保留 **R3**，相对 R1 用时减少 31.2%，估算费用减少 9.7%。

点击轮次查看 12 张效果图，点击决策查看逐项检查和评审记录。

| 轮次 | 参照 | 用时（秒） | 估算美元 | 总 token | 决策 |
| --- | --- | ---: | ---: | ---: | --- |
| [R1](3d/Fast-D3-5/r1/renders-review.jpg) | Balanced | 2,679.610 | 3.982 | 1,523,751 | [保留](3d/Fast-D3-5/r1/decision.json) |
| [R2](3d/Fast-D3-5/r2/renders-review.jpg) | R1 | 2,663.187 | 4.528 | 2,016,314 | [费用超限](3d/Fast-D3-5/r2/decision.json) |
| [R3](3d/Fast-D3-5/r3/renders-review.jpg) | R1 | 1,843.031 | 3.597 | 1,340,538 | [保留](3d/Fast-D3-5/r3/decision.json) |
| [R4](3d/Fast-D3-5/r4/renders-review.jpg) | R3 | 2,435.500 | 3.647 | 1,231,028 | [用时超限](3d/Fast-D3-5/r4/decision.json) |
| [R5](3d/Fast-D3-5/r5/renders-review.jpg) | R3 | 2,669.546 | 3.509 | 1,500,491 | [用时超限](3d/Fast-D3-5/r5/decision.json) |

采用实验时固定的每百万 token 费率，未缓存输入 8 美元、缓存输入 0.40 美元、输出 40 美元。只统计有用量记录的请求，Balanced 有 3 次请求缺失用量。实际账单未知。

[五轮概览](3d/Fast-D3-5/overview.png) · [CSV](3d/Fast-D3-5/summary.csv) · [JSON](3d/Fast-D3-5/summary.json)

## 离线验证

在仓库根目录使用 Python 3.11 或更高版本运行。测试使用临时文件和已发布的统计数据，无需模型登录、原始输入或 Blender。

```sh
python benchmark/3d/must_d3/test_run.py
```

完整复跑需要自行提供有权使用的原始输入和工具。仓库只收录基准代码、任务书、结果摘要和预览图。请将输入包、工作目录、会话记录、数据库和完整交付物保存在仓库外。
