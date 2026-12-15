# Windows 上准备 Strata、Qwen4 和 MTP

以下各步适用于这个仓库里的启动器。请先阅读并遵守 [Strata](https://github.com/Niko1221/Strata)、[Qwen](https://huggingface.co/Qwen/Qwen4-35B-A3B)、各量化版本和转换工具的许可及使用条款。仓库不附带这些程序或模型。请在自己的电脑上从相应发布方取得文件，核对来源和校验值。版本按原测试环境固定，后续发布的包未验证。

建议使用 Windows x64、PowerShell 7、支持 gfx1030 的 AMD 驱动和路径较短的本地 NTFS 目录。原版保留下载文件和全部中间件，建议从空目录预留 65 GB 磁盘空间。两版共存建议预留 110 GB。显存和系统内存的需求另计。32 GB 主机转换时先退出推理服务，逐项执行。转换会映射大型文件，本脚本和同一目录的服务共用互斥锁，无法阻止其他目录的应用占用内存。

## 1. 解压两个官方程序包

从 [v0.2.31](https://github.com/Niko1221/Strata/releases/tag/v0.2.31) 取得 `strata-control-0.1.80-windows-x86_64.zip`，从 [v0.2.30](https://github.com/Niko1221/Strata/releases/tag/v0.2.30) 取得 `strata-q4-lite-0.1.79-windows-x86_64-hip-rdna2.tar.gz`。两个文件放在仓库根目录。Control 自带 Python 3.12 和运行依赖。引擎包自带 HIP 运行库，请保留所有文件及相对目录结构。

在仓库根目录打开 PowerShell 7，首次安装时执行以下命令。后续命令也从仓库根目录执行。

```powershell
$ErrorActionPreference = 'Stop'
$control = '.\strata-control-0.1.80-windows-x86_64.zip'
$engine = '.\strata-q4-lite-0.1.79-windows-x86_64-hip-rdna2.tar.gz'
if ((Get-FileHash $control -Algorithm SHA256).Hash -ne '4fc1cac2b13fc1d9d7691c318e629ff433e6815c7b40ea1c6b56d4cf40681374') { throw 'Control 校验失败' }
if ((Get-FileHash $engine -Algorithm SHA256).Hash -ne '42a5891e5c43e4141d5eeaf740be4b5740c8d43a8c4f7c317e1acb2bbc6537ee') { throw '引擎校验失败' }
if ((Test-Path .\launch\control) -or (Test-Path .\launch\engine)) { throw '请使用空的依赖目录' }
Expand-Archive -LiteralPath $control -DestinationPath .\launch\control
New-Item -ItemType Directory -Path .\launch\engine | Out-Null
tar.exe -xf $engine -C .\launch\engine
if ($LASTEXITCODE -ne 0) { throw '引擎解压失败' }
New-Item -ItemType Directory -Force -Path .\launch\models | Out-Null
Get-Item .\launch\control\python\python.exe, .\launch\engine\strata.exe
```

若文件位于更深一层的同名目录，请先调整目录层级。原版引擎应位于 `launch/engine/strata.exe`。实验副本与原版目录分开，详情见仓库首页。

## 2. 原版 GGUF 和可选读图

从 [Unsloth 的 ModelScope 版本](https://www.modelscope.cn/models/unsloth/Qwen4-35B-A3B-GGUF/files?revision=0cf55b45d14d0748b18b60b317acef3f8acf6091) 取得下表文件。也可从 [Unsloth 的 Hugging Face 页面](https://huggingface.co/unsloth/Qwen4-35B-A3B-GGUF) 取得相同哈希的文件。直接放到 `launch/models/` 下，保留文件名，无需保留下载源的量化子目录。

| 用途 | 发布目录中的相对路径 |
|---|---|
| 主分片 | `UD-IQ4_XS/Qwen4-35B-A3B-UD-IQ4_XS-00001-of-00002.gguf` |
| 共享 PLE 嵌入表 | `UD-Q4_K_XL/Qwen4-35B-A3B-UD-Q4_K_XL-00002-of-00002.gguf` |
| 读图，可选 | `mmproj-BF16.gguf` |

Control 0.1.80 对该量化指定了统一的第二分片文件名，故两个分片的量化后缀不同。第一分片约 20.52 GB，第二分片约 11.52 GB。请勿合并。下列命令按 Control 的清单检查 SHA-256，随后依次生成 40 层主干、兼容 BF16 的 pack、均匀专家排序表和完成标记。

```powershell
.\launch\control\python\python.exe -B -X utf8 .\launch\prepare_models.py original
```

有读图文件时再运行校验。未准备该文件时可以先用文字功能。

```powershell
.\launch\control\python\python.exe -B -X utf8 .\launch\prepare_models.py vision
```

## 3. 准备默认启用的 Q8 草稿层

此配置使用 [Qwen4 原始 BF16 检查点](https://huggingface.co/Qwen/Qwen4-35B-A3B/tree/e45bb9529f2e6c3f4c2c91984926a3e1619f296d) 中的 31 个 MTP 张量。已有同一版本的 `mtp-manifest.json` 和配套的 `tensors/` 时，放在 `launch/models/mtp-bf16/` 即可跳过下一条联网命令。

如需自行获取数据，可使用 Control 附带的取数工具。下面是**唯一需要联网的脚本步骤**，它会向 Hugging Face 请求约 1.72 GB 的张量和相关元数据。请保留完整的 `--repo` 参数，该工具的默认源对应另一款模型。

```powershell
.\launch\control\python\python.exe -B -X utf8 .\launch\control\tools\mtp_fetch.py fetch --out .\launch\models\mtp-bf16 --repo 'https://huggingface.co/Qwen/Qwen4-35B-A3B/resolve/e45bb9529f2e6c3f4c2c91984926a3e1619f296d/'
```

确认上一步成功后，执行本地校验和转换。该步骤调用 `mtp_pack.py --experts q8_0` 和 `mtp_rt.py`，复制中文草稿词表。请勿直接用下载页里的单个 MTP GGUF 替代运行目录。

```powershell
.\launch\control\python\python.exe -B -X utf8 .\launch\prepare_models.py mtp
```

## 4. 可选 Heretic v3

先完成原版准备。请阅读 [OS-Software 的模型卡、NOTICE 和许可](https://huggingface.co/OS-Software/Qwen4-35B-A3B-Uncensored-Heretic-v3-GGUF/tree/a31d2884817f3a887bf3df014d9ac4106a287b18)。这个衍生模型调整了安全对齐行为，输出风险和原版不同。将原始 `NOTICE.txt` 与 `Qwen4-35B-A3B-Uncensored-Heretic-v3-UD-IQ4_XS-00001-of-00002.gguf` 放在 `launch/models-heretic-v3/`。请保留发布方提供的许可和署名信息。转换工具校验文件摘要、分词器和清单中 44 个张量的来源与变化，生成启动器读取的 `prepared.json`。两版复用同一份 PLE、读图文件和 MTP。

```powershell
.\launch\control\python\python.exe -B -X utf8 .\launch\prepare_models.py heretic
```

## 5. 验证启动

从 16K、本机回环地址开始。下列命令不会自动打开浏览器。在第二个 PowerShell 窗口运行 `Invoke-RestMethod http://127.0.0.1:18080/v1/models`，查询模型名和窗口长度。在启动窗口按 Ctrl+C 停止，再按首页说明切换到 256K。

```powershell
.\launch\control\python\python.exe -B -X utf8 .\launch\start.py --context 16384 --no-browser
```

- 仅验证主干时可在上条命令末尾加 `--spec 0`，跳过草稿层。常规启动仍需要完成第 3 步。
- 读图和 256K 性能档只在对应的 256K 启动方式生效。首次验证优先使用原版引擎和非零显存预留。测试机的零预留配置可能使其他桌面环境卡顿或无法启动。
- 转换脚本拒绝覆盖成品。若转换中断，请先确认服务和工具已退出，核实报错，再单独移走失败步骤留下的 `*.building`。重做 MTP 时也需检查临时的 `mtp-bf16/mtp-q8_0.gguf`。重做 Heretic 时需核实 `prepared.json`。请勿手工伪造完成标记。
- 若准备向他人分享结果，只提供经脱敏的参数和统计数据。请勿提交本地运行目录、模型、二进制、会话、日志或密钥。
