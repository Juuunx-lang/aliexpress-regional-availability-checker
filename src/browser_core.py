import os
from DrissionPage import ChromiumPage, ChromiumOptions

VALID_LOAD_MODES = {'normal', 'eager', 'none'}


def _env_int(name, default):
    try:
        return int(os.environ.get(name, default))
    except (TypeError, ValueError):
        return int(default)


def _env_float(name, default):
    try:
        return float(os.environ.get(name, default))
    except (TypeError, ValueError):
        return float(default)


def create_browser(proxy=None, use_takeover=True):
    """
    初始化浏览器。
    为了应对极致反爬，默认开启 use_takeover（接管模式）。
    此模式将去接管你本地指定端口已经运行的真实 Chrome 浏览器，
    此时拥有最完美的指纹和持久化 Cookie，几乎不可能触发反爬。
    """
    print("[Browser] 正在连接持久化浏览器，请稍候...")
    co = ChromiumOptions()
    load_mode = os.environ.get("BROWSER_LOAD_MODE", "eager").strip().lower()
    if load_mode not in VALID_LOAD_MODES:
        load_mode = "eager"
    co.set_load_mode(load_mode)
    retry_times = max(_env_int("NAV_RETRY_TIMES", 0), 0)
    retry_interval = max(_env_float("NAV_RETRY_INTERVAL", 0), 0)
    co.set_retry(times=retry_times, interval=retry_interval)
    print(f"[Browser] 页面加载模式: {load_mode}")
    print(f"[Browser] 页面导航重试: {retry_times} 次，间隔 {retry_interval}s")
    
    if use_takeover:
        # 接管端口默认 9222 的浏览器
        co.set_local_port(9222)
        print("[Browser] 🔌 已开启接管模式！将控制你本地已经打开的 Chrome")
    else:
        co.auto_port()
        co.incognito(False)
        co.set_argument('--lang=ru-RU,ru,en')

    try:
        page = ChromiumPage(co)
        page.retry_times = retry_times
        page.retry_interval = retry_interval
        return page
    except Exception as e:
        msg = (
            "\n❌ 无法连接到持久化浏览器！！！\n"
            "请你在终端里输入以下命令，手动启动一个开放了端口的浏览器，然后再运行我：\n"
            r'chrome.exe --remote-debugging-port=9222 --user-data-dir="D:\chrome_data"' "\n"
            f"详细报错：{e}"
        )
        print(msg)
        raise RuntimeError(msg) from e
