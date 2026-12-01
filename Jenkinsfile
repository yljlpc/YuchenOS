// ============================================================================
// Jenkinsfile — YuchenOS ISO 回归测试（Declarative Pipeline）
// 参数：ISO_URL（必填）、ISO_SHA256（可选）
// 节点需 linux；有 KVM 用 label 'linux && kvm'，否则回退 TCG
// ============================================================================
pipeline {
    agent { label 'linux' }

    options {
        timeout(time: 30, unit: 'MINUTES')
        timestamps()
        disableConcurrentBuilds()
    }

    parameters {
        string(name: 'ISO_URL', defaultValue: '', description: 'ISO 下载链接（HTTP/HTTPS）')
        string(name: 'ISO_SHA256', defaultValue: '', description: 'ISO SHA256（可选）')
    }

    environment {
        REGRESS_SCRIPT = "${WORKSPACE}/scripts/regress_iso.sh"
        QEMU_BIN = ""
    }

    stages {
        stage('Prepare QEMU (3-tier fallback)') {
            steps {
                sh '''
                    set +e
                    sudo apt-get update -qq 2>/dev/null
                    sudo apt-get install -y -qq \
                        qemu-system-x86 qemu-system-data seabios ipxe-qemu vgabios \
                        xorriso e2fsprogs util-linux coreutils curl zstd 2>/dev/null
                    if ! command -v qemu-system-x86_64 >/dev/null; then
                        echo "[i] system QEMU missing -> probing KVM node"
                        bash scripts/kvm-node-setup.sh --check-only || true
                    fi
                    if ! command -v qemu-system-x86_64 >/dev/null; then
                        echo "[i] installing userspace QEMU"
                        bash scripts/qemu-userspace-install.sh "$HOME/qemu-user"
                        export QEMU_BIN="$HOME/qemu-user/qemu.sh"
                    fi
                    echo "QEMU_BIN=$QEMU_BIN" > $WORKSPACE/.qemu_env
                    cat $WORKSPACE/.qemu_env
                '''
            }
        }

        stage('Download ISO') {
            steps {
                script {
                    if (params.ISO_URL?.trim() == null || params.ISO_URL.isEmpty()) {
                        error "ISO_URL 参数未提供"
                    }
                    env.ISO_PATH = "/tmp/yuchenos-test.iso"
                    sh """
                        echo "Downloading ISO from ${params.ISO_URL} ..."
                        curl -L -f --retry 3 --retry-delay 5 -o "\$ISO_PATH" "${params.ISO_URL}"
                        if [ -n "${params.ISO_SHA256}" ]; then
                            ACTUAL=\$(sha256sum "\$ISO_PATH" | awk '{print \$1}')
                            if [ "\$ACTUAL" != "${params.ISO_SHA256}" ]; then
                                echo "❌ SHA256 mismatch: expected ${params.ISO_SHA256}, got \$ACTUAL"
                                exit 1
                            fi
                            echo "✅ SHA256 verified: \$ACTUAL"
                        fi
                    """
                }
            }
        }

        stage('Run Regression Test') {
            steps {
                script {
                    try {
                        sh """
                            # shellcheck disable=SC1091
                            set -a; . "$WORKSPACE/.qemu_env" 2>/dev/null || true; set +a
                            chmod +x ${REGRESS_SCRIPT}
                            set +e
                            QEMU_BIN="\${QEMU_BIN:-qemu-system-x86_64}" ${REGRESS_SCRIPT} "\$ISO_PATH"
                            REGRESS_EXIT=\$?
                            set -e
                            echo "\${REGRESS_EXIT}" > "$WORKSPACE/regress_exit.txt"
                            if [ "\${REGRESS_EXIT}" -eq 0 ]; then
                                echo "✅ REGRESSION TEST: PASS"
                            else
                                echo "❌ REGRESSION TEST: FAIL (exit \${REGRESS_EXIT})"
                            fi
                        """
                    } catch (e) {
                        // regress_iso.sh 非 0 退出会被包装；结果文件已写入，post 统一判定
                    }
                }
            }
        }
    }

    post {
        always {
            archiveArtifacts artifacts: '/tmp/yuchen_regress_*/**',
                            allowMissing: true, fingerprint: true
            script {
                def exitFile = "${WORKSPACE}/regress_exit.txt"
                def result = (fileExists(exitFile) && readFile(exitFile).trim() == '0') ? 'PASS' : 'FAIL'
                currentBuild.description = "YuchenOS ISO Regression: ${result}"
                if (result == 'FAIL') {
                    currentBuild.result = 'FAILURE'
                }
            }
        }
        success { echo "✅ Regression PASS" }
        failure { echo "❌ Regression FAIL — 见 regress-logs artifact 与日志" }
    }
}
