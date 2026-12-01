# ============================================================================
# Makefile — yuchenos-ci 本地快捷入口
# ============================================================================
SHELL := /usr/bin/env bash
REPO   := $(PWD)
QEMU   ?= $(HOME)/qemu-user/qemu.sh
SCRIPTS:= $(REPO)/scripts

.PHONY: help check-kvm install-qemu regress syntax clean

help:
	@echo "可用目标："
	@echo "  make check-kvm      诊断 /dev/kvm（无需 root）"
	@echo "  make install-qemu   用户态安装 QEMU（无需 root）"
	@echo "  make regress ISO=/path/x.iso   对一个 ISO 跑回归"
	@echo "  make syntax         校验所有脚本语法"
	@echo "  make clean          清理回归临时日志"

check-kvm:
	bash $(SCRIPTS)/kvm-node-setup.sh --check-only

install-qemu:
	bash $(SCRIPTS)/qemu-userspace-install.sh $(HOME)/qemu-user

regress:
	@test -n "$(ISO)" || { echo "用法: make regress ISO=/path/to/x.iso"; exit 1; }
	QEMU_BIN=$(QEMU) bash $(SCRIPTS)/regress_iso.sh $(ISO)

syntax:
	@bash -n $(SCRIPTS)/regress_iso.sh && echo "✓ regress_iso.sh"
	@bash -n $(SCRIPTS)/kvm-node-setup.sh && echo "✓ kvm-node-setup.sh"
	@bash -n $(SCRIPTS)/qemu-userspace-install.sh && echo "✓ qemu-userspace-install.sh"
	@command -v python3 >/dev/null && python3 -c "import yaml;yaml.safe_load(open('$(REPO)/.github/workflows/yuchenos-iso-regress.yml'));print('✓ workflow YAML')"

clean:
	rm -rf /tmp/yuchen_regress_*
	rm -f $(REPO)/.qemu_env regress_exit.txt 2>/dev/null
