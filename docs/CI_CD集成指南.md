# regress_iso.sh CI/CD 集成指南

本文档提供主流 CI/CD 平台的现成配置，直接复制到对应仓库即可使用。

---

## 1. 通用前置条件

所有平台都需要在构建环境安装以下依赖：

```bash
# Ubuntu/Debian
apt-get update && apt-get install -y \
  qemu-system-x86 \
  xorriso \
  e2fsprogs \
  util-linux \
  coreutils \
  grep \
  awk \
  sed \
  timeout

# Alpine
apk add --no-cache \
  qemu-system-x86_64 \
  xorriso \
  e2fsprogs \
  util-linux \
  coreutils \
  grep \
  awk \
  sed \
  timeout
```

**注意**：`qemu-system-x86_64` 需要 KVM 支持（CI 环境通常已开启）。若无 KVM，脚本会自动回退 TCG 模式（较慢但可用）。

---

## 2. GitHub Actions

```yaml
# .github/workflows/yuchenos-iso-regress.yml
name: YuchenOS ISO Regression Test

on:
  workflow_dispatch:
    inputs:
      iso_url:
        description: 'ISO 下载链接（或 artifacts 名称）'
        required: true
      iso_sha256:
        description: 'ISO SHA256 校验值（可选）'
        required: false

  # 也可配置为：release 发布时自动触发
  # release:
  #   types: [published]

jobs:
  regress:
    name: ISO Regression Test
    runs-on: ubuntu-latest
    timeout-minutes: 30
    permissions:
      contents: read
      checks: write  # 如需上传测试报告

    steps:
      - name: Checkout regression script
        uses: actions/checkout@v4
        with:
          path: regress-script
          # 假设脚本放在仓库根目录或 scripts/
          # 也可单独放在独立 repo

      - name: Install dependencies
        run: |
          sudo apt-get update
          sudo apt-get install -y qemu-system-x86 xorriso e2fsprogs util-linux coreutils

      - name: Download ISO
        id: download
        run: |
          ISO_URL="${{ github.event.inputs.iso_url }}"
          ISO_PATH="/tmp/yuchenos-test.iso"
          echo "Downloading from $ISO_URL ..."
          curl -L -f -o "$ISO_PATH" "$ISO_URL"
          echo "iso_path=$ISO_PATH" >> $GITHUB_OUTPUT

          # 可选：校验 SHA256
          if [ -n "${{ github.event.inputs.iso_sha256 }}" ]; then
            EXPECTED="${{ github.event.inputs.iso_sha256 }}"
            ACTUAL=$(sha256sum "$ISO_PATH" | awk '{print $1}')
            if [ "$ACTUAL" != "$EXPECTED" ]; then
              echo "❌ SHA256 mismatch: expected $EXPECTED, got $ACTUAL"
              exit 1
            fi
            echo "✅ SHA256 verified"
          fi

      - name: Run regression test
        id: regress
        run: |
          chmod +x regress-script/regress_iso.sh
          set +e
          regress-script/regress_iso.sh "${{ steps.download.outputs.iso_path }}"
          REGRESS_EXIT=$?
          set -e
          echo "regress_exit=$REGRESS_EXIT" >> $GITHUB_OUTPUT
          if [ $REGRESS_EXIT -eq 0 ]; then
            echo "result=PASS" >> $GITHUB_OUTPUT
          else
            echo "result=FAIL" >> $GITHUB_OUTPUT
          fi

      - name: Upload regression logs
        if: always()
        uses: actions/upload-artifact@v4
        with:
          name: regress-logs-${{ steps.regress.outputs.result }}
          path: /tmp/yuchen_regress_*/
          retention-days: 30

      - name: Publish test summary
        if: always()
        run: |
          RESULT="${{ steps.regress.outputs.result }}"
          LOG_DIR=$(ls -dt /tmp/yuchen_regress_* 2>/dev/null | head -1)
          if [ -f "$LOG_DIR/regress_*.log" ]; then
            echo "## Regression Test: $RESULT" >> $GITHUB_STEP_SUMMARY
            echo "" >> $GITHUB_STEP_SUMMARY
            echo '```' >> $GITHUB_STEP_SUMMARY
            tail -50 "$LOG_DIR/regress_*.log" >> $GITHUB_STEP_SUMMARY
            echo '```' >> $GITHUB_STEP_SUMMARY
          fi
          if [ -f "$LOG_DIR/serial.log" ]; then
            echo "### Serial Console (last 100 lines)" >> $GITHUB_STEP_SUMMARY
            echo '```' >> $GITHUB_STEP_SUMMARY
            tail -100 "$LOG_DIR/serial.log" >> $GITHUB_STEP_SUMMARY
            echo '```' >> $GITHUB_STEP_SUMMARY
          fi

      - name: Fail job on regression failure
        if: steps.regress.outputs.result == 'FAIL'
        run: |
          echo "❌ ISO regression test FAILED"
          exit 1
