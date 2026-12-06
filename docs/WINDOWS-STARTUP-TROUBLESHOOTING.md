# Windows 启动故障排查

## 当前启动器行为

根目录双击 `run_windows.bat` 后会：

1. 检查 Python 3.11+ 与 Python Launcher。
2. 创建或复用项目自己的 `.venv`。
3. 检查 Flask、Playwright、openpyxl，并尝试导入 `server.app`；缺依赖时按 requirements.txt 安装。
4. 检查 Playwright Chromium，缺失时安装。
5. 检查 8765 端口；若已有本项目 1.8-dev 服务则直接打开，若端口被其他程序占用则停止并提示。
6. 通过独立命令窗口启动服务，并等待 /api/health 返回正确版本后才打开网页。

## 本轮修复

- 在父进程中显式设置 `PYTHONPATH` 为项目根目录。
- 用 `start /D` 显式指定子进程工作目录，避免从其他目录启动时找不到 `server` 包。
- 用 `cmd /k` 保留服务窗口，Python 启动异常不会因窗口立即关闭而完全看不到。
- 启动前增加 `import server.app` 预检，缺失依赖会先尝试按 requirements.txt 修复。
- 健康检查等待时间调整为 25 秒。

## 如果仍然打不开

1. 不要关闭弹出的“1688AI Server”黑色窗口，先查看其中的 Python 错误。
2. 确认根目录下存在 `server/app.py`、`requirements.txt` 和 `.venv/Scripts/python.exe`。
3. 若提示 8765 端口被占用，先关闭旧的 1688AI 服务窗口，再重新双击启动器；不要随意结束不明进程。
4. 在浏览器访问 `http://127.0.0.1:8765/api/health`，正常应返回 `ok: true` 与 `appVersion: 1.8-dev`。

## 验证边界

GitHub Actions 的 Linux 单元测试不能代替用户 Windows 电脑上的双击启动测试。更换 Python、Windows 权限、安全软件、端口占用或 Playwright 浏览器缓存，都可能改变本机运行状态。
