# 本地运行指南

## 环境要求

- Windows 10/11。
- Python 3.10+。
- Google Chrome。
- .xlsx Excel 文件。

## 安装依赖

`powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
`

## 启动 Chrome 接管窗口

`powershell
chrome.exe --remote-debugging-port=9222 --user-data-dir="D:\chrome_data"
`

保持这个 Chrome 窗口打开。需要登录或处理验证码时，都在这个窗口里完成。

## 启动 GUI

`powershell
python gui.py
`

将 Excel 拖入窗口，按提示执行。

## 最小冒烟测试

1. 新建一个只有 1-2 行数据的 Excel。
2. 启动 Chrome 和 GUI。
3. 拖入 Excel。
4. 确认输出文件生成。
5. 检查结果列是否按预期写入。