```

> ⚠️ 本节为早期简化版。**权威版本**是仓库内的 `.github/workflows/yuchenos-iso-regress.yml`（含三层降级，见下节）。以仓库内文件为准，本节仅作结构参考。

**使用方式**：
- 手动触发：Actions → YuchenOS ISO Regression Test → Run workflow → 填入 ISO 下载链接
- 或在 release workflow 中调用：`uses: ./.github/workflows/yuchenos-iso-regress.yml`

---

## 2.5 三层降级链路（KVM 节点 + 用户态 QEMU，各平台通用模式）

当 runner **无 KVM 且装不了系统 QEMU** 时（容器/受限 CI），不要直接判失败，走三层降级：

```
① 系统包安装          apt-get install qemu-system-x86 ...   （成功即用）
        │ 失败
        ▼
② KVM 节点探测/修复    bash scripts/kvm-node-setup.sh          （探测 /dev/kvm，缺失则 sudo mknod）
        │ 无节点
        ▼
③ 用户态安装回退       bash scripts/qemu-userspace-install.sh  （无 root，产物 $HOME/qemu-user/qemu.sh）
        │
        ▼
   regress_iso.sh 自动探测 QEMU_BIN（系统包 → ~/qemu-user/qemu.sh → 跳过实测）
```

对应脚本（均在 `scripts/`）：
- `kvm-node-setup.sh`：诊断 + 修复 `/dev/kvm`（`--check-only` 无需 root，修复需 sudo；含 cgroup v1/v2 探测、udev 持久化、KVM ioctl 冒烟）
- `qemu-userspace-install.sh`：无 root 安装 QEMU 全家桶（主包 + 固件 + 依赖库 + soname 软链 + 启动器，含缺失库迭代补齐）

**各平台接入要点**：把 ① 设为可失败（continue-on-error），② 在 ① 失败后探测节点，③ 兜底安装用户态 QEMU 并把 `QEMU_BIN` 指向 `~/qemu-user/qemu.sh`。GitHub 的权威 workflow 已实现此链路。

---

## 3. GitLab CI

```yaml
# .gitlab-ci.yml
stages:
  - regress

