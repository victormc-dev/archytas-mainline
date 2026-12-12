// 最小 init：证明主线内核进到了用户态，并把证据写进 pstore
// 没有串口，所以所有"信号"都通过 /dev/kmsg 打，pstore console 会把它落进
// 0x47cdf000 那块 RAM，重启进 TWRP 后 /proc/last_kmsg 里能看到。
#define _GNU_SOURCE
#include <fcntl.h>
#include <stdio.h>
#include <string.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>

static int kmsg_fd = -1;

static void klog(const char *s)
{
	if (kmsg_fd >= 0)
		write(kmsg_fd, s, strlen(s));
}

static void dump_file(const char *path, const char *tag, int max_lines)
{
	int fd = open(path, O_RDONLY);
	char buf[4096];
	if (fd < 0) {
		klog(tag);
		klog("(open failed)\n");
		return;
	}
	int n = read(fd, buf, sizeof(buf) - 1);
	close(fd);
	if (n <= 0)
		return;

	buf[n] = 0;
	klog(tag);
	klog("\n");
	/* 只取前 max_lines 行，避免把 256KB 的 pstore 区灌满 */
	char *p = buf;
	for (int i = 0; i < max_lines && p; i++) {
		char *nl = strchr(p, '\n');
		if (nl) {
			*nl = 0;
			klog(p);
			klog("\n");
			p = nl + 1;
		} else {
			klog(p);
			klog("\n");
			break;
		}
	}
}

int main(void)
{
	kmsg_fd = open("/dev/kmsg", O_WRONLY);
	if (kmsg_fd < 0)
		kmsg_fd = open("/dev/console", O_WRONLY);

	klog("ARCHYTAS_INIT_REACHED uid=0\n");

	mount("proc", "/proc", "proc", 0, NULL);
	mount("sysfs", "/sys", "sysfs", 0, NULL);
	mount("devtmpfs", "/dev", "devtmpfs", 0, NULL);
	klog("ARCHYTAS_MOUNTS_OK\n");

	dump_file("/proc/version", "ARCHYTAS_VERSION:", 2);
	dump_file("/proc/cmdline", "ARCHYTAS_CMDLINE:", 2);
	dump_file("/proc/cpuinfo", "ARCHYTAS_CPUINFO:", 3);
	dump_file("/proc/interrupts", "ARCHYTAS_IRQS:", 6);
	dump_file("/sys/class/mmc_host/mmc0/mmc0:0001/name", "ARCHYTAS_EMMC:", 1);

	/* 有 /sys/fs/pstore 说明 pstore 注册成功了 */
	if (access("/sys/fs/pstore", F_OK) == 0)
		klog("ARCHYTAS_PSTORE_SYSFS_OK\n");

	klog("ARCHYTAS_IDLE\n");
	/* 心跳：每 10 秒一条，能证明内核没挂、调度还在跑 */
	for (int i = 0;; i++) {
		char m[64];
		snprintf(m, sizeof(m), "ARCHYTAS_ALIVE tick=%d\n", i);
		klog(m);
		sleep(10);
	}
	return 0;
}
