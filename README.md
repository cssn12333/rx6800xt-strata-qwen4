# RX 6800 XT 跑 Qwen4-35B-A3B

Windows 11 · Strata HIP · RDNA 2 / gfx1030 · 16 GB 显存 · 32 GB 内存 · 单用户 256K

这台主机平时闲置，主要给笔记本提供局域网 API。调优时我想知道，开到 262,144 token 后，读完一段 28K 提示要等多久，生成速度还有多少，以及怎样把内存留给模型。

**当前日用配置**　原版和 Heretic v3 共用 [daily](profiles/daily.json)，默认简短思考 `low`。Heretic v3 在一组 28K 到 72K 的连续对话中，八次请求合计从 **99.66 秒降至 74.00 秒**。其中一次回到原话题时，首字等待从 14.10 秒降至 0.50 秒。两组各测一次，系统提示和历史能否复用会明显影响结果。

[安装与模型准备](SETUP.md) · [API 和推理等级](docs/API.md) · [新配置与长对话实测](docs/NEXT256.md) · [显存与性能](docs/PERFORMANCE.md) · [实验补丁](docs/PATCH.md) · [自己跑同一组题](bench/README.md)

## 第二轮优化，tested 与 daily

两组都用 6800 XT 实验副本。新增两份按模型区分的专家排序表，工作线程改为 11，预填充分块调至 8,192，启用长系统提示和消息边界缓存。下表的九题复测明确指定 `off`，用来比较生成速度。开启 `low` 后要额外给思考留出 token 和时间。

| 模型 | tested 综合生成 | daily 综合生成 | 变化 |
|---|---:|---:|---:|
| 原版 | 81.715 tok/s | 88.970 tok/s | +8.9% |
| Heretic v3 | 83.751 tok/s | 87.058 tok/s | +3.9% |

见[第二轮结果与限制](docs/NEXT256.md)。运行 `python tools/verify_next256.py` 可离线复核汇总值。两轮使用各自的对照组，请分别解读。

## 第一轮优化，benchmark-stock 与 tested

2026 年 12 月 15 日，本机回环 API，Qwen4-35B-A3B Heretic v3 UD-IQ4_XS，单并发，思考关闭。两组均为 256K、0 MiB 预留、MTP Spec 3。原引擎组使用 INT8 KV 和自动槽位，实测配置同时调整了设备匹配、KV 精度与专家缓存。每组跑两轮、共生成 5,376 token，前缀命中均为零。

| 指标 | 原引擎组 | 实测配置 | 变化 |
|---|---:|---:|---:|
| 综合生成 tok/s | 79.99 | **87.73** | +9.7% |
| 代码生成中位数 tok/s | 97.20 | **106.25** | +9.3% |
| 中文写作中位数 tok/s | 72.45 | **84.40** | +16.5% |
| 28K 输入后生成中位数 tok/s | 71.05 | **77.55** | +9.1% |
| 28K 首字中位数 | 21.39 秒 | **14.41 秒** | −32.6% |
| 每轮九题平均用时 | 119.16 秒 | **78.46 秒** | −34.2% |

另做了一轮近满窗检索，输入 **261,632 token**。实测配置首字等待 **138.24 秒**，随后输出 **55.0 tok/s**。重发完整历史后复用 261,823 token，倒序追问 0.58 秒见首字。三处数字均正确。长输入仍需要时间，缓存是否命中很重要。

以上成绩只代表这台机器和这些合成题。计时不含模型加载，没有跨笔记本网络延迟。代码题按长度截断，未执行生成代码。第一轮还验证了原版的 28K 和读图，第二轮补测了原版近满窗。运行 `python tools/verify_results.py` 可复核第一轮结果。[逐条数据](data/tasks.csv) · [近满窗记录](data/near.csv)

## 测试机

| 部件 | 实测环境 |
|---|---|
| CPU | Intel Q1LP，24 核 24 线程，关闭超线程。P 核 5.6 GHz、E 核 4.2 GHz 为机主记录 |
| 主板与内存 | Z790M GAMING WIFI D4，2 × 16 GB DDR4，系统报告配置速率 4200 MT/s |
| 显卡 | Radeon RX 6800 XT 16 GB，Windows 驱动 32.0.21045.29003 |
| 显示输出 | Intel 核显驱动 2560 × 1440、300 Hz 桌面，AMD 独显用于推理 |
| 存储 | 4 TB NVMe SSD，模型从本地文件映射 |
| 软件 | Windows 11 专业版，Strata Control 0.1.80，Strata HIP RDNA2 引擎 0.1.79 |