regress_iso:
  stage: regress
  image: ubuntu:24.04
  timeout: 30m
  variables:
    ISO_URL: ""           # 在 Pipeline 变量或手动触发时传入
    ISO_SHA256: ""        # 可选
  before_script:
    - apt-get update -qq
    - apt-get install -y -qq qemu-system-x86 xorriso e2fsprogs util-linux coreutils curl
    # ---- 三层降级：KVM 节点探测 + 用户态 QEMU 回退（无 KVM / 装不了系统包时） ----
    - |
      if ! command -v qemu-system-x86_64 >/dev/null; then
        echo "system QEMU missing, probing KVM node..."
        bash scripts/kvm-node-setup.sh || true
      fi
      if ! command -v qemu-system-x86_64 >/dev/null; then
        echo "installing userspace QEMU..."
        bash scripts/qemu-userspace-install.sh "$HOME/qemu-user"
        export QEMU_BIN="$HOME/qemu-user/qemu.sh"
      fi
  script:
    - |
      if [ -z "$ISO_URL" ]; then
        echo "❌ ISO_URL 变量未设置"
        exit 1
      fi
      ISO_PATH="/tmp/yuchenos-test.iso"
      echo "Downloading ISO..."
      curl -L -f -o "$ISO_PATH" "$ISO_URL"
      if [ -n "$ISO_SHA256" ]; then
        ACTUAL=$(sha256sum "$ISO_PATH" | awk '{print $1}')
        if [ "$ACTUAL" != "$ISO_SHA256" ]; then
          echo "❌ SHA256 mismatch"
          exit 1
        fi
        echo "✅ SHA256 verified"
      fi
    - chmod +x regress_iso.sh
    - set +e
    - ./regress_iso.sh "$ISO_PATH"
    - REGRESS_EXIT=$?
    - set -e
    - |
      if [ $REGRESS_EXIT -eq 0 ]; then
        echo "✅ REGRESSION TEST: PASS"
      else
        echo "❌ REGRESSION TEST: FAIL"
      fi
  artifacts:
    when: always
    expire_in: 30 days
    paths:
      - /tmp/yuchen_regress_*/
    name: "regress-logs-${CI_JOB_STATUS}"
  rules:
    - if: $CI_PIPELINE_SOURCE == "pipeline"      # 手动触发或下游触发
    - if: $CI_COMMIT_TAG =~ /^v/                 # Tag 推送时自动跑
```

**手动触发**：CI/CD → Pipelines → Run pipeline → 传入 `ISO_URL` 变量

---

## 4. Jenkins (Declarative Pipeline)

```groovy
// Jenkinsfile
pipeline {
    agent {
        label 'linux && kvm'  // 需要 KVM 支持的节点
    }
    options {
        timeout(time: 30, unit: 'MINUTES')
        timestamps()
    }
    parameters {
        string(name: 'ISO_URL', defaultValue: '', description: 'ISO 下载链接')
        string(name: 'ISO_SHA256', defaultValue: '', description: 'ISO SHA256 校验值（可选）')
    }
    environment {
        REGRESS_SCRIPT = "${WORKSPACE}/regress_iso.sh"
    }
    stages {
        stage('Prepare') {
            steps {
                sh '''
                    sudo apt-get update -qq
                    sudo apt-get install -y -qq qemu-system-x86 qemu-system-data \
                        seabios ipxe-qemu vgabios xorriso e2fsprogs util-linux coreutils curl 2>/dev/null \
                      || true
                '''
                // 三层降级：系统包没装成时，探测 KVM 节点并回退用户态 QEMU
                sh '''
                    if ! command -v qemu-system-x86_64 >/dev/null; then
                        echo "system QEMU missing -> userspace fallback"
                        bash scripts/kvm-node-setup.sh --check-only || true
                        bash scripts/qemu-userspace-install.sh "$HOME/qemu-user"
                    fi
                '''
                // 从版控或共享库获取脚本；这里假设脚本已在 workspace
                sh "chmod +x ${REGRESS_SCRIPT}"
            }
        }
        stage('Download ISO') {
            steps {
                script {
                    if (params.ISO_URL.isEmpty()) {
                        error "ISO_URL 参数未提供"
                    }
                    env.ISO_PATH = "/tmp/yuchenos-test.iso"
                    sh """
                        echo "Downloading ISO from \${ISO_URL}..."
                        curl -L -f -o "\${ISO_PATH}" "\${ISO_URL}"
                        if [ -n "\${ISO_SHA256}" ]; then
                            ACTUAL=\$(sha256sum "\${ISO_PATH}" | awk '{print \$1}')
                            if [ "\${ACTUAL}" != "\${ISO_SHA256}" ]; then
                                echo "❌ SHA256 mismatch: expected \${ISO_SHA256}, got \${ACTUAL}"
                                exit 1
                            fi
                            echo "✅ SHA256 verified"
                        fi
                    """
                }
            }
        }
        stage('Regression Test') {
            steps {
                script {
                    try {
                        sh """
                            set +e
                            ${REGRESS_SCRIPT} "\${ISO_PATH}"
                            REGRESS_EXIT=\$?
                            set -e
                            echo "REGRESS_EXIT=\${REGRESS_EXIT}" > regress_exit.txt
                            if [ \${REGRESS_EXIT} -eq 0 ]; then
                                echo "result=PASS" >> regress_exit.txt
                            else
                                echo "result=FAIL" >> regress_exit.txt
                            fi
                        """
                    } catch (e) {
                        // 脚本非 0 退出会被 catch，但我们手动处理了退出码
                    }
                }
            }
        }
    }
    post {
        always {
            archiveArtifacts artifacts: '/tmp/yuchen_regress_*/**', fingerprint: true, allowEmptyArchive: true
            script {
                def exitFile = readFile 'regress_exit.txt'
                def result = exitFile.contains('result=PASS') ? 'PASS' : 'FAIL'
                currentBuild.description = "Regression: ${result}"
                if (result == 'FAIL') {
                    currentBuild.result = 'FAILURE'
                }
            }
        }
    }
}
```

---

## 5. Azure Pipelines

```yaml
# azure-pipelines.yml
trigger: none
pr: none

