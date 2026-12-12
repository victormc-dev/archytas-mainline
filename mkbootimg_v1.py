#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
mkbootimg_v1.py —— 纯 Python 的 Android boot image 打包/解包工具（header v0/v1/v2）

为什么不用 AOSP 的 mkbootimg：Windows / 精简 Linux 环境里经常没有它。
这里只依赖标准库，字段布局与 AOSP system/tools/mkbootimg/include/bootimg/bootimg.h 一致。

子命令：
  info    <boot.img>                     打印头部字段
  unpack  <boot.img> --dir <out>          拆出 kernel / ramdisk / (v2)dtb
  pack    --kernel K --ramdisk R [--dtb D] --out O
          [--base 0x40078000] [--kernel-offset 0x8000]
          [--ramdisk-offset 0x11a88000] [--tags-offset 0x07808000]
          [--second-offset 0xf00000] [--os-version 0x12000133]
          [--page-size 2048] [--cmdline "..."] [--header-version 1]
          [--pad-size 33554432]

MTK 约定（本机 TWRP 的 BoardConfig.mk）：
  base 0x40078000 / kernel_offset 0x8000 / ramdisk_offset 0x11a88000
  tags_offset 0x07808000 / page_size 2048 / header_version 1
  BOARD_KERNEL_IMAGE_NAME = Image.gz-dtb
