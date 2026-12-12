#!/bin/bash
# Archytas 主线内核 boot.img 打包脚本
# 用法：./build_mainline_boot.sh <内核构建目录> <archytas.dtb> <initramfs.cpio.gz> [输出文件名]
#
# 依据设备树 BoardConfig.mk：
#   BOARD_KERNEL_BASE=0x40078000  BOARD_KERNEL_PAGESIZE=2048
#   BOARD_RAMDISK_OFFSET=0x11a88000  BOARD_KERNEL_TAGS_OFFSET=0x07808000
#   BOARD_BOOTIMG_HEADER_VERSION=1  BOARD_BOOTIMAGE_PARTITION_SIZE=33554432
set -euo pipefail

KERNEL_DIR=${1:?用法: $0 <内核目录> <dtb> <initramfs.cpio.gz> [out]}
DTB=${2:?缺 dtb}
INITRD=${3:?缺 initramfs}
OUT=${4:-boot-mainline.img}

KERNEL="$KERNEL_DIR/arch/arm64/boot/Image.gz"
[ -f "$KERNEL" ] || { echo "找不到 $KERNEL（先 make ARCH=arm64 Image.gz）"; exit 1; }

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
  --cmdline "console=ttyS0,921600n8 loglevel=8 ignore_loglevel panic=10" \
  -o "$OUT"

SIZE=$(stat -c%s "$OUT")
echo "输出: $OUT  ${SIZE} 字节"
if [ "$SIZE" -gt 33554432 ]; then
  echo "警告: 超过 boot 分区 32 MiB，必须裁剪内核或换小 initramfs"
fi

cat <<'EOF'

刷机前务必：
1) 备份原 boot：python mtk r boot boot-stock-backup.img
2) 只刷 boot，不碰 dtbo / vbmeta / system
3) AVB 已关闭验证（刷过自定义内核说明这一步已做过）；若提示校验失败：
   python mtk w vbmeta --disable-verification vbmeta.img
4) 回退：python mtk w boot boot-stock-backup.img
EOF
