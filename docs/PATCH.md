# RX 6800 XT 的 RDNA23 实验路径

建议先用原版引擎测出自己的基线，再决定是否尝试实验版。模型版本与引擎版本是两个独立选项。

## 实测使用的版本

测试机使用 Strata Control 0.1.80 和 Windows HIP RDNA2 引擎 0.1.79，构建记录对应 [bda530469671](https://github.com/Niko1221/Strata/tree/bda530469671)。测试使用的是 `strata.exe`。同一包中的 `strata-q4-lite.exe` 有独立的设备判断，本次未测试该程序。

本机在原版可执行文件的副本上调整了设备匹配，把一条 6700 XT 记录改为匹配 6800 XT，沿用了已有计算内核。社区 [Strata PR #9544](https://github.com/Niko1221/Strata/pull/9544) 则在源码中保留旧记录并新增 6800 XT。两者都复用原有 RDNA2 路径，构建产物会有差异。本仓库只提供配置、方法和测量数据，未分发修改后的程序。

## 在本地生成实测副本

只适用于已核对来源的 **Windows HIP RDNA2 0.1.79** 包，目标独显应为 **RX 6800 XT 16 GB**。脚本只调整该构建中一条设备记录的显卡名称、架构引用、处理单元数、显存区间和 PCI 设备号。其他显卡或其他版本请保留原版。修改后的副本没有上游的发布签名保证。

先完成 [依赖安装](../SETUP.md)，关闭推理服务。在仓库根目录使用 PowerShell 运行第一条命令，仅在内存中生成并比对两个哈希。确认需要复现时再执行第二条，创建独立副本。任一摘要不符都会停止，已有同名文件时不会覆盖。

```powershell
python -X utf8 launch/prepare_rx6800xt.py
python -X utf8 launch/prepare_rx6800xt.py --write
```

生成副本不会启用补丁。按 [README](../README.md) 选择配置后重新启动。脚本已在测试机对照原始引擎验证，计算结果与跑分时使用的副本逐字节一致。源码构建是另一条可选路线。

## 从源码验证相同思路

以下是供开发者复现的构建路线。本次测速没有使用自行编译的程序。

1. 在独立目录准备上述引擎版本的源码，对照 [社区方案固定提交](https://github.com/Lokza/Strata/tree/a4834ca606fbda8f753f2e2f79e95911174b27c3) 中的 `engine/include/strata/core/rdna23_opt.hpp` 和 `engine/src/core/rdna23_match_test.cpp`。若使用其他版本，先确认其是否已支持此卡。
2. 确认匹配条件涵盖独显、wave32、`gfx1030`、HIP 报告的 36 或 72 个处理单元、14 至 18 GiB 显存和型号 6800 XT。只有在运行时缺少具体型号时才参考 PCI ID `0x73BF`。多个型号共享这个 ID，不能仅凭它选择路径。运行匹配测试，确认不会误选 RX 6800 和 RX 6900 XT。
3. 按 [Strata 的 AMD HIP 构建文档](https://github.com/Niko1221/Strata/blob/main/docs/AMD_HIP.md) 准备 Visual Studio 2022 的 C++ 工具、Python 和 Git。在 Strata 源码根目录的 PowerShell 会话中，以下命令指定 RDNA2 架构并构建测试。请先审阅对应版本的构建脚本与依赖。

   ```powershell
   $env:STRATA_HIP_ARCHS = 'gfx1030;gfx1031'
   & .\terminal\tools\hip\build_windows.bat tests
   ```

4. 在独立目录核对编译结果、HIP 依赖和版本兼容性。用配套的 `strata-device.exe --list-devices` 与 `strata-device.exe --selftest` 检查设备。保留 `launch/engine/` 中的官方基线，避免覆盖其文件。启动器从这里读取 DLL 路径，若编译产物需要另一套运行库，请在独立的 Strata 安装中测试。

## 接入和核验

原测试所用的 [256K 参数模块](../launch/tuning256.py) 分别比对原程序和实验副本的 SHA-256。自行编译所得的摘要通常与实测副本不同。确认来源、构建流程及依赖后，在本地工作副本中将经验证的程序放在 `launch/engine-rx6800xt/strata.exe`。从本仓库根目录读取摘要。

```powershell
Get-FileHash -Algorithm SHA256 -LiteralPath .\launch\engine\strata.exe, .\launch\engine-rx6800xt\strata.exe
```

原版摘要应与 `STOCK_SHA` 一致。仅对自己已验证的构建，在本地将 `TRIAL_SHA` 设为该实验程序的小写摘要，保留双重检查。摘要只能确认文件是否相同。缺少匹配副本时，启动器沿用原引擎、INT8 KV 和自动专家槽位，显存预留仍按用户配置生效。

本机普通补丁使用 `STRATA_RDNA23=1` 和 `STRATA_RDNA23_EXACT=0`，只应用于引擎子进程。检查日志中的实际 HIP 设备为 RX 6800 XT / gfx1030，出现 `armed CPU share`，且没有 `STRATA_RDNA23=1 refused`。复用旧路径时部分日志可能仍写着 6700 XT。再核对实际启动参数中的 `--kv k8v4`、`--expert-cache 5868` 和 `--spec 3`。若有任一差异，单独记录该轮配置。

## 对照与回退

只测补丁时，保持同一模型、INT8、自动专家槽位、同一预留量和同一批输入。另行测试 K8V4 与固定槽位的组合收益。0 MiB 预留属于这台专用主机的实验条件，其他桌面可能因显存紧张而明显卡顿。出现问题时切回原版引擎，选择 32K 常驻与 768 MiB 或更高预留，重启服务。上下文上限仍可保持 256K。
