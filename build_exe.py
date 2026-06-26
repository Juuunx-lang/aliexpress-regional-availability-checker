import os
import subprocess
from pathlib import Path


APP_NAME = "速卖通链接屏蔽检测"

ENV_DEFAULTS = {
    "QG_PROXY_ENABLED": "0",
    "QG_PROXY_KEY": "",
    "QG_PROXY_PASSWORD": "",
    "QG_PROXY_EXTRACT_URL": "https://share.proxy.qg.net/get",
    "QG_PROXY_EXTRACT_MIN_INTERVAL": "1.2",
    "QG_PROXY_AREA": "",
    "QG_PROXY_AREA_EX": "",
    "QG_PROXY_ISP": "0",
    "QG_PROXY_DISTINCT": "1",
    "NORMAL_SLEEP": "0",
    "RUSSIA_RANDOM_SLEEP_MIN": "0.2",
    "RUSSIA_RANDOM_SLEEP_MAX": "0.8",
    "RUSSIA_RATE_LIMIT_RETRIES": "3",
    "CHROME_USER_DATA_DIR": r"D:\chrome_data",
    "CHROME_PROFILE_DIR": "Default",
    "BROWSER_LOAD_MODE": "eager",
    "PAGE_LOAD_TIMEOUT": "10",
    "NAV_RETRY_TIMES": "0",
    "NAV_RETRY_INTERVAL": "0",
    "POLL_MAX_WAIT": "6",
    "POLL_INTERVAL": "0.15",
    "FULL_CAPTCHA_SCAN_INTERVAL": "0.6",
    "BRAZIL_404_RECHECK": "0",
    "BRAZIL_404_RECHECK_TIMES": "1",
    "BRAZIL_CLEAR_COOKIES": "1",
    "BRAZIL_API_DETECT": "1",
    "BRAZIL_COOKIE": "",
    "BRAZIL_API_TIMEOUT": "12",
    "BRAZIL_API_MIN_INTERVAL": "3",
    "BRAZIL_API_JITTER": "2",
    "BRAZIL_API_PROXY_ENABLED": "0",
    "BRAZIL_API_PROXY_ROTATE_EVERY": "0",
    "BRAZIL_API_USER_VALIDATE_RETRIES": "3",
    "BRAZIL_API_USER_VALIDATE_WAIT": "60",
    "BRAZIL_API_USER_VALIDATE_BACKOFF": "1.6",
    "BRAZIL_STOP_ON_USER_VALIDATE": "1",
    "BRAZIL_USER_VALIDATE_MAX_RESUME": "1",
    "BRAZIL_NET_ERROR_MAX_RESUME": "2",
    "BRAZIL_COOKIE_FROM_PROFILE": "1",
    "BRAZIL_COOKIE_FALLBACK_ATTACH": "1",
    "BRAZIL_NATIVE_NAVIGATION": "0",
    "BRAZIL_DETACHED_DETECT": "1",
    "BRAZIL_NATIVE_PAGE_WAIT": "8",
    "BRAZIL_TWO_STAGE_DETECT": "1",
    "BRAZIL_WARMUP_WAIT": "4",
    "BRAZIL_POLL_MAX_WAIT": "10",
    "BRAZIL_404_CONFIRM_WAIT": "10",
    "BRAZIL_RECHECK_STABILIZE_WAIT": "1.2",
    "BRAZIL_OK_STABLE_WAIT": "2.0",
    "BRAZIL_404_RECHECK_WAIT": "1.5",
    "LONG_SLEEP": "3",
    "LONG_SLEEP_INTERVAL": "5",
}


def _strip_inline_comment(value):
    return value.split("#", 1)[0].strip()


def _load_runtime_env():
    values = ENV_DEFAULTS.copy()
    env_path = Path(".env")
    if not env_path.exists():
        return values

    for raw_line in env_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        if key in values:
            values[key] = _strip_inline_comment(value)
    return values


def _write_runtime_env():
    runtime_dir = Path("build") / "runtime_env"
    runtime_dir.mkdir(parents=True, exist_ok=True)
    runtime_env = runtime_dir / ".env"
    values = _load_runtime_env()
    body = ["# 速卖通链接屏蔽检测运行配置"]
    body += [f"{key}={value}" for key, value in values.items()]
    runtime_env.write_text("\n".join(body) + "\n", encoding="utf-8")
    return runtime_env


def build():
    print("正在收集依赖，打包速卖通链接屏蔽检测（单文件 EXE）...")
    print("说明：运行依赖和一份干净的 .env 配置会内嵌到 EXE 中。")
    print("---------------------------------------------------------")

    runtime_env = _write_runtime_env()

    icon_param = []
    if os.path.exists("app_icon.ico"):
        icon_param = ["--icon", "app_icon.ico"]

    command = [
        "pyinstaller",
        "--noconfirm",
        "--onefile",
        "--windowed",
    ] + icon_param + [
        "--add-data", f"{runtime_env};.",
        "--collect-all", "DrissionPage",
        "--collect-all", "cryptography",
        "--name", APP_NAME,
        "gui.py",
    ]
    subprocess.run(command, check=True)

    exe_path = Path("dist") / f"{APP_NAME}.exe"
    print("\n打包完成。")
    print(f"单文件 EXE：{exe_path}")
    print("已内嵌运行配置；未放入旧代理账号或其他无关密钥。")


if __name__ == "__main__":
    build()