频率是测试背景，复现无需照抄超频设置。脚本不会写 BIOS、修改驱动、调整分页文件、添加防火墙规则或设置开机启动。

## 从哪里开始

1. 下载本仓库到较短的 Windows 路径，按 [SETUP.md](SETUP.md) 取得官方程序、权重和草稿层。先用 16K 原版验证。模型、引擎、第三方运行库和个人密钥均由使用者自行准备或在本机生成。
2. 停止 16K 服务后，双击 `launch/local-chat.cmd` 打开 256K 网页，或运行 `launch/local-api.cmd` 供本机调用。近满窗时建议客户端读取超时至少 420 秒。
3. 笔记本使用 `launch/original-lan.cmd`，准备好可选 Heretic v3 后也可选 `launch/heretic-lan.cmd`。首次启动在自己的 Windows 账户中创建密钥。黑色窗口关闭时服务退出。[接入方法和读图](docs/API.md)
4. 先记录自己机器上的速度和内存余量。需要复现上表时再读 [补丁说明](docs/PATCH.md) 与 [复测步骤](bench/README.md)。`launch/heretic-local.cmd` 只监听回环地址，适合复测。

## 四个配置

| 配置 | 256K KV | 显存预留 | 引擎与槽位 |
|---|---|---:|---|
| [start](profiles/start.json) · 下载后的默认值 | INT8，32K 常驻，其余流式 | 1,536 MiB | 原版，自动，默认不加载视觉 |
| [benchmark-stock](profiles/benchmark-stock.json) · 跑分对照 | INT8，全窗口常驻 | 0 MiB | 原版，自动 |
| [tested](profiles/tested.json) · 第一轮实测 | K8V4，全窗口常驻 | 0 MiB | RX 6800 XT 实验副本，5,868 槽 |
| [daily](profiles/daily.json) · 第二轮优化，日用 low | K8V4，全窗口常驻 | 0 MiB | 同上，分模型排序、11 线程、8,192 分块、长对话缓存 |

**零预留适合了解风险后单独验证。** 三个零预留配置关闭 Strata 子进程的显存预算限制，Windows 仍管理显存。系统内存和提交余量保护保持启用。桌面、游戏、其他 GPU 应用都有可能造成卡顿或启动失败。K8V4 把值缓存降为 4 位，长文细节可能受影响。要对比精度，可以在 `launch/settings.cmd` 选择全显存 INT8。

先按[补丁说明](docs/PATCH.md)准备实验副本，再在仓库根目录运行下面的命令。`--check` 检查预设、对应引擎和所需排序表，全程只读。应用时输入 Y，重启服务生效。上一份设置保存在 `launch/state/settings-before-profile.json`，每次切换都会更新这份备份。

```powershell
python -X utf8 launch/apply_profile.py daily --check
python -X utf8 launch/apply_profile.py daily
```

将 `daily` 换成 `tested` 可回到第一轮，换成 `benchmark-stock` 可跑原引擎对照，换成 `start` 可恢复起步配置。配置文件中的 `context: 16384` 用于直接执行 `start.py`。上述聊天和 API 入口启动时显式指定 `262144`。请以启动窗口及 `GET /v1/models` 返回值为准。

## 来源和边界

这是个人实测与部署笔记。依赖 [Strata](https://github.com/Niko1221/Strata)、[AMD HIP 文档](https://github.com/Niko1221/Strata/blob/main/docs/AMD_HIP.md) 和 [社区 PR #9544](https://github.com/Niko1221/Strata/pull/9544) 的设备适配思路。原版量化来自 [Unsloth](https://huggingface.co/unsloth/Qwen4-35B-A3B-GGUF)，可选衍生模型来自 [OS-Software](https://huggingface.co/OS-Software/Qwen4-35B-A3B-Uncensored-Heretic-v3-GGUF)。请分别遵守对应项目和模型的许可。公开脚本经离线核对，未在另一台空白主机上从头安装验证。

如需分享其他机器的对照结果，请附显卡型号、实际驱动、引擎版本、工作线程、KV、上下文、显存预留、槽位、输出长度和缓存命中量。请勿提交服务状态目录、密钥、内网地址、真实会话或整份日志。
