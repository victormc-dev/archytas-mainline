# archytas-mainline

小爱老师 Wi-Fi 版（Xiaomi **Archytas**，MT6761 / MT6765 家族，512 MiB）跑**主线 Linux 内核**的设备树与起步材料。

主线 `arch/arm64/boot/dts/mediatek/` 下没有任何 mt6765 / mt6761 的设备树（2020 年那套 `add mt6765 support` 补丁没有合入），但驱动层齐了：`clk-mt6765`、`pinctrl-mt6765`、`mtk-pmic-wrap`（`mediatek,mt6765-pwrap` + MT6357）、`mt6357-regulator`、`8250_mtk`（`mediatek,mt6577-uart`）。所以这里做的是**自己写 SoC 描述**，不是改驱动。

## 现状

| 项 | 状态 |
|---|---|
| `archytas.dts` 编译 | ✅ Linux 6.12，`make ARCH=arm64 mediatek/archytas.dtb` 通过，无 warning，产出 4171 B |
| 打包 boot.img | ✅ 自研 `mkbootimg_v1.py`，与官方 AOSP 镜像往返重打包**字节一致** |
| 主线 Image.gz | ✅ GitHub Actions 交叉编译产出 25,726,239 B（解压 70.8 MB），刷机 run [48990400392](https://github.com/victormc-dev/archytas-mainline/actions/runs/48990400392) 耗时约 35 分钟 |
| boot.img | ✅ `mainline-6.12-r1` release：32 MiB、header v1、kernel+dtb 追加、288 KB initramfs |
| 运行 | ⏳ 未上机。刷机与取日志步骤见 `刷机与取日志.txt` |
| GPU / 音频 / Wi-Fi / 面板 | ❌ 主线无驱动，不在第一阶段范围 |

## 文件

- `archytas.dts` —— 单文件自包含设备树（GICv3 / sysirq / 13 MHz timer / topckgen / infracfg / apmixedsys / pinctrl / pwrap / UART0 / eMMC0 / 按键 / pstore 保留区）
- `archytas.dts使用说明.txt` —— 与 vendor `mt6761.dts` 的对应表、编译打包步骤、已知缺口
- `build_mainline_boot.sh` —— 按 `BoardConfig.mk` 的 base `0x40078000`、ramdisk offset `0x11a88000`、tags `0x07808000`、pagesize 2048、header v1 打包，并检查 32 MiB 分区上限
- `mainline-pstore.config` —— 内核要开的 pstore 项
- `无串口取日志.txt` —— **没有串口**时如何拿到主线 dmesg（复用 MTK 自己的 pstore 区）
- `archytas-mainline-起步包.txt` —— 可行性核对、三张清单、推进顺序、风险回退
- `dtb/archytas.dtb` —— 已编译产物
- `mkbootimg_v1.py` —— 纯 Python 的 boot image 打包/解包器（header v0/v1），无 AOSP 工具时兜底
- `打包boot说明.txt` —— 打包链的验证证据、本机编译 Image.gz 与一条命令打包的步骤、地址等价关系
- `initramfs/init.c` —— 最小静态 aarch64 init，向 `/dev/kmsg` 打 `ARCHYTAS_*` 心跳
- `.github/workflows/build.yml` —— CI 全流程：取 6.12 源码 → 放 DTS → 交叉编译 Image.gz+dtb → 编 initramfs → `mkbootimg_v1.py` 打包 → 上传产物
- `刷机与取日志.txt` —— 刷机三选一、`/proc/last_kmsg` 七个信号判读、回退、LK 传 DT 的风险
- `out/` —— CI 产物本地副本（boot.img / Image.gz / dtb / config）
- `reference/` —— 原厂反编译 `wifi_stock.dts` 与主线 `mt6765-clk.h`

## 没有串口怎么办

这块板子的 vendor 内核（TWRP 用的那个）本来就在 `0x47c90000`（`0xe0000`）跑 pstore/ramoops，`/proc/last_kmsg` 就是从那儿读的，MTK 重启不清这段 RAM。两侧持久区签名算法一致（`PERSISTENT_RAM_SIG = 0x43474244`，console 区传入 sig 为 0，头部 12 字节 `u32 sig + start + size`），所以把主线 console 区压在 vendor console 区同一物理地址 `0x47cdf000`、大小 `0x40000` 即可：

```
刷 boot → 开机跑 → 长按电源 10 秒 → 进 TWRP
adb shell "cat /proc/last_kmsg > /tmp/last.txt" && adb pull /tmp/last.txt
```

有 `Linux version` 就说明内核起来了；没有说明死在 ramoops probe 之前（约开机 1 秒内），查 MMU / 内存布局 / DTB 传参。

**注意**：若 LK 自己持有一份 DT 并通过 x0 传给内核，内核不会用我们追加在 Image.gz 尾部的 `archytas.dtb`，ramoops 节点就不存在、日志必然为空。这种情况需要从 LK 侧替换 DTB（`bootable/bootloader/lk` 里编 `archytas.dtb` 进它的 dtb 列表，或写进 dtbo 分区）。

## 已知缺口

- PMIC 节点空着：主线 `mt6397` MFD 的 `platform_get_irq` 是硬性的，需要先知道 PMIC INT 接哪根 EINT/GPIO。当前 eMMC 用 fixed-regulator 顶 3.3 V。
- eMMC 借 `mediatek,mt8183-mmc` 的 data（主线无 mt6765 compatible），52 MHz / 3.3 V 阶段差异不大；失败就换 `mediatek,mt6779-mmc`。
- DSI 面板、MTK AFE 音频、CONSYS 无线均未做。