parameters:
  - name: isoUrl
    type: string
    default: ''
  - name: isoSha256
    type: string
    default: ''

pool:
  vmImage: 'ubuntu-latest'

variables:
  ISO_PATH: '/tmp/yuchenos-test.iso'

steps:
  - task: Bash@3
    displayName: 'Install dependencies'
    inputs:
      targetType: 'inline'
      script: |
        sudo apt-get update -qq
        sudo apt-get install -y -qq qemu-system-x86 xorriso e2fsprogs util-linux coreutils curl || true
        # 三层降级：系统包缺失时回退用户态 QEMU（regress_iso.sh 自动探测 ~/qemu-user/qemu.sh）
        if ! command -v qemu-system-x86_64 >/dev/null; then
          bash scripts/kvm-node-setup.sh --check-only || true
          bash scripts/qemu-userspace-install.sh "$HOME/qemu-user"
        fi

  - task: Bash@3
    displayName: 'Download ISO'
    inputs:
      targetType: 'inline'
      script: |
        if [ -z "${{ parameters.isoUrl }}" ]; then
          echo "##vso[task.logissue type=error]isoUrl 参数未提供"
          exit 1
        fi
        echo "Downloading from ${{ parameters.isoUrl }}..."
        curl -L -f -o "$ISO_PATH" "${{ parameters.isoUrl }}"
        if [ -n "${{ parameters.isoSha256 }}" ]; then
          ACTUAL=$(sha256sum "$ISO_PATH" | awk '{print $1}')
          if [ "$ACTUAL" != "${{ parameters.isoSha256 }}" ]; then
            echo "##vso[task.logissue type=error]SHA256 mismatch"
            exit 1
          fi
          echo "✅ SHA256 verified"
        fi

  - task: Bash@3
    displayName: 'Run regression test'
    continueOnError: true
    inputs:
      targetType: 'inline'
      script: |
        # 从版控获取脚本，或放在 repo 根目录
        chmod +x regress_iso.sh
        set +e
        ./regress_iso.sh "$ISO_PATH"
        REGRESS_EXIT=$?
        set -e
        echo "##vso[task.setvariable variable=REGRESS_EXIT]$REGRESS_EXIT"
        if [ $REGRESS_EXIT -eq 0 ]; then
          echo "##vso[task.setvariable variable=REGRESS_RESULT]PASS"
        else
          echo "##vso[task.setvariable variable=REGRESS_RESULT]FAIL"
        fi

  - task: PublishBuildArtifacts@1
    displayName: 'Upload regression logs'
    condition: always()
    inputs:
      pathtoPublish: '/tmp/yuchen_regress_*'
      artifactName: 'regress-logs-$(REGRESS_RESULT)'

  - task: Bash@3
    displayName: 'Fail if regression failed'
    condition: eq(variables.REGRESS_RESULT, 'FAIL')
    inputs:
      targetType: 'inline'
      script: |
        echo "##vso[task.logissue type=error]ISO regression test FAILED"
        exit 1
