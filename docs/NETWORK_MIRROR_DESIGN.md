# YuchenOS 安装器 — 网络镜像下载功能设计

> **状态**：Proposal (Phase 3 候选)  
> **目标**：支持从 HTTP/FTP 源下载安装介质，无需本地 ISO

---

## 一、动机与场景

### 当前限制
- 安装器假定介质已本地就绪（ISO/USB）
- 无网络下载能力 → 需预先准备介质

### 典型用例
1. **Minimal Netinstall** — 只下载必要组件（core + 用户选包）
2. **远程介质模拟** — 从 NFS/iSCSI/HTTP 加载 rootfs.img
3. **企业批量部署** — PXE + HTTP 引导零配置安装

---

## 二、架构设计

### 2.1 新增模块

```
core/network.py                    # 下载引擎（HTTP/FTP/Resume/Verify）
core/mirror_detect.py              # 介质类型自动识别（ISO/local/remote）
installer.py --network <url>       # CLI 入口参数扩展
```

### 2.2 工作流程

```
[User Input] URL or Mirror Selection
        ↓
[mirror_detect.py] 识别协议 (http://, ftp://, nfs://)
        ↓
[network.py] 下载流
   ├── HEAD 请求获取 Content-Length
   ├── Range: bytes=0- 试探续传支持
   └── 分块下载 + SHA256 增量校验
        ↓
[临时存储] /tmp/yuchenos-stage/*.img
        ↓
[现有流程] regress_iso.sh / real_install.py
```

---

## 三、核心接口设计

### 3.1 DownloadConfig

```python
@dataclass
class DownloadConfig:
    url: str                          # http://mirror.example.com/yuchenos.iso
    dest: str                         # /tmp/stage.iso
    timeout_sec: int = 300           # 单次连接超时
    chunk_size: int = 8 * 1024 * 1024  # 8MB chunks
    verify_sha256: Optional[str] = None  # 可选的期望 hash
    resume_supported: bool = True     # 是否允许断点续传
```

### 3.2 download() API

```python
def download(cfg: DownloadConfig) -> DownloadResult:
    """Downloads ISO with progress, resume, and verification.
    
    Returns DownloadResult with:
      - path: 下载到本地路径
      - size: 总字节数
      - sha256: 实际计算的哈希
      - resumed: 是否使用了断点续传
    """
```

---

## 四、与现有逻辑整合点

### 4.1 mirror_detect.py

```python
def detect_media_source(path_or_url: str) -> MediaSource:
    """Identifies whether input is local file, HTTP URL, or FTP URL."""
    if path_or_url.startswith("http://") or path_or_url.startswith("https://"):
        return MediaSource.REMOTE_HTTP
    elif path_or_url.startswith("ftp://"):
        return MediaSource.REMOTE_FTP
    elif os.path.isfile(path_or_url):
        return MediaSource.LOCAL_FILE
    else:
        raise ValueError(f"Unknown media source: {path_or_url}")
```

### 4.2 installer.py 参数扩展

```bash
# 原有方式
python3 installer.py --iso /path/to/yuchenos.iso

# 新增网络模式
python3 installer.py --url https://mirrors.example.com/yuchenos.iso
python3 installer.py --mirror auto  # 自动检测 fastest mirror
```

### 4.3 regress_iso.sh 兼容

```bash
# 若传入 URL，自动下载后跑回归
if [[ "$1" == http* ]]; then
    ISO_PATH="/tmp/regress-download.iso"
    python3 core/network.py download --url "$1" --dest "$ISO_PATH"
    shift
    set -- "$ISO_PATH" "$@"
fi
```

---

## 五、安全考虑

| 风险 | 缓解措施 |
|------|----------|
| MITM 中间人攻击 | 强制 HTTPS；SHA256 checksum 验证必选 |
| 恶意 ISO 注入 | 签名验证（GPG/CoS）—— Phase 4 考虑 |
| 大文件 DoS | 限速 + 进度显示 + 超时机制 |
| 缓存污染 | 随机化临时文件名 + 下载后校验删除 |

---

## 六、实施计划

### Phase 3a: 基础 HTTP 下载（预计 2 天）
- [ ] `core/network.py` 实现 `download()` 函数
- [ ] 支持断点续传（Range headers）
- [ ] SHA256 校验（完整文件完成后计算）
- [ ] 单元测试：`tests/test_network_download.py`

### Phase 3b: 协议扩展（预计 2 天）
- [ ] FTP 支持（ftplib stdlib）
- [ ] Mirror 选择策略（最快响应 vs 地理位置）
- [ ] `mirror_detect.py` 自动识别

### Phase 3c: UI/CLI 集成（预计 1 天）
- [ ] `installer.py --url` 参数
- [ ] GUI wizard 新增「网络下载」步骤
- [ ] 进度条显示（Tkinter `Progressbar` widget）

---

## 七、不做事项（明确排除）

- ~~PXE/TFTP 网络引导~~ — 超出安装器职责，留给 boot loader 团队
- ~~CDN 智能路由~~ — 基础设施侧问题，非软件功能
- ~~代理认证（NTLM/Kerberos）~~ — Phase 4 或 external tool

---

## 八、参考实现

- DebianInstaller `tasksel` 的网络安装流程
- Ubuntu Subiquity `cloud-init` meta-data fetcher
- Fedora Anaconda `payload Downloads` 模块

---

*最后更新：2026-12-02*
