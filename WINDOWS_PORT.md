# Hermes WebUI Windows 版本维护指南

## 项目信息

- **项目路径**: `D:/hermes-webui-windows`
- **原版仓库**: https://github.com/nesquena/hermes-webui
- **用途**: 将 hermes-webui 从 Linux 原生迁移至 Windows 原生运行

---

## 仓库同步与升级

当原版仓库有新版本时，执行以下命令同步：

```bash
cd D:/hermes-webui-windows
git fetch upstream
git merge upstream/master
```

如果有冲突，手动解决后提交。

---

## Windows 改写清单（已改动文件）

以下文件已针对 Windows 改写，合并上游更新时需关注：

| 文件 | 改动内容 |
|------|----------|
| `bootstrap.py` | 移除 Windows 阻止检查，添加 `is_windows()`，Windows 上手动安装 Hermes Agent |
| `requirements.txt` | 添加 `psutil>=5.9.0`，`pywin32>=306` |
| `api/system_health.py` | 用 psutil 重写，移除 `/proc/stat`、`/proc/meminfo` 依赖 |
| `api/workspace.py` | 添加 Windows 阻止路径（`C:\Windows` 等），使用 `tempfile.gettempdir()` |
| `api/startup.py` | `fix_credential_permissions()` 在 Windows 上跳过 |
| `api/terminal.py` | 分叉实现：Unix 用 PTY，Windows 用 pipes |
| `start.bat` | Windows 启动脚本（替代 `start.sh`） |
| `ctl.bat` | Windows 进程管理脚本（替代 `ctl.sh`） |

---

## 运行命令

```cmd
# 启动
cd D:\hermes-webui-windows
python bootstrap.py

# 或使用脚本
start.bat
ctl.bat status
ctl.bat logs
ctl.bat stop
```

---

## 下次启动 Claude 时的指令

```
同步 hermes-webui-windows 仓库并合并上游更新
```

Claude 会执行：
1. `cd D:/hermes-webui-windows`
2. `git fetch upstream`
3. `git merge upstream/master`
4. 处理冲突（如有）