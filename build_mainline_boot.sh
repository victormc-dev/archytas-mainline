#!/bin/bash
# Archytas 主线内核 boot.img 打包脚本
# 用法：./build_mainline_boot.sh <内核构建目录> <dtb> <initramfs.cpio.gz> [输出文件名]
#
# 依据 TWRP 设备树 BoardConfig.mk：
#   BOARD_BOOTIMG_HEADER_VERSION=1   BOARD_KERNEL_PAGESIZE=2048
#   BOARD_KERNEL_BASE=0x40078000     BOARD_KERNEL_TAGS_OFFSET=0x07808000
#   BOARD_RAMDISK_OFFSET=0x11a88000  BOARD_BOOTIMAGE_PARTITION_SIZE=33554432
# 注意 header v1 没有独立 dtb 字段，DTB 拼在 kernel 后面（Image.gz-dtb），
# mkbootimg 与本仓库的 mkbootimg_v1.py 都会做这个拼接。
#
# 有 AOSP 的 mkbootimg 就用它；没有就用纯 Python 的 mkbootimg_v1.py（已用官方
# 32 MiB 镜像往返重打包验证为字节一致）。
set -euo pipefail

KERNEL_DIR=${1:?用法: $0 <内核目录> <dtb> <initramfs.cpio.gz> [out]}
DTB=${2:?缺 dtb}
INITRD=${3:?缺 initramfs}
OUT=${4:-boot-mainline.img}

KERNEL="$KERNEL_DIR/arch/arm64/boot/Image.gz"
[ -f "$KERNEL" ] || { echo "找不到 $KERNEL（先 make ARCH=arm64 Image.gz）"; exit 1; }
[ -f "$DTB" ] || { echo "找不到 dtb: $DTB"; exit 1; }
[ -f "$INITRD" ] || { echo "找不到 initramfs: $INITRD"; exit 1; }

CMDLINE="console=ttyS0,921600n8 loglevel=8 ignore_loglevel panic=10"
HERE=$(cd "$(dirname "$0")" && pwd)

if command -v mkbootimg >/dev/null 2>&1; then
    echo "[mkbootimg] AOSP 工具"
    mkbootimg \
      --header_version 1 \
      --kernel "$KERNEL" \
      --dtb "$DTB" \
      --ramdisk "$INITRD" \
      --base 0x40078000 \
      --kernel_offset 0x00008000 \
      --ramdisk_offset 0x11a88000 \
      --tags_offset 0x07808000 \
      --pagesize 2048 \
      --cmdline "$CMDLINE" \
      -o "$OUT"
else
    echo "[mkbootimg_v1.py] 没有 AOSP mkbootimg，用本仓库的 Python 打包器"
    python3 "$HERE/mkbootimg_v1.py" pack \
      --kernel "$KERNEL" \
      --dtb "$DTB" \
      --ramdisk "$INITRD" \
      --base 0x40000000 \
      --kernel-offset 0x80000 \
      --ramdisk-offset 0x11b00000 \
      --tags-offset 0x7880000 \
      --page-size 2048 \
      --header-version 1 \
      --cmdline "$CMDLINE" \
      --pad-size 33554432 \
      --out "$OUT"
fi

SIZE=$(stat -c%s "$OUT" 2>/dev/null || stat -f%z "$OUT")
echo "输出: $OUT  ${SIZE} 字节"
if [ "$SIZE" -gt 33554432 ]; then
  echo "警告: 超过 boot 分区 32 MiB，必须裁剪内核或换小 initramfs"
  exit 1
fi

echo "--- 头部自检 ---"
python3 "$HERE/mkbootimg_v1.py" info "$OUT" || true

cat <<'EOF'

刷机前务必：
1) 备份原 boot：python mtk r boot boot-stock-backup.img
2) 只刷 boot，不碰 dtbo / vbmeta / system / nvram
3) 跑崩了强制重启进 TWRP，读日志：
   adb shell "cat /proc/last_kmsg > /tmp/last.txt" && adb pull /tmp/last.txt
4) 回退：python mtk w boot boot-stock-backup.img
EOF