header v1 没有独立的 dtb 字段，DTB 直接拼在 kernel 后面（就是 Image.gz-dtb 的做法），
所以 pack 时给了 --dtb 会自动做 "kernel + dtb" 的拼接，并把 kernel_size 写成总长。
"""

import argparse
import hashlib
import struct
import sys
from pathlib import Path

MAGIC = b"ANDROID!"
V0_HDR_SIZE = 1632
V1_HDR_SIZE = 1648
V2_HDR_SIZE = 1660
FDT_MAGIC = 0xD00DFEED


def parse_hdr(data: bytes) -> dict:
    if data[:8] != MAGIC:
        raise SystemExit("不是 boot image（magic 不对）")
    fields = struct.unpack_from("<10I", data, 8)
    (kernel_size, kernel_addr, ramdisk_size, ramdisk_addr, second_size,
     second_addr, tags_addr, page_size, header_version, os_version) = fields
    off = 48
    name = data[off:off + 16].split(b"\x00")[0].decode("utf-8", "replace")
    off += 16
    cmdline = data[off:off + 512].split(b"\x00")[0].decode("utf-8", "replace")
    off += 512
    img_id = data[off:off + 32]
    off += 32
    extra_cmdline = data[off:off + 1024].split(b"\x00")[0].decode("utf-8", "replace")
    off += 1024
    hdr = dict(
        kernel_size=kernel_size, kernel_addr=kernel_addr,
        ramdisk_size=ramdisk_size, ramdisk_addr=ramdisk_addr,
        second_size=second_size, second_addr=second_addr,
        tags_addr=tags_addr, page_size=page_size,
        header_version=header_version, os_version=os_version,
        name=name, cmdline=cmdline, id=img_id.hex(), extra_cmdline=extra_cmdline,
        header_size=V0_HDR_SIZE,
    )
    if header_version >= 1:
        rec_size, rec_off, hdr_size = struct.unpack_from("<IQI", data, off)
        hdr.update(recovery_dtbo_size=rec_size,
                   recovery_dtbo_offset=rec_off,
                   header_size=hdr_size)
        off += 16
    if header_version >= 2:
        dtb_size, dtb_addr = struct.unpack_from("<IQ", data, off)
        hdr.update(dtb_size=dtb_size, dtb_addr=dtb_addr)
    return hdr


def _align(n: int, page: int) -> int:
    return (n + page - 1) // page * page


def read_image(path: Path):
    data = path.read_bytes()
    h = parse_hdr(data)
    page = h["page_size"]
    hdr_page = _align(h["header_size"], page)
    pos = hdr_page
    kernel = data[pos:pos + h["kernel_size"]]
    pos += _align(h["kernel_size"], page)
    ramdisk = data[pos:pos + h["ramdisk_size"]]
    pos += _align(h["ramdisk_size"], page)
    second = data[pos:pos + h["second_size"]]
    pos += _align(h["second_size"], page)
    rec = b""
    if h.get("recovery_dtbo_size"):
        rec = data[pos:pos + h["recovery_dtbo_size"]]
        pos += _align(h["recovery_dtbo_size"], page)
    dtb = b""
    if h.get("dtb_size"):
        dtb = data[pos:pos + h["dtb_size"]]
    return h, kernel, ramdisk, second, rec, dtb, data


def looks_like_fdt(blob: bytes) -> bool:
    return len(blob) >= 4 and struct.unpack(">I", blob[:4])[0] == FDT_MAGIC


def cmd_info(args):
    h, kernel, ramdisk, second, rec, dtb, data = read_image(Path(args.image))
    page = h["page_size"]
    print(f"文件              {args.image}  {len(data)} 字节 ({len(data)/1024/1024:.2f} MiB)")
    print(f"header_version    {h['header_version']}   header_size {h['header_size']}")
    print(f"page_size         {page}")
    print(f"kernel            size {h['kernel_size']:>9}  addr 0x{h['kernel_addr']:08x}")
    print(f"ramdisk           size {h['ramdisk_size']:>9}  addr 0x{h['ramdisk_addr']:08x}")
    print(f"second            size {h['second_size']:>9}  addr 0x{h['second_addr']:08x}")
    print(f"tags_addr         0x{h['tags_addr']:08x}")
    if h["header_version"] >= 1:
        print(f"recovery_dtbo     size {h['recovery_dtbo_size']}  offset {h['recovery_dtbo_offset']}")
    if h["header_version"] >= 2:
        print(f"dtb               size {h['dtb_size']}  addr 0x{h['dtb_addr']:08x}")
    print(f"cmdline           {h['cmdline']!r}")
    print(f"sha256 kernel     {hashlib.sha256(kernel).hexdigest()}")
    if h["ramdisk_size"]:
        print(f"sha256 ramdisk    {hashlib.sha256(ramdisk).hexdigest()}")

    # v1 的 DTB 是拼在 kernel 末尾的，这里把尾巴认出来
    if h["header_version"] <= 1 and kernel:
        for probe in (kernel[-0x40000:], kernel[-0x1000:]):
            idx = probe.rfind(struct.pack(">I", FDT_MAGIC))
            if idx >= 0:
                tail = probe[idx:]
                if looks_like_fdt(tail):
                    print(f"kernel 尾部含 DTB  {len(tail)} 字节（偏移 {h['kernel_size']-len(tail)}）")
                    break
        else:
            print("kernel 尾部没有发现 FDT 魔数（可能是纯 Image.gz-dtb 之外的格式）")


def cmd_unpack(args):
    out = Path(args.dir)
    out.mkdir(parents=True, exist_ok=True)
    h, kernel, ramdisk, second, rec, dtb, _ = read_image(Path(args.image))
    (out / "kernel.bin").write_bytes(kernel)
    (out / "ramdisk.bin").write_bytes(ramdisk)
    if second:
        (out / "second.bin").write_bytes(second)
    if rec:
        (out / "recovery_dtbo.bin").write_bytes(rec)
    if dtb:
        (out / "dtb.bin").write_bytes(dtb)
    # 把 v1 尾部 DTB 也单独切出来，方便对比
    if h["header_version"] <= 1 and looks_like_fdt(kernel[-0x1000:]) is False:
        idx = kernel.rfind(struct.pack(">I", FDT_MAGIC))
        if idx >= 0 and looks_like_fdt(kernel[idx:]):
            (out / "dtb_from_kernel.bin").write_bytes(kernel[idx:])
            (out / "kernel_only.bin").write_bytes(kernel[:idx])
    (out / "header.txt").write_text(
        "\n".join(f"{k}={v}" for k, v in h.items()) + "\n", encoding="utf-8")
    print(f"已拆到 {out}/：kernel.bin ramdisk.bin" +
          (" dtb_from_kernel.bin" if (out / 'dtb_from_kernel.bin').exists() else ""))


def cmd_pack(args):
    kernel = Path(args.kernel).read_bytes()
    ramdisk = Path(args.ramdisk).read_bytes() if args.ramdisk else b""
    dtb = Path(args.dtb).read_bytes() if args.dtb else b""
    page = args.page_size

    if args.header_version >= 2:
        if dtb:
            raise SystemExit("header v2 用独立 dtb 字段，不要拼进 kernel；本工具暂不支持 v2 打包")
        kernel_blob = kernel
        dtb_size, dtb_addr = 0, 0
    else:
        kernel_blob = kernel + dtb
        dtb_size, dtb_addr = 0, 0

    cmdline = args.cmdline or ""
    if len(cmdline.encode()) > 512:
        raise SystemExit("cmdline 超过 512 字节")

    kernel_addr = args.base + args.kernel_offset
    ramdisk_addr = args.base + args.ramdisk_offset
    tags_addr = args.base + args.tags_offset

    hdr = bytearray(V1_HDR_SIZE if args.header_version == 1 else V0_HDR_SIZE)
    struct.pack_into("<8s", hdr, 0, MAGIC)
    struct.pack_into("<10I", hdr, 8,
                     len(kernel_blob), kernel_addr,
                     len(ramdisk), ramdisk_addr,
                     0, args.base + args.second_offset, tags_addr, page,
                     args.header_version, args.os_version)
    struct.pack_into("<16s", hdr, 48, b"")
    struct.pack_into("<512s", hdr, 64, cmdline.encode())
    # AOSP 的 id 只对 kernel + ramdisk + second 做 SHA1，不含 cmdline（实测官方镜像吻合）
    id_bytes = hashlib.sha1(kernel_blob + ramdisk).digest()[:20]
    hdr[576:608] = id_bytes + b"\x00" * 12
    # extra_cmdline 与 name 保持空
    if args.header_version == 1:
        struct.pack_into("<IQI", hdr, V0_HDR_SIZE, 0, 0, V1_HDR_SIZE)

    body = bytearray()
    body += hdr
    body += b"\x00" * (_align(len(hdr), page) - len(hdr))
    body += kernel_blob
    body += b"\x00" * (_align(len(kernel_blob), page) - len(kernel_blob))
    body += ramdisk
    body += b"\x00" * (_align(len(ramdisk), page) - len(ramdisk))

    if args.pad_size:
        if len(body) > args.pad_size:
            raise SystemExit(f"内容 {len(body)} 超过 pad-size {args.pad_size}")
        body += b"\x00" * (args.pad_size - len(body))

    Path(args.out).write_bytes(bytes(body))
    print(f"输出 {args.out}  {len(body)} 字节 ({len(body)/1024/1024:.2f} MiB)")
    print(f"  kernel_blob {len(kernel_blob)} (Image {len(kernel)} + dtb {len(dtb)})")
    print(f"  kernel_addr 0x{kernel_addr:08x}  ramdisk_addr 0x{ramdisk_addr:08x}  tags 0x{tags_addr:08x}")
    if args.pad_size and len(body) > 32 * 1024 * 1024:
        print("  警告：超过 boot 分区 32 MiB")


def main():
    p = argparse.ArgumentParser(description="boot image packer/unpacker (v0/v1)")
    sub = p.add_subparsers(dest="cmd", required=True)

    pi = sub.add_parser("info")
    pi.add_argument("image")
    pi.set_defaults(func=cmd_info)

    pu = sub.add_parser("unpack")
    pu.add_argument("image")
    pu.add_argument("--dir", default="unpacked")
    pu.set_defaults(func=cmd_unpack)

    pp = sub.add_parser("pack")
    pp.add_argument("--kernel", required=True)
    pp.add_argument("--ramdisk", default="")
    pp.add_argument("--dtb", default="")
    pp.add_argument("--out", required=True)
    pp.add_argument("--base", type=lambda x: int(x, 0), default=0x40078000)
    pp.add_argument("--kernel-offset", type=lambda x: int(x, 0), default=0x00008000)
    pp.add_argument("--ramdisk-offset", type=lambda x: int(x, 0), default=0x11A88000)
    pp.add_argument("--tags-offset", type=lambda x: int(x, 0), default=0x07808000)
    pp.add_argument("--page-size", type=int, default=2048)
    pp.add_argument("--cmdline", default="")
    pp.add_argument("--header-version", type=int, default=1)
    pp.add_argument("--second-offset", type=lambda x: int(x, 0), default=0x00F00000)
    pp.add_argument("--os-version", type=lambda x: int(x, 0), default=0)
    pp.add_argument("--pad-size", type=lambda x: int(x, 0), default=33554432)
    pp.set_defaults(func=cmd_pack)

    args = p.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