```

---

## 6. 通用 Docker 方案（适配任意 CI）

```dockerfile
# Dockerfile.regress
FROM ubuntu:24.04

RUN apt-get update && apt-get install -y --no-install-recommends \
    qemu-system-x86 \
    xorriso \
    e2fsprogs \
    util-linux \
    coreutils \
    curl \
    ca-certificates \
 && rm -rf /var/lib/apt/lists/*

COPY regress_iso.sh /usr/local/bin/regress_iso.sh
RUN chmod +x /usr/local/bin/regress_iso.sh

# 运行时需 --privileged --device=/dev/kvm
ENTRYPOINT ["regress_iso.sh"]
```

```bash
# 构建镜像
docker build -t yuchenos-regress -f Dockerfile.regress .

# CI 中运行（需 KVM 权限）
docker run --rm --privileged --device=/dev/kvm \
  -v /path/to/iso:/iso:ro \
  yuchenos-regress /iso/YuchenOS-7.4.0-rc4.iso
```

> **容器场景**：`--device=/dev/kvm` 不可用（宿主未放行）时，改用**用户态回退**——把 `qemu-userspace-install.sh` 拷进镜像或挂载执行，产物 `~/qemu-user/qemu.sh` 走 TCG。`regress_iso.sh` 自动探测该路径，无需改调用。

---

## 7. 推荐的完整流水线位置

| 场景 | 建议触发点 |
|------|-----------|
| **发布前门禁** | Release 构建完成、上传 artifacts 后，**发布前**强制跑 regress，PASS 才允许发布 |
| **夜ly 回归** | 每日定时任务，拉取最新 rc/nightly ISO 跑回归，监控退化 |
| **PR 验证** | 若 PR 影响引导链（grub.cfg、initramfs、rootfs 构建），可在 PR CI 中跑精简版（仅步骤 1-4，跳过 QEMU） |
| **手动验收** | 所有平台均支持手动触发，输入 ISO URL 即可 |

---

## 8. 环境变量参数化（所有平台通用）

| 变量 | 默认值 | 说明 |
|------|--------|------|
| `QEMU_BIN` | `qemu-system-x86_64` | QEMU 二进制路径 |
| `TIMEOUT_SEC` | `120` | 最大启动等待秒数 |
| `MEM_MB` | `2048` | QEMU 内存大小 |

在 CI 中可按需覆盖：
```yaml
env:
  TIMEOUT_SEC: "180"
  MEM_MB: "4096"
```

---

## 9. 常见坑 & 规避

| 问题 | 规避 |
|------|------|
| CI 无 KVM | 确保 runner 支持嵌套虚拟化（GitHub Actions `ubuntu-latest` 已支持；自建 runner 需 `--enable-kvm`） |
| QEMU 启动太慢 | 调大 `TIMEOUT_SEC`；或用 `-accel tcg,thread=multi` 强制多线程 TCG |
| 磁盘空间不足 | ISO 1.6G + 提取 1.6G + 日志，预留 5G 以上 |
| 权限问题 | Docker 方案需 `--privileged --device=/dev/kvm`；裸金属 CI 需 `docker` 组或 `sudo` |
| 网络下载超时 | 预先把 ISO 存入 artifacts/制品库，用内网高速下载 |

---

## 10. 快速接入清单

- [ ] 把 `regress_iso.sh` 放入版控（如 `scripts/regress_iso.sh`）
- [ ] 复制对应平台的配置文件到仓库
- [ ] 在 CI 变量/Secrets 中配置 ISO 下载地址（或制品库 token）
- [ ] 跑一次手动触发，确认 PASS/FAIL 判定正确
- [ ] 接入发布流水线作为**发布前门禁**

---

如需针对特定平台（Drone, Tekton, Argo, CircleCI 等）定制，请告诉我，我可以补充对应配置。