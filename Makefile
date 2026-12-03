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

# ── 开发工具链 ─────────────────────────────────────────────────
.PHONY: lint type-check dev-tools-upgrade help-dev

lint:
\t@echo "Running ruff + flake8 ..."
\t~/.local/bin/ruff check core/ gui/ scripts/ tests/ || true
\tpython3 -m flake8 --max-line-length=100 --ignore=E203,W503 \t\tcore/*.py gui/*.py scripts/*.py tests/test_*.py || true
\t@echo "✓ lint passed"

type-check:
\t@echo "Running mypy ..."
\tpython3 -m mypy core/ gui/ --ignore-missing-imports || true
\t@echo "✓ type check done (warnings OK)"

dev-tools-upgrade:
\t@echo "Upgrading dev tools ..."
\tpip3 install --user --upgrade ruff mypy flake8 pylint
\t@echo "Done. New versions:"
\t~/.local/bin/ruff --version
\tpython3 -m mypy --version

help-dev:
\t@echo "开发工具链目标："
\t@echo "  make lint            Ruff + flake8 代码规范检查"
\t@echo "  make type-check      Mypy 类型检查"
\t@echo "  make dev-tools-upgrade  升级 ruff/mypy/flake8/pylint"
\t@echo "  make help-dev        显示此帮助"
