# Hermes Web UI - Windows 原生移植版

[![上游项目](https://img.shields.io/badge/上游-hermes--webui-blue)](https://github.com/nesquena/hermes-webui)
[![平台](https://img.shields.io/badge/平台-Windows%20原生-green)](https://github.com/zhulaee/hermes-win-webui)

本项目是将 [Hermes WebUI](https://github.com/nesquena/hermes-webui) 从 Linux 原生迁移至 **Windows 原生运行**的移植版本。

无需 WSL、无需 Docker、无需 Linux子系统，直接在 Windows 上运行。

---

## 与上游的区别

| 功能 | 上游（Linux） | 本版本（Windows） |
|------|:---:|:---:|
| 原生运行 | ✅ | ✅ |
| WSL 依赖 | ❌ | ❌（原生 Windows） |
| Docker 依赖 | 可选 | 可选 |
| Windows 路径处理 | ❌ | ✅ |
| Windows 进程管理 | ❌ | ✅ |
| Windows 终端（PTY） | ❌ | ✅（Pipes 模式） |

---

## 快速开始

### 环境要求

- Windows 10/11
- Python 3.11+
- Hermes Agent（用于连接 AI 模型）

### 安装

```bash
# 克隆仓库
git clone https://github.com/zhulaee/hermes-win-webui.git
cd hermes-win-webui

# 安装依赖
pip install -r requirements.txt

# 复制配置文件
copy .env.example .env
```

### 启动

```cmd
cd D:\hermes-win-webui
python bootstrap.py
```

或者双击运行：
```cmd
start.bat
```

启动后访问：`http://127.0.0.1:8787`

---

## 进程管理

```cmd
ctl.bat status   # 查看状态
ctl.bat logs     # 查看日志
ctl.bat stop     # 停止
```

---

## 与上游同步

上游仓库更新后，执行以下命令同步：

```bash
git fetch upstream
git merge upstream/master
git push origin master
```

如遇冲突，参考 `WINDOWS_PORT.md` 中的"Windows 改写清单"手动解决。

---

## 项目结构

```
hermes-win-webui/
├── bootstrap.py          # Windows 启动脚本
├── start.bat            # Windows 快速启动
├── ctl.bat              # Windows 进程管理
├── WINDOWS_PORT.md      # Windows 移植说明文档
└── ...
```

---

## 主要 Windows 改写

| 文件 | 改写内容 |
|------|---------|
| `bootstrap.py` | Windows 检查逻辑 + 手动安装 Hermes Agent |
| `requirements.txt` | 添加 `psutil>=5.9.0`、`pywin32>=306` |
| `api/system_health.py` | 用 psutil 替代 `/proc/stat`、`/proc/meminfo` |
| `api/workspace.py` | Windows 阻止路径（`C:\Windows` 等） |
| `api/terminal.py` | Unix 用 PTY，Windows 用 Pipes |
| `start.bat` / `ctl.bat` | Windows 批处理脚本 |

---

## 许可证

继承上游 [MIT 许可证](https://github.com/nesquena/hermes-webui/blob/master/LICENSE)。

---

## 参考

- [上游仓库](https://github.com/nesquena/hermes-webui)
- [Hermes Agent 官方文档](https://hermes-agent.nousresearch.com/)
