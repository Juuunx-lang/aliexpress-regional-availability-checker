# AliExpress Regional Availability Checker 中文手册

AliExpress Regional Availability Checker 是一个用于批量检测速卖通商品链接在不同区域站点是否可访问的桌面 RPA 工具。它读取 Excel 里的商品 ID，通过 Chrome DevTools Protocol 接管本机已经登录的 Chrome 浏览器，然后把“是否可访问/是否疑似屏蔽”的结果写回 Excel。

这个项目聚焦于一个可复用的桌面检测流程：Excel 输入、受控浏览器自动化、人工验证恢复和结构化 Excel 输出。

## 适合的场景

适合：

- 跨境卖家检查商品在不同区域站点是否可打开。
- 运营人员批量核查商品链接是否 404、跳转或区域不可售。
- 学习 PyQt5 + Excel + Chrome 接管 + RPA 检测流程。
- 做自己的区域可用性检测工具原型。

不适合：

- 高频爬虫。
- 绕过平台风控或验证码。
- 无账号、无人工验证的全自动批量采集。
- 直接拿真实店铺数据公开发布。

## 核心能力

- PyQt5 桌面 GUI，支持拖拽 Excel。
- 支持多工作表批量处理。
- 通过 DrissionPage / Chrome CDP 接管本机 Chrome。
- 支持俄区站点页面状态检测。
- 支持巴西站点页面检测和可选 PDP API 检测。
- 遇到验证码或用户验证时暂停，等待人工处理后继续。
- 通过 `.env` 控制加载超时、轮询时间、休眠节奏和巴西接口策略。
- 可选代理池配置，默认关闭。
- 支持 PyInstaller 打包为 Windows 桌面程序。

## 项目目录

```text
aliexpress-regional-availability-checker/
├── gui.py                    # PyQt5 桌面入口
├── main.py                   # 命令行批处理入口
├── build_exe.py              # PyInstaller 打包脚本
├── src/
│   ├── browser_core.py       # Chrome 接管
│   ├── excel_handler.py      # Excel 读写
│   ├── parser.py             # 区域页面状态判断
│   └── proxy_manager.py      # 可选代理封装
├── examples/
│   └── input_template.csv    # 公开示例输入格式
├── docs/
│   ├── ARCHITECTURE.md       # 英文架构说明
│   ├── LOCAL_RUN.md          # 英文本地运行
│   └── TROUBLESHOOTING.md    # 英文排障
├── .env.example
└── README_CN.md
```

## 总体流程

```text
准备 Excel
  -> 启动带 9222 调试端口的 Chrome
  -> 在 Chrome 中完成登录/地区确认
  -> 启动 GUI
  -> 拖入 Excel
  -> 选择俄仓或巴西仓
  -> 程序逐条检测
  -> 遇到验证码时暂停
  -> 人工处理后继续
  -> 保存 *_检测结果.xlsx
```

## Excel 格式

每个工作表格式一致：

| 列 | 含义 | 是否必填 | 说明 |
| --- | --- | --- | --- |
| A | 商品 ID | 是 | 速卖通 item ID，例如 `1005000000000000`。 |
| B | 型号/备注 | 否 | 只用于日志展示。 |
| C | 检测结果 | 否 | 程序写入。 |

结果含义：

| 值 | 含义 |
| --- | --- |
| `是` | 该区域疑似不可访问、被屏蔽或商品不存在。 |
| `否` | 商品页可正常访问。 |
| `验证码` | 验证码或用户验证导致无法可靠判断。 |
| `错误` | 页面加载、网络或解析失败。 |

## 快速开始

### 1. 安装依赖

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### 2. 准备配置

```powershell
Copy-Item .env.example .env
```

`.env` 用于本地运行配置，按自己的环境调整即可。

### 3. 启动 Chrome 接管窗口

```powershell
chrome.exe --remote-debugging-port=9222 --user-data-dir="D:\chrome_data"
```

建议用独立的 `D:\chrome_data`，避免影响日常 Chrome。

### 4. 启动 GUI

```powershell
python gui.py
```

把 Excel 拖到窗口里，然后按界面提示操作。

## 常用配置说明

| 变量 | 说明 |
| --- | --- |
| `CHROME_USER_DATA_DIR` | Chrome 用户目录，应与启动命令一致。 |
| `PAGE_LOAD_TIMEOUT` | 页面导航超时。 |
| `POLL_MAX_WAIT` | 等待页面特征出现的最长时间。 |
| `RUSSIA_RANDOM_SLEEP_MIN/MAX` | 俄区检测间隔随机化。 |
| `BRAZIL_API_DETECT` | 巴西站是否使用 PDP API 检测。 |
| `BRAZIL_COOKIE` | 可选共享 Cookie，必须保密。 |
| `QG_PROXY_ENABLED` | 代理开关，默认关闭。 |

## 打包

```powershell
python build_exe.py
```

打包产物在 `dist/`，默认不进 Git。公开发布二进制前要重新检查是否嵌入了本地配置。

## 文档索引

英文：

- [README.md](./README.md)
- [docs/ARCHITECTURE.md](./docs/ARCHITECTURE.md)
- [docs/LOCAL_RUN.md](./docs/LOCAL_RUN.md)
- [docs/TROUBLESHOOTING.md](./docs/TROUBLESHOOTING.md)

中文：

- [README_CN.md](./README_CN.md)

## 合规说明

本项目是用户自己控制浏览器的桌面自动化工具。请只用于合法的数据维护和个人/团队内部运营辅助，控制频率，尊重平台规则和当地法律。本项目不会绕过验证码，遇到验证会暂停并等待人工处理。

