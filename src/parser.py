# -*- coding: utf-8 -*-
import base64
import hashlib
import json
import os
import random
import re
import shutil
import sqlite3
import tempfile
import time
from pathlib import Path
from urllib.parse import urlencode

import requests

# GUI 日志回调，由 BatchWorker 在启动前注入
_gui_log = None
_brazil_cookie_header = ""
_brazil_api_last_request_at = 0.0
_brazil_proxy_manager = None
_brazil_current_proxy = None
_brazil_current_proxy_uses = 0


def _env_float(name, default):
    try:
        return float(os.environ.get(name, default))
    except (TypeError, ValueError):
        return float(default)


def _env_int(name, default):
    try:
        return int(os.environ.get(name, default))
    except (TypeError, ValueError):
        return int(default)


def _env_bool(name, default):
    raw = os.environ.get(name)
    if raw is None:
        return bool(default)
    return raw.strip().lower() not in ("0", "false", "no", "off")


def _page_load_timeout():
    return _env_float("PAGE_LOAD_TIMEOUT", 10)


def _poll_max_wait():
    return _env_float("POLL_MAX_WAIT", 6)


def _poll_interval():
    return max(_env_float("POLL_INTERVAL", 0.15), 0.05)


def _full_captcha_scan_interval():
    return max(_env_float("FULL_CAPTCHA_SCAN_INTERVAL", 0.6), 0.2)


def _nav_retry_times():
    return max(_env_int("NAV_RETRY_TIMES", 0), 0)


def _nav_retry_interval():
    return max(_env_float("NAV_RETRY_INTERVAL", 0), 0)


def _brazil_404_recheck_enabled():
    return _env_bool("BRAZIL_404_RECHECK", False)


def _brazil_404_recheck_times():
    # 巴西站假 404 最怕同一个标签页被程序连续刷新/重新导航。
    # 只做一次类似人工的刷新，然后被动等待页面稳定，避免把刚出的商品页又打回 404。
    return 1


def _brazil_404_recheck_wait():
    return max(_env_float("BRAZIL_404_RECHECK_WAIT", 1.5), 0)


def _brazil_recheck_stabilize_wait():
    return max(_env_float("BRAZIL_RECHECK_STABILIZE_WAIT", 1.2), 0)


def _brazil_ok_stable_wait():
    return max(_env_float("BRAZIL_OK_STABLE_WAIT", 2.0), 0)


def _brazil_poll_max_wait():
    return max(_env_float("BRAZIL_POLL_MAX_WAIT", 10), _poll_max_wait())


def _brazil_404_confirm_wait():
    if os.environ.get("BRAZIL_404_CONFIRM_WAIT") is None:
        return _brazil_poll_max_wait()
    return max(_env_float("BRAZIL_404_CONFIRM_WAIT", _brazil_poll_max_wait()), 0)


def _brazil_clear_cookies_enabled():
    return _env_bool("BRAZIL_CLEAR_COOKIES", True)


def _brazil_native_navigation_enabled():
    return _env_bool("BRAZIL_NATIVE_NAVIGATION", False)


def _brazil_api_detect_enabled():
    return _env_bool("BRAZIL_API_DETECT", True)


def brazil_api_detect_enabled():
    return _brazil_api_detect_enabled()


def _brazil_api_timeout():
    return max(_env_float("BRAZIL_API_TIMEOUT", 12), 3)


def _brazil_api_min_interval():
    return max(_env_float("BRAZIL_API_MIN_INTERVAL", 3.0), 0)


def _brazil_api_jitter():
    return max(_env_float("BRAZIL_API_JITTER", 2.0), 0)


def _brazil_api_user_validate_retries():
    return max(_env_int("BRAZIL_API_USER_VALIDATE_RETRIES", 3), 0)


def _brazil_api_user_validate_wait():
    return max(_env_float("BRAZIL_API_USER_VALIDATE_WAIT", 60), 0)


def _brazil_api_user_validate_backoff():
    return max(_env_float("BRAZIL_API_USER_VALIDATE_BACKOFF", 1.6), 1)


def _brazil_api_proxy_enabled():
    return _env_bool("BRAZIL_API_PROXY_ENABLED", False)


def _brazil_api_proxy_rotate_every():
    return max(_env_int("BRAZIL_API_PROXY_ROTATE_EVERY", 0), 0)


def _chrome_user_data_dir():
    return os.environ.get("CHROME_USER_DATA_DIR", r"D:\chrome_data").strip() or r"D:\chrome_data"


def _chrome_profile_dir():
    return os.environ.get("CHROME_PROFILE_DIR", "Default").strip() or "Default"


def _brazil_cookie_from_profile_enabled():
    return _env_bool("BRAZIL_COOKIE_FROM_PROFILE", True)


def _brazil_two_stage_detect_enabled():
    return _env_bool("BRAZIL_TWO_STAGE_DETECT", True)


def _brazil_warmup_wait():
    return max(_env_float("BRAZIL_WARMUP_WAIT", 4), 0)


def _brazil_detached_detect_enabled():
    return _env_bool("BRAZIL_DETACHED_DETECT", True)


def _brazil_native_page_wait():
    return max(_env_float("BRAZIL_NATIVE_PAGE_WAIT", 8), 1)

CAPTCHA_URL_MARKERS = (
    '/punish',
    '/verify',
    'sec.aliexpress',
    'captcha',
)

QUICK_CAPTCHA_SELS = [
    '#baxia-dialog-content',
    'css:iframe[src*="recaptcha"]',
    'css:iframe[src*="captcha"]',
    'css:iframe[src*="verify"]',
    'css:iframe[src*="punish"]',
    'css:.g-recaptcha',
    'css:[id*="captcha" i]',
    'css:[class*="captcha" i]',
    'css:[id*="baxia" i]',
    'css:[class*="baxia" i]',
    'css:.nc-container',
    'css:[class*="nc_wrapper"]',
]

SLOW_CAPTCHA_SELS = [
    'xpath://*[contains(text(), "Please select all images")]',
    'xpath://*[contains(text(), "No matched pictures")]',
    'xpath://*[contains(text(), "I am not a robot")]',
    'xpath://*[contains(text(), "I\'m not a robot")]',
    'xpath://*[contains(text(), "Click to verify")]',
    'xpath://*[contains(text(), "拖动滑块")]',
    'xpath://*[contains(text(), "验证码")]',
]

CAPTCHA_SELS = QUICK_CAPTCHA_SELS + SLOW_CAPTCHA_SELS
BRAZIL_SETUP_URL = "https://pt.aliexpress.com/?gatewayAdapt=glo2bra"

def set_log_callback(cb):
    global _gui_log
    _gui_log = cb

def _log(msg: str):
    print(msg)
    if _gui_log:
        try:
            _gui_log(msg)
        except Exception:
            pass


def _is_visible(ele):
    try:
        return ele.states.is_displayed
    except Exception:
        try:
            return ele.is_displayed()
        except Exception:
            return True


def _captcha_reason(page, full_scan=True):
    try:
        current_url = (page.url or "").lower()
        for marker in CAPTCHA_URL_MARKERS:
            if marker in current_url:
                return f"url:{marker}"
    except Exception:
        pass

    selectors = CAPTCHA_SELS if full_scan else QUICK_CAPTCHA_SELS
    for sel in selectors:
        try:
            ele = page.ele(sel, timeout=0)
            if ele and _is_visible(ele):
                return sel
        except Exception:
            pass
    return None


def _has_captcha(page, label="", full_scan=True):
    reason = _captcha_reason(page, full_scan=full_scan)
    if reason:
        prefix = f"{label} " if label else ""
        _log(f"⚠️ {prefix}检测到页面验证码，需要人工处理。命中: {reason}")
        return True
    return False


def _has_any_element(page, selectors):
    for sel in selectors:
        try:
            if page.ele(sel, timeout=0):
                return True
        except Exception:
            pass
    return False


def _cookie_header_from_page(page):
    try:
        cookies = page.run_cdp("Network.getAllCookies").get("cookies", [])
    except Exception as e:
        _log(f"[巴西仓接口] 获取浏览器 Cookie 失败: {e}")
        return ""

    wanted = []
    for cookie in cookies:
        domain = cookie.get("domain", "")
        if any(d in domain for d in ("aliexpress.com", "acs.aliexpress.com")):
            name = cookie.get("name")
            value = cookie.get("value")
            if name and value is not None:
                wanted.append(f"{name}={value}")
    return "; ".join(wanted)


def set_brazil_api_cookie_from_page(page):
    global _brazil_cookie_header
    _brazil_cookie_header = _brazilized_cookie_header(_cookie_header_from_page(page))
    if _brazil_cookie_header:
        masked_count = _brazil_cookie_header.count("=")
        _log(f"[巴西仓接口] 已捕获浏览器 Cookie（{masked_count} 项），后续使用后台接口检测")
        return True
    _log("[巴西仓接口] 未捕获到有效 Cookie，无法使用后台接口检测")
    return False



def set_brazil_api_cookie_from_env():
    global _brazil_cookie_header
    shared_cookie = os.environ.get("BRAZIL_COOKIE", "").strip()
    if not shared_cookie:
        return False
    _brazil_cookie_header = _brazilized_cookie_header(shared_cookie)
    masked_count = _brazil_cookie_header.count("=")
    _log(f"[巴西仓接口] 已读取共享 BRAZIL_COOKIE（{masked_count} 项），后续使用后台接口检测")
    return True
def _cookie_value(cookie_header, name):
    for part in (cookie_header or "").split(";"):
        part = part.strip()
        if part.startswith(name + "="):
            return part.split("=", 1)[1]
    return ""


def _cookie_pairs(cookie_header):
    pairs = {}
    for part in (cookie_header or "").split(";"):
        part = part.strip()
        if "=" in part:
            k, v = part.split("=", 1)
            if k:
                pairs[k] = v
    return pairs


def _cookie_header_from_pairs(pairs):
    return "; ".join(f"{k}={v}" for k, v in pairs.items() if k)


def _brazilized_cookie_header(cookie_header):
    pairs = _cookie_pairs(cookie_header)
    aep = pairs.get("aep_usuc_f", "")
    if "site=bra" not in aep or "region=BR" not in aep:
        pairs["aep_usuc_f"] = (
            "site=bra&province=903200010000000000&city=903200010028000000"
            "&c_tp=BRL&region=BR&b_locale=pt_BR&ae_u_p_s=2"
        )
    return _cookie_header_from_pairs(pairs)


def _dpapi_unprotect(data):
    import ctypes
    from ctypes import wintypes

    class DATA_BLOB(ctypes.Structure):
        _fields_ = [
            ("cbData", wintypes.DWORD),
            ("pbData", ctypes.POINTER(ctypes.c_char)),
        ]

    data_buffer = ctypes.create_string_buffer(data)
    in_blob = DATA_BLOB(len(data), ctypes.cast(data_buffer, ctypes.POINTER(ctypes.c_char)))
    out_blob = DATA_BLOB()
    if not ctypes.windll.crypt32.CryptUnprotectData(
        ctypes.byref(in_blob), None, None, None, None, 0, ctypes.byref(out_blob)
    ):
        raise OSError("CryptUnprotectData failed")
    try:
        return ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(out_blob.pbData)


def _chrome_master_key(user_data_dir):
    local_state = Path(user_data_dir) / "Local State"
    if not local_state.exists():
        return None
    data = json.loads(local_state.read_text(encoding="utf-8", errors="ignore"))
    encrypted_key = ((data.get("os_crypt") or {}).get("encrypted_key") or "")
    if not encrypted_key:
        return None
    raw = base64.b64decode(encrypted_key)
    if raw.startswith(b"DPAPI"):
        raw = raw[5:]
    return _dpapi_unprotect(raw)


def _decrypt_chrome_cookie(encrypted_value, master_key):
    if not encrypted_value:
        return ""
    encrypted_value = bytes(encrypted_value)
    if encrypted_value.startswith((b"v10", b"v11")):
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM

        if not master_key:
            return ""
        nonce = encrypted_value[3:15]
        ciphertext = encrypted_value[15:]
        return AESGCM(master_key).decrypt(nonce, ciphertext, None).decode("utf-8", errors="ignore")
    return _dpapi_unprotect(encrypted_value).decode("utf-8", errors="ignore")


def _cookie_db_candidates(user_data_dir, profile_dir):
    profile_path = Path(user_data_dir) / profile_dir
    return [
        profile_path / "Network" / "Cookies",
        profile_path / "Cookies",
    ]


def _copy_cookie_db(cookie_db, temp_dir):
    target = Path(temp_dir) / "Cookies"
    shutil.copy2(cookie_db, target)
    for suffix in ("-wal", "-shm"):
        sidecar = Path(str(cookie_db) + suffix)
        if sidecar.exists():
            shutil.copy2(sidecar, Path(str(target) + suffix))
    return target


def _cookie_header_from_profile(user_data_dir=None, profile_dir=None):
    user_data_dir = user_data_dir or _chrome_user_data_dir()
    profile_dir = profile_dir or _chrome_profile_dir()
    master_key = _chrome_master_key(user_data_dir)

    cookie_db = next((p for p in _cookie_db_candidates(user_data_dir, profile_dir) if p.exists()), None)
    if not cookie_db:
        _log(f"[巴西仓接口] 未找到 Chrome Cookie 数据库: {Path(user_data_dir) / profile_dir}")
        return ""

    pairs = {}
    with tempfile.TemporaryDirectory(prefix="ae_cookie_") as tmp:
        copied_db = _copy_cookie_db(cookie_db, tmp)
        conn = sqlite3.connect(str(copied_db))
        try:
            rows = conn.execute(
                """
                SELECT host_key, name, value, encrypted_value
                FROM cookies
                WHERE host_key LIKE '%aliexpress.com%' OR host_key LIKE '%taobao.com%'
                ORDER BY creation_utc
                """
            ).fetchall()
        finally:
            conn.close()

    for _host, name, value, encrypted_value in rows:
        if not name:
            continue
        cookie_value = value or ""
        if not cookie_value and encrypted_value:
            try:
                cookie_value = _decrypt_chrome_cookie(encrypted_value, master_key)
            except Exception:
                cookie_value = ""
        if cookie_value:
            pairs[name] = cookie_value

    return _brazilized_cookie_header(_cookie_header_from_pairs(pairs))


def set_brazil_api_cookie_from_profile():
    global _brazil_cookie_header
    if not _brazil_cookie_from_profile_enabled():
        return False
    _brazil_cookie_header = _cookie_header_from_profile()
    if _brazil_cookie_header:
        masked_count = _brazil_cookie_header.count("=")
        _log(f"[巴西仓接口] 已从 Chrome 用户目录读取 Cookie（{masked_count} 项），后续使用后台接口检测")
        return True
    _log("[巴西仓接口] 未能从 Chrome 用户目录读取有效 Cookie")
    return False


def _json_from_jsonp(text):
    text = (text or "").strip()
    if text.startswith("{"):
        return json.loads(text)
    match = re.search(r"^[^(]*\((.*)\)\s*;?\s*$", text, re.S)
    if not match:
        raise ValueError("响应不是 JSON/JSONP")
    return json.loads(match.group(1))


def _payload_ret_text(payload):
    return " ".join(str(x) for x in (payload or {}).get("ret", []))


def _is_brazil_user_validate(ret_text):
    upper = (ret_text or "").upper()
    return "FAIL_SYS_USER_VALIDATE" in upper or "RGV587" in upper or "USER_VALIDATE" in upper


def _sleep_before_brazil_api_request():
    global _brazil_api_last_request_at

    target_interval = _brazil_api_min_interval()
    jitter = _brazil_api_jitter()
    if jitter:
        target_interval += random.uniform(0, jitter)
    if target_interval <= 0:
        return

    now = time.time()
    elapsed = now - _brazil_api_last_request_at if _brazil_api_last_request_at else target_interval
    wait = target_interval - elapsed
    if wait > 0:
        if wait >= 1:
            _log(f"[巴西仓接口] 节流等待 {wait:.1f}s，降低 mtop 风控概率...")
        time.sleep(wait)
    _brazil_api_last_request_at = time.time()


def _mask_proxy(proxy):
    if not proxy:
        return ""
    return proxy.rsplit("@", 1)[-1]


def _clear_brazil_api_proxy(reason=""):
    global _brazil_current_proxy, _brazil_current_proxy_uses
    if _brazil_current_proxy and reason:
        _log(f"[巴西仓接口] 丢弃当前代理（{_mask_proxy(_brazil_current_proxy)}）：{reason}")
    _brazil_current_proxy = None
    _brazil_current_proxy_uses = 0


def _brazil_api_proxies():
    global _brazil_proxy_manager, _brazil_current_proxy, _brazil_current_proxy_uses

    if not _brazil_api_proxy_enabled():
        return None

    rotate_every = _brazil_api_proxy_rotate_every()
    needs_new_proxy = (
        not _brazil_current_proxy
        or (rotate_every > 0 and _brazil_current_proxy_uses >= rotate_every)
    )
    if needs_new_proxy:
        try:
            if _brazil_proxy_manager is None:
                from src.proxy_manager import ProxyManager

                _brazil_proxy_manager = ProxyManager()
            _brazil_current_proxy = _brazil_proxy_manager.get_proxy()
            _brazil_current_proxy_uses = 0
            if _brazil_current_proxy:
                _log(f"[巴西仓接口] 使用代理出口: {_mask_proxy(_brazil_current_proxy)}")
        except Exception as e:
            _log(f"[巴西仓接口] 获取代理失败，将直连请求: {e}")
            _brazil_current_proxy = None
            _brazil_current_proxy_uses = 0

    if not _brazil_current_proxy:
        return None

    _brazil_current_proxy_uses += 1
    proxy_url = _brazil_current_proxy
    if not proxy_url.startswith(("http://", "https://", "socks5://")):
        proxy_url = "http://" + proxy_url
    return {"http": proxy_url, "https": proxy_url}


def _brazil_pdp_data(product_id, cookie_header):
    acs_rt = _cookie_value(cookie_header, "acs_usuc_t")
    forever_token = ""
    if "acs_rt=" in acs_rt:
        for item in acs_rt.split("&"):
            if item.startswith("acs_rt="):
                forever_token = item.split("=", 1)[1]
                break
    if not forever_token:
        xman_us_f = _cookie_value(cookie_header, "xman_us_f")
        if "acs_rt=" in xman_us_f:
            for item in xman_us_f.split("&"):
                if item.startswith("acs_rt="):
                    forever_token = item.split("=", 1)[1]
                    break

    ext = {
        "foreverRandomToken": forever_token,
        "site": "bra",
        "crawler": False,
        "x-m-biz-bx-region": "",
        "signedIn": False,
        "host": "pt.aliexpress.com",
    }
    return {
        "productId": str(product_id),
        "_lang": "en_BR",
        "_currency": "BRL",
        "country": "BR",
        "province": "903200010000000000",
        "city": "903200010028000000",
        "channel": "",
        "pdp_ext_f": "",
        "pdpNPI": "",
        "sourceType": "",
        "clientType": "pc",
        "ext": json.dumps(ext, separators=(",", ":")),
    }


def _merge_response_cookies(cookie_header, response):
    if not response.cookies:
        return _brazilized_cookie_header(cookie_header)
    values = _cookie_pairs(cookie_header)
    for cookie in response.cookies:
        values[cookie.name] = cookie.value
    return _brazilized_cookie_header(_cookie_header_from_pairs(values))


def _request_brazil_pdp_once(product_id, cookie_header):
    if not cookie_header:
        cookie_header = _brazil_cookie_header or os.environ.get("BRAZIL_COOKIE", "")
    if not cookie_header:
        return None, "NO_COOKIE", None
    cookie_header = _brazilized_cookie_header(cookie_header)

    tk = _cookie_value(cookie_header, "_m_h5_tk")
    token = tk.split("_", 1)[0] if tk else ""

    app_key = "12574478"
    api = "mtop.aliexpress.pdp.pc.query"
    t = str(int(time.time() * 1000))
    data_obj = _brazil_pdp_data(product_id, cookie_header)
    data = json.dumps(data_obj, separators=(",", ":"))
    sign_src = f"{token}&{t}&{app_key}&{data}"
    sign = hashlib.md5(sign_src.encode("utf-8")).hexdigest()
    callback = "mtopjsonp1"

    params = {
        "jsv": "2.5.1",
        "appKey": app_key,
        "t": t,
        "sign": sign,
        "api": api,
        "type": "originaljsonp",
        "v": "1.0",
        "timeout": "15000",
        "dataType": "originaljsonp",
        "callback": callback,
        "data": data,
    }
    url = "https://acs.aliexpress.com/h5/mtop.aliexpress.pdp.pc.query/1.0/?" + urlencode(params)
    headers = {
        "accept": "*/*",
        "accept-language": "zh-CN,zh;q=0.9,en;q=0.8",
        "cookie": cookie_header,
        "referer": "https://pt.aliexpress.com/",
        "sec-fetch-dest": "script",
        "sec-fetch-mode": "no-cors",
        "sec-fetch-site": "same-site",
        "sec-ch-ua": '"Google Chrome";v="149", "Chromium";v="149", "Not)A;Brand";v="24"',
        "sec-ch-ua-mobile": "?0",
        "sec-ch-ua-platform": '"Windows"',
        "user-agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/149.0.0.0 Safari/537.36"
        ),
    }
    _sleep_before_brazil_api_request()
    try:
        resp = requests.get(url, headers=headers, timeout=_brazil_api_timeout(), proxies=_brazil_api_proxies())
    except requests.exceptions.RequestException:
        _clear_brazil_api_proxy("网络请求失败")
        raise
    resp.raise_for_status()
    return _json_from_jsonp(resp.text), None, resp


def _request_brazil_pdp(product_id):
    global _brazil_cookie_header

    cookie_header = _brazilized_cookie_header(_brazil_cookie_header or os.environ.get("BRAZIL_COOKIE", ""))
    retries = _brazil_api_user_validate_retries()
    wait_base = _brazil_api_user_validate_wait()
    backoff = _brazil_api_user_validate_backoff()

    last_payload = None
    last_err = None
    for attempt in range(retries + 1):
        payload, err, resp = _request_brazil_pdp_once(product_id, cookie_header)
        last_payload, last_err = payload, err
        if err:
            return payload, err

        ret_text = _payload_ret_text(payload)
        if "TOKEN" in ret_text.upper() and resp is not None:
            new_cookie = _merge_response_cookies(cookie_header, resp)
            if new_cookie != cookie_header:
                cookie_header = new_cookie
                _brazil_cookie_header = new_cookie
                _log("[巴西仓接口] mtop token 已刷新，自动重试当前商品...")
                payload, err, _resp = _request_brazil_pdp_once(product_id, _brazil_cookie_header)
                last_payload, last_err = payload, err
                if err:
                    return payload, err
                ret_text = _payload_ret_text(payload)

        if _is_brazil_user_validate(ret_text) and attempt < retries:
            _clear_brazil_api_proxy("mtop 风控限流")
            wait = wait_base * (backoff ** attempt)
            if wait > 0 and _brazil_api_jitter():
                wait += random.uniform(0, _brazil_api_jitter())
            if wait > 0:
                _log(
                    f"[巴西仓接口] 命中 mtop 风控限流（{ret_text}），"
                    f"冷却 {wait:.1f}s 后重试当前商品 {attempt + 1}/{retries}..."
                )
                time.sleep(wait)
            else:
                _log(
                    f"[巴西仓接口] 命中 mtop 风控限流（{ret_text}），"
                    f"已丢弃当前代理，立即换 IP 重试当前商品 {attempt + 1}/{retries}..."
                )
            continue

        if _is_brazil_user_validate(ret_text):
            _clear_brazil_api_proxy("mtop 风控限流")
        return payload, err

    return last_payload, last_err


def _classify_brazil_pdp_response(payload):
    if not payload:
        return "ERROR", "empty response"

    ret = payload.get("ret") or []
    ret_text = _payload_ret_text(payload)
    if _is_brazil_user_validate(ret_text):
        return "USER_VALIDATE", ret_text
    if any(k in ret_text.upper() for k in ("FAIL_SYS_TOKEN_EXPIRED", "FAIL_SYS_TOKEN_EXOIRED", "ILLEGAL_ACCESS", "SESSION_EXPIRED")):
        return "ERROR", ret_text
    if "SUCCESS" not in ret_text.upper():
        return "ERROR", ret_text or "ret not success"

    result = (((payload.get("data") or {}).get("result")) or {})
    title = ((result.get("PRODUCT_TITLE") or {}).get("text") or "").strip()
    price = result.get("PRICE") or {}
    sku = result.get("SKU") or {}
    bottom = result.get("BOTTOM_BAR_PC") or {}
    price_extend = result.get("PRICE_EXTEND") or {}

    hide_buy = bottom.get("hideBuyNow")
    hide_cart = bottom.get("hideAddCart")
    product_in_brazil = "product in brazil" in str(price_extend).lower()

    if title and price and sku and (hide_buy is False or hide_cart is False):
        detail = title[:80]
        if product_in_brazil:
            detail += " | Product in Brazil"
        return "OK", detail

    blocked_bits = []
    if not title:
        blocked_bits.append("no title")
    if not price:
        blocked_bits.append("no price")
    if not sku:
        blocked_bits.append("no sku")
    if hide_buy is True and hide_cart is True:
        blocked_bits.append("buy/cart hidden")
    return "BLOCKED", ", ".join(blocked_bits) or "missing purchasable detail"


def check_link_blocked_brazil_api(sku_id):
    _log(f"\n>>>> [巴西仓接口] 正在检测商品ID: {sku_id}")
    try:
        payload, err = _request_brazil_pdp(sku_id)
        if err:
            _log(f"[巴西仓接口] 请求准备失败: {err}")
            return "ERROR"
        status, detail = _classify_brazil_pdp_response(payload)
        _log(f"[巴西仓接口] 判定: {status}  {detail}")
        return status
    except requests.exceptions.RequestException as e:
        _log(f"[巴西仓接口] 网络请求失败: {e}")
        return "NET_ERROR"
    except Exception as e:
        _log(f"[巴西仓接口] 请求失败: {e}")
        return "ERROR"


def _bring_page_to_front(page, label=""):
    try:
        page.run_cdp("Page.bringToFront")
        if label:
            _log(f"{label} 已将 Chrome 页面切到前台")
    except Exception as e:
        if label:
            _log(f"{label} Chrome 页面前置失败（非致命）: {e}")


def _stop_loading(page):
    try:
        page.run_cdp("Page.stopLoading")
    except Exception:
        pass


def _find_browser_hwnd(page):
    try:
        import ctypes

        pid = getattr(getattr(page, "browser", None), "process_id", None)
        if not pid:
            return None

        user32 = ctypes.windll.user32
        hwnds = []
        title_hint = ""

        EnumWindowsProc = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

        def callback(hwnd, _lparam):
            if not user32.IsWindowVisible(hwnd):
                return True

            found_pid = ctypes.c_ulong()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(found_pid))
            if int(found_pid.value) != int(pid):
                return True

            length = user32.GetWindowTextLengthW(hwnd)
            if length <= 0:
                return True

            buff = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, buff, length + 1)
            title = buff.value or ""
            if "Chrome" in title or "AliExpress" in title or (title_hint and title_hint in title):
                hwnds.append(hwnd)
            return True

        user32.EnumWindows(EnumWindowsProc(callback), 0)
        return hwnds[0] if hwnds else None
    except Exception:
        return None


def _native_press_f5(page):
    try:
        import ctypes

        _bring_page_to_front(page)
        hwnd = _find_browser_hwnd(page)
        if hwnd:
            user32 = ctypes.windll.user32
            SW_RESTORE = 9
            user32.ShowWindow(hwnd, SW_RESTORE)
            user32.SetForegroundWindow(hwnd)
            time.sleep(0.15)

        VK_F5 = 0x74
        KEYEVENTF_KEYUP = 0x0002
        ctypes.windll.user32.keybd_event(VK_F5, 0, 0, 0)
        time.sleep(0.05)
        ctypes.windll.user32.keybd_event(VK_F5, 0, KEYEVENTF_KEYUP, 0)
        return True
    except Exception as e:
        _log(f"[巴西仓] Windows 原生 F5 失败，改用 CDP 按键: {e}")
        return False


def _native_key(vk, key_up=False):
    import ctypes

    KEYEVENTF_KEYUP = 0x0002
    flags = KEYEVENTF_KEYUP if key_up else 0
    ctypes.windll.user32.keybd_event(vk, 0, flags, 0)


def _native_hotkey(*vks):
    for vk in vks:
        _native_key(vk, key_up=False)
        time.sleep(0.02)
    for vk in reversed(vks):
        _native_key(vk, key_up=True)
        time.sleep(0.02)


def _native_type_text(text):
    import ctypes

    ULONG_PTR = ctypes.c_ulonglong if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_ulong

    class KEYBDINPUT(ctypes.Structure):
        _fields_ = [
            ("wVk", ctypes.c_ushort),
            ("wScan", ctypes.c_ushort),
            ("dwFlags", ctypes.c_ulong),
            ("time", ctypes.c_ulong),
            ("dwExtraInfo", ULONG_PTR),
        ]

    class INPUT_UNION(ctypes.Union):
        _fields_ = [("ki", KEYBDINPUT)]

    class INPUT(ctypes.Structure):
        _fields_ = [("type", ctypes.c_ulong), ("u", INPUT_UNION)]

    INPUT_KEYBOARD = 1
    KEYEVENTF_KEYUP = 0x0002
    KEYEVENTF_UNICODE = 0x0004

    events = []
    for ch in text:
        code = ord(ch)
        events.append(INPUT(INPUT_KEYBOARD, INPUT_UNION(ki=KEYBDINPUT(0, code, KEYEVENTF_UNICODE, 0, 0))))
        events.append(INPUT(INPUT_KEYBOARD, INPUT_UNION(ki=KEYBDINPUT(0, code, KEYEVENTF_UNICODE | KEYEVENTF_KEYUP, 0, 0))))

    if not events:
        return True

    arr = (INPUT * len(events))(*events)
    sent = ctypes.windll.user32.SendInput(len(events), ctypes.byref(arr), ctypes.sizeof(INPUT))
    return sent == len(events)


def _native_open_url(page, url, label="[巴西仓]"):
    try:
        import ctypes

        hwnd = _find_browser_hwnd(page)
        if hwnd:
            user32 = ctypes.windll.user32
            SW_RESTORE = 9
            user32.ShowWindow(hwnd, SW_RESTORE)
            # 轻点 Alt 可绕过 Windows 前台窗口限制，让 SetForegroundWindow 更可靠。
            VK_MENU = 0x12
            _native_key(VK_MENU)
            _native_key(VK_MENU, key_up=True)
            user32.SetForegroundWindow(hwnd)
            time.sleep(0.2)

        VK_CONTROL = 0x11
        VK_L = 0x4C
        VK_RETURN = 0x0D
        _native_hotkey(VK_CONTROL, VK_L)
        time.sleep(0.08)
        if not _native_type_text(url):
            _log(f"{label} Windows 原生输入 URL 失败")
            return False
        time.sleep(0.05)
        _native_key(VK_RETURN)
        _native_key(VK_RETURN, key_up=True)
        _log(f"{label} 已用系统级地址栏导航打开: {url}")
        time.sleep(0.8)
        return True
    except Exception as e:
        _log(f"{label} 系统级地址栏导航失败，回退到 CDP 导航: {e}")
        return False


def _focus_browser_content(page):
    try:
        import ctypes
        from ctypes import wintypes

        hwnd = _find_browser_hwnd(page)
        if not hwnd:
            return False

        user32 = ctypes.windll.user32
        SW_RESTORE = 9
        user32.ShowWindow(hwnd, SW_RESTORE)
        user32.SetForegroundWindow(hwnd)
        time.sleep(0.15)

        rect = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        x = rect.left + max(300, min(900, (rect.right - rect.left) // 2))
        y = rect.top + max(320, min(650, (rect.bottom - rect.top) // 2))
        user32.SetCursorPos(x, y)
        MOUSEEVENTF_LEFTDOWN = 0x0002
        MOUSEEVENTF_LEFTUP = 0x0004
        user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
        time.sleep(0.03)
        user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
        time.sleep(0.1)
        return True
    except Exception as e:
        _log(f"[巴西仓] 聚焦浏览器页面失败（非致命）: {e}")
        return False


def _clipboard_text():
    try:
        import ctypes

        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        CF_UNICODETEXT = 13

        for _ in range(10):
            if user32.OpenClipboard(None):
                break
            time.sleep(0.05)
        else:
            return ""

        try:
            if not user32.IsClipboardFormatAvailable(CF_UNICODETEXT):
                return ""
            handle = user32.GetClipboardData(CF_UNICODETEXT)
            if not handle:
                return ""
            ptr = kernel32.GlobalLock(handle)
            if not ptr:
                return ""
            try:
                return ctypes.wstring_at(ptr)
            finally:
                kernel32.GlobalUnlock(handle)
        finally:
            user32.CloseClipboard()
    except Exception:
        return ""


def _empty_clipboard():
    try:
        import ctypes

        user32 = ctypes.windll.user32
        if user32.OpenClipboard(None):
            try:
                user32.EmptyClipboard()
            finally:
                user32.CloseClipboard()
    except Exception:
        pass


def _native_copy_page_text(page):
    VK_CONTROL = 0x11
    VK_A = 0x41
    VK_C = 0x43
    VK_ESCAPE = 0x1B

    for attempt in range(1, 4):
        _focus_browser_content(page)
        _native_key(VK_ESCAPE)
        _native_key(VK_ESCAPE, key_up=True)
        time.sleep(0.05)
        _empty_clipboard()
        _native_hotkey(VK_CONTROL, VK_A)
        time.sleep(0.05)
        _native_hotkey(VK_CONTROL, VK_C)
        time.sleep(0.35)
        text = _clipboard_text().strip()
        if text and not (text.startswith("http") and len(text) < 300):
            _log(f"[巴西仓] 已通过普通浏览器复制页面文本（{len(text)} 字符）")
            return text
        _log(f"[巴西仓] 第 {attempt} 次复制页面文本未取到有效内容，重试...")
    return ""


def _classify_brazil_page_text(text):
    normalized = " ".join((text or "").split())
    lower = normalized.lower()

    if any(k in lower for k in ("captcha", "verification", "verify", "i am not a robot", "robot", "验证码", "拖动滑块")):
        return "CAPTCHA"

    ok_markers = (
        "comprar",
        "adicionar ao carrinho",
        "vendido por",
        "frete grátis",
        "produto já no brasil",
        "devoluções grátis",
        "r$",
    )
    if any(k in lower for k in ok_markers):
        return "OK"

    blocked_markers = (
        "sorry, the page you requested",
        "page you requested can not",
        "can not be found",
        "esta página não existe",
        "página não encontrada",
        "you may also like",
    )
    if any(k in lower for k in blocked_markers):
        return "BLOCKED"

    return "ERROR"


def _check_link_blocked_brazil_detached(page, target_url):
    try:
        if _brazil_two_stage_detect_enabled():
            warmup_wait = _brazil_warmup_wait()
            _log(f"[巴西仓] 普通浏览器第一段预热打开，等待 {warmup_wait}s...")
            if not _native_open_url(page, target_url):
                return "ERROR"
            if warmup_wait:
                time.sleep(warmup_wait)

        page_wait = _brazil_native_page_wait()
        _log(f"[巴西仓] 普通浏览器正式打开同一链接，等待 {page_wait}s 后复制页面文本...")
        if not _native_open_url(page, target_url):
            return "ERROR"
        time.sleep(page_wait)
        text = _native_copy_page_text(page)
        status = _classify_brazil_page_text(text)
        _log(f"[巴西仓] 普通浏览器文本判定结果: {status}")
        if status == "ERROR":
            preview = text[:180].replace("\n", " ")
            _log(f"[巴西仓] 页面文本预览: {preview}")
        return status
    except Exception as e:
        _log(f"[巴西仓] 普通浏览器检测失败: {e}")
        return "ERROR"


def _cdp_press_f5(page):
    try:
        _bring_page_to_front(page)
        page.run_cdp(
            "Input.dispatchKeyEvent",
            type="keyDown",
            key="F5",
            code="F5",
            windowsVirtualKeyCode=116,
            nativeVirtualKeyCode=116,
        )
        page.run_cdp(
            "Input.dispatchKeyEvent",
            type="keyUp",
            key="F5",
            code="F5",
            windowsVirtualKeyCode=116,
            nativeVirtualKeyCode=116,
        )
        return True
    except Exception as e:
        _log(f"[巴西仓] CDP F5 失败，改用普通刷新: {e}")
        return False


def _press_f5(page):
    return _native_press_f5(page) or _cdp_press_f5(page)


def _brazil_recheck_reload(page, target_url, attempt):
    """
    巴西站 gatewayAdapt 假 404 更接近浏览器前端状态问题。
    复查时只做一次类似人工的刷新，之后让轮询被动等待页面稳定。
    """
    stabilize_wait = _brazil_recheck_stabilize_wait()
    if stabilize_wait:
        time.sleep(stabilize_wait)

    _log("[巴西仓] 复查刷新方式: 单次 Windows 原生 F5，随后停止干预等待稳定")
    if not _press_f5(page):
        page.refresh()


def _brazil_debug_snapshot(page, label):
    try:
        data = page.run_js(r"""
return (() => {
  const text = document.body ? document.body.innerText : '';
  const has404 = /Sorry, the page you requested|page you requested can not|não existe|não encontrada|404/i.test(text);
  const hasBuy = /Comprar agora|Adicionar ao carrinho|Buy Now|Add to Cart/i.test(text);
  const hasPrice = /R\$\s*\d|US\s*\$/i.test(text);
  const nav = performance.getEntriesByType('navigation').slice(-1).map(e => ({
    name: e.name,
    type: e.type,
    redirectCount: e.redirectCount,
    duration: Math.round(e.duration || 0),
    domContentLoaded: Math.round(e.domContentLoadedEventEnd || 0),
    load: Math.round(e.loadEventEnd || 0)
  }));
  const resources = performance.getEntriesByType('resource')
    .filter(e => /aliexpress|mtop|item|detail|gatewayAdapt|punish|verify|404|not.?found/i.test(e.name))
    .slice(-12)
    .map(e => ({
      name: e.name.slice(0, 140),
      type: e.initiatorType,
      duration: Math.round(e.duration || 0),
      transfer: e.transferSize || 0
    }));
  return {
    href: location.href,
    title: document.title,
    readyState: document.readyState,
    has404,
    hasBuy,
    hasPrice,
    nav,
    resources
  };
})();
""")
        if not isinstance(data, dict):
            _log(f"[巴西仓诊断] {label} 快照为空")
            return
        _log(
            f"[巴西仓诊断] {label} URL={data.get('href')} "
            f"title='{data.get('title')}' ready={data.get('readyState')} "
            f"has404={data.get('has404')} hasBuy={data.get('hasBuy')} hasPrice={data.get('hasPrice')}"
        )
        for item in data.get("nav") or []:
            _log(f"[巴西仓诊断] navigation type={item.get('type')} redirects={item.get('redirectCount')} duration={item.get('duration')}ms")
        for item in data.get("resources") or []:
            _log(
                f"[巴西仓诊断] resource type={item.get('type')} "
                f"duration={item.get('duration')}ms transfer={item.get('transfer')} url={item.get('name')}"
            )
    except Exception as e:
        _log(f"[巴西仓诊断] 快照采集失败（非致命）: {e}")


def _looks_like_brazil_404(page):
    try:
        current_url = (page.url or "").lower()
        if "pt.aliexpress.com/item/" not in current_url:
            return False
    except Exception:
        return False

    fake_404_sels = [
        'xpath://*[contains(text(), "Sorry, the page you requested")]',
        'xpath://*[contains(text(), "page you requested")]',
        'xpath://*[contains(text(), "You may also like")]',
        'xpath://*[contains(text(), "Esta página não existe")]',
        'xpath://*[contains(text(), "página não encontrada")]',
        'xpath://*[contains(text(), "não existe")]',
    ]
    if _has_any_element(page, fake_404_sels):
        return True

    try:
        title = (page.title or "").lower()
        return any(k in title for k in ("sorry", "not found", "404", "não existe", "não encontrada"))
    except Exception:
        return False


def _looks_like_russia_404(page):
    try:
        current_url = (page.url or "").lower()
        if "aliexpress.ru/item/" not in current_url:
            return ""
    except Exception:
        return ""

    title_markers = (
        "страница товара не существует",
        "такой страницы нет",
        "страницы нет",
        "not found",
        "404",
    )
    try:
        title = (page.title or "").lower()
        for marker in title_markers:
            if marker in title:
                return f"title:{marker}"
    except Exception:
        pass

    blocked_sels = [
        'xpath://*[contains(normalize-space(.), "Такой страницы нет")]',
        'xpath://*[contains(normalize-space(.), "Страница товара не существует")]',
        'xpath://*[contains(normalize-space(.), "Но есть много других")]',
    ]
    hit = _has_any_element(page, blocked_sels)
    if hit:
        return "dom:ru_404_text"

    try:
        text = page.run_js(
            "return document.body ? document.body.innerText.slice(0, 1200) : '';"
        ) or ""
        if "Такой страницы нет" in text:
            return "text:Такой страницы нет"
        if "Страница товара не существует" in text:
            return "text:Страница товара не существует"
    except Exception:
        pass

    return ""


def _looks_like_russia_rate_limit(page):
    try:
        current_url = (page.url or "").lower()
        if current_url.startswith("https://bixi-intl.alicdn.com/punish/") or current_url.startswith("http://bixi-intl.alicdn.com/punish/"):
            return "url:bixi-intl.alicdn.com/punish"
        if "aliexpress.ru" not in current_url:
            return ""
    except Exception:
        return ""

    markers = (
        "запросы из вашей сети похожи на автоматические",
        "попробуйте ещё раз через",
        "попробуйте еще раз через",
        "requests from your network look automated",
    )

    try:
        title = (page.title or "").lower()
        for marker in markers:
            if marker in title:
                return f"title:{marker}"
    except Exception:
        pass

    limit_sels = [
        'xpath://*[contains(normalize-space(.), "Запросы из вашей сети похожи на автоматические")]',
        'xpath://*[contains(normalize-space(.), "Попробуйте ещё раз через")]',
        'xpath://*[contains(normalize-space(.), "Попробуйте еще раз через")]',
    ]
    if _has_any_element(page, limit_sels):
        return "dom:ru_rate_limit_text"

    try:
        text = (
            page.run_js("return document.body ? document.body.innerText.slice(0, 1600) : '';")
            or ""
        ).lower()
        for marker in markers:
            if marker in text:
                return f"text:{marker}"
    except Exception:
        pass

    return ""


# ─────────────────────────────────────────────
#  俄仓检测
# ─────────────────────────────────────────────

def _russia_page_reached_target(page, target_url):
    """Return True only when Chrome is on the requested RU product page."""
    try:
        current_url = (page.url or "").lower()
        target_id = re.search(r"/item/(\d+)", target_url or "")
        if target_id:
            return target_id.group(1) in current_url and "aliexpress.ru" in current_url
        return (target_url or "").lower().split("?", 1)[0] in current_url
    except Exception:
        pass
    return False


def _wait_russia_target(page, target_url, timeout=3.0):
    deadline = time.time() + max(timeout, 0)
    while time.time() < deadline:
        if _russia_page_reached_target(page, target_url):
            return True
        time.sleep(0.15)
    return _russia_page_reached_target(page, target_url)


def _russia_route_current_link(page, target_url, reason):
    _log(f"[俄仓] {reason}，重新路由当前商品链接...")
    page.get(
        target_url,
        timeout=_page_load_timeout(),
        retry=1,
        interval=0.2,
    )


def check_link_blocked(page, target_url):
    """
    检测俄仓链接是否被屏蔽（aliexpress.ru）。
    被屏蔽页显示 "Такой страницы нет"。
    返回: "BLOCKED" / "OK" / "CAPTCHA" / "ERROR"
    """
    _log(f"\n>>>> [俄仓] 正在检测: {target_url}")

    try:
        page.get(
            target_url,
            timeout=_page_load_timeout(),
            retry=_nav_retry_times(),
            interval=_nav_retry_interval(),
        )
        if not _russia_page_reached_target(page, target_url):
            _log("[俄仓] 首次导航仍停留在空白/新标签页，立即重试当前链接...")
            page.get(
                target_url,
                timeout=_page_load_timeout(),
                retry=1,
                interval=0.2,
            )
    except Exception as e:
        _log(f"[俄仓] 页面加载失败: {e}")
        return "ERROR"

    rate_limit_reason = _looks_like_russia_rate_limit(page)

    if rate_limit_reason:
        _log(f"[俄仓] 检测到网络自动化限流，命中: {rate_limit_reason}")
        return "RATE_LIMIT"

    if _has_captcha(page, "[俄仓]"):
        return "CAPTCHA"

    ru_404_reason = _looks_like_russia_404(page)
    if ru_404_reason:
        _log(f"[俄仓] 快速判定 BLOCKED，命中: {ru_404_reason}")
        return "BLOCKED"

    BLOCKED_SELS = [
        'xpath://*[contains(normalize-space(.), "Такой страницы нет")]',
        'xpath://*[contains(normalize-space(.), "Страница товара не существует")]',
        'xpath://*[contains(normalize-space(.), "Но есть много других")]',
        'xpath://h1[contains(text(), "Такой страницы нет")]',
        'xpath://h2[contains(text(), "страницы нет")]',
        'xpath://h2[contains(text(), "Такой страницы")]',
    ]
    OK_SELS = [
        'css:div[class*="Price"]',
        'css:div[class*="product-main"]',
        '.product-price-value',
        '.price--currentPriceText--',
        'css:div[class*="Price_Price__mainPrice"]',
        'css:div[class*="snow-price"]',
        'css:h1[class*="title"]',
        'css:.product-title',
        'xpath://button[contains(text(), "В корзину")]',
        'xpath://button[contains(text(), "Купить")]',
        'css:div[class*="product-info"]',
    ]

    result = _poll_result(
        page,
        BLOCKED_SELS,
        OK_SELS,
        max_wait=_poll_max_wait(),
        rate_limit_checker=_looks_like_russia_rate_limit,
    )

    if result == "ERROR" and not _russia_page_reached_target(page, target_url):
        try:
            _russia_route_current_link(page, target_url, "轮询超时且当前页面不是本商品页")
        except Exception as e:
            _log(f"[俄仓] 重新路由当前商品链接失败: {e}")
            return "ERROR"
        result = _poll_result(
            page,
            BLOCKED_SELS,
            OK_SELS,
            max_wait=_poll_max_wait(),
            rate_limit_checker=_looks_like_russia_rate_limit,
        )

    return result


# ─────────────────────────────────────────────
#  巴西仓检测
# ─────────────────────────────────────────────

def setup_brazil_once(page):
    """
    巴西仓初始化：默认清理速卖通 Cookie，打开巴西站登录/地区确认页，
    等待用户完成登录并确认 Ship to 为 Brazil（由 GUI 弹窗确认）。
    """
    _log("\n>>>> [巴西仓] 打开速卖通巴西站登录/地区确认页...")

    if _brazil_clear_cookies_enabled():
        try:
            AE_DOMAINS = [
                'aliexpress.com', '.aliexpress.com',
                'pt.aliexpress.com', 'aliexpress.ru',
                'aliexpress.us', 'acs.aliexpress.com',
            ]
            all_cookies = page.run_cdp('Network.getAllCookies').get('cookies', [])
            deleted = 0
            for cookie in all_cookies:
                domain = cookie.get('domain', '')
                if any(domain == d or domain.endswith('.' + d.lstrip('.')) or d in domain
                       for d in AE_DOMAINS):
                    try:
                        page.run_cdp('Network.deleteCookies',
                                     name=cookie['name'],
                                     domain=cookie.get('domain'),
                                     path=cookie.get('path', '/'))
                        deleted += 1
                    except Exception:
                        pass
            _log(f"[巴西仓] 已按配置清理速卖通 Cookie（{deleted} 条）")
        except Exception as e:
            _log(f"[巴西仓] 清理 Cookie 失败（非致命）: {e}")
    else:
        _log("[巴西仓] 已跳过 Cookie 清理，避免账号退出登录")

    try:
        page.get(
            BRAZIL_SETUP_URL,
            timeout=_page_load_timeout(),
            retry=_nav_retry_times(),
            interval=_nav_retry_interval(),
        )
        _bring_page_to_front(page, "[巴西仓]")
        _log(f"[巴西仓] 已在接管的 Chrome 中打开: {BRAZIL_SETUP_URL}")
        _log("[巴西仓] 如未登录，请先在该页面点击 Sign in / 登录并完成登录。")
    except Exception:
        _log("[巴西仓] 打开巴西站登录/地区确认页失败，请确认 Chrome 9222 接管窗口仍在运行。")


def check_link_blocked_brazil(page, sku_id):
    """
    检测巴西仓单条链接是否被屏蔽（需先调用 setup_brazil_once）。
    返回: "BLOCKED" / "OK" / "CAPTCHA" / "ERROR"
    """
    target_url = f"https://pt.aliexpress.com/item/{sku_id}.html?gatewayAdapt=glo2bra"
    _log(f"\n>>>> [巴西仓] 正在检测: {target_url}")

    if _brazil_detached_detect_enabled():
        return _check_link_blocked_brazil_detached(page, target_url)

    try:
        if _brazil_two_stage_detect_enabled():
            warmup_wait = _brazil_warmup_wait()
            _log(f"[巴西仓] 第一段预热打开，用于写入巴西地区适配状态，等待 {warmup_wait}s...")
            page.get(
                target_url,
                timeout=_page_load_timeout(),
                retry=_nav_retry_times(),
                interval=_nav_retry_interval(),
            )
            if warmup_wait:
                time.sleep(warmup_wait)
            if _has_captcha(page, "[巴西仓预热]"):
                return "CAPTCHA"
            _log("[巴西仓] 第二段正式打开同一链接，开始检测页面状态...")

        page.get(
            target_url,
            timeout=_page_load_timeout(),
            retry=_nav_retry_times(),
            interval=_nav_retry_interval(),
        )
    except Exception as e:
        _log(f"[巴西仓] 商品页加载失败: {e}")
        return "ERROR"

    if _has_captcha(page, "[巴西仓]"):
        return "CAPTCHA"

    # 先判断 OK（商品页独有元素），正常页面 0.1s 返回，不会误触推荐区的屏蔽文字
    OK_SELS = [
        'xpath://button[contains(text(), "Adicionar ao carrinho")]',
        'xpath://button[contains(text(), "Comprar agora")]',
        'xpath://button[contains(text(), "Add to Cart")]',
        'xpath://button[contains(text(), "Buy Now")]',
        '.product-price-value',
        '.price--currentPriceText--',
        'css:div[class*="Price"]',
        'css:h1[class*="title"]',
        'css:div[class*="product-main"]',
    ]
    # BLOCKED 只匹配标题级别元素，避免推荐区误命中
    BLOCKED_SELS = [
        'xpath://h1[contains(text(), "Esta página não existe")]',
        'xpath://h1[contains(text(), "página não encontrada")]',
        'xpath://h2[contains(text(), "não existe")]',
        'xpath://*[contains(text(), "Sorry, the page you requested")]',
        'xpath://*[contains(text(), "page you requested can not")]',
        'xpath://*[contains(text(), "can not be found")]',
        'xpath://h1[contains(text(), "Sorry")]',
        'xpath://h2[contains(text(), "Sorry")]',
        'xpath://h1[contains(text(), "Такой страницы нет")]',
    ]

    return _poll_result(
        page,
        BLOCKED_SELS,
        OK_SELS,
        ok_first=True,
        max_wait=_brazil_poll_max_wait(),
        blocked_grace=_brazil_404_confirm_wait(),
        ok_stable_wait=_brazil_ok_stable_wait(),
    )


# ─────────────────────────────────────────────
#  公用轮询逻辑
# ─────────────────────────────────────────────

def _poll_result(
    page,
    blocked_sels,
    ok_sels,
    max_wait=8.0,
    ok_first=False,
    blocked_grace=0.0,
    ok_stable_wait=0.0,
    rate_limit_checker=None,
):
    """
    在 max_wait 秒内轮询页面，匹配屏蔽/正常特征选择器，返回结果。
    ok_first=True：先扫 OK（适合巴西仓，正常页面快速返回）
    ok_first=False：先扫 BLOCKED（默认，适合俄仓）
    """
    start = time.time()
    last_full_captcha_scan = 0
    poll_interval = _poll_interval()
    full_captcha_scan_interval = _full_captcha_scan_interval()

    def _match(selectors):
        for _sel in selectors:
            try:
                if page.ele(_sel, timeout=0):
                    return _sel
            except Exception:
                pass
        return None

    def _confirm_ok(sel, started_at):
        if ok_stable_wait <= 0:
            _log(f"[Parser] OK  耗时 {round(time.time()-started_at,1)}s  命中: {sel}")
            return "OK"

        _log(f"[Parser] OK 初步命中，等待 {ok_stable_wait}s 确认页面不回跳: {sel}")
        time.sleep(ok_stable_wait)
        if _has_captcha(page):
            return "CAPTCHA"

        blocked_sel = _match(blocked_sels)
        if blocked_sel:
            _log(f"[Parser] OK 后页面回跳为 BLOCKED，命中: {blocked_sel}")
            return "BLOCKED"

        ok_sel = _match(ok_sels)
        if ok_sel:
            _log(f"[Parser] OK 稳定确认  耗时 {round(time.time()-started_at,1)}s  命中: {ok_sel}")
            return "OK"

        _log("[Parser] OK 初步命中后页面又变为空/未稳定，继续轮询...")
        return None

    while time.time() - start < max_wait:
        now = time.time()
        elapsed = now - start
        full_captcha_scan = now - last_full_captcha_scan >= full_captcha_scan_interval
        if full_captcha_scan:
            last_full_captcha_scan = now
        if _has_captcha(page, full_scan=full_captcha_scan):
            return "CAPTCHA"
        if rate_limit_checker:
            rate_limit_reason = rate_limit_checker(page)
            if rate_limit_reason:
                _log(f"[Parser] RATE_LIMIT  命中: {rate_limit_reason}")
                return "RATE_LIMIT"

        first_sels, first_result, second_sels, second_result = (
            (ok_sels, "OK", blocked_sels, "BLOCKED") if ok_first
            else (blocked_sels, "BLOCKED", ok_sels, "OK")
        )
        if first_result != "BLOCKED" or elapsed >= blocked_grace:
            sel = _match(first_sels)
            if sel:
                if first_result == "OK":
                    confirmed = _confirm_ok(sel, start)
                    if confirmed:
                        return confirmed
                else:
                    _log(f"[Parser] {first_result} ✓  耗时 {round(time.time()-start,1)}s  命中: {sel}")
                    return first_result
        if second_result != "BLOCKED" or elapsed >= blocked_grace:
            sel = _match(second_sels)
            if sel:
                if second_result == "OK":
                    confirmed = _confirm_ok(sel, start)
                    if confirmed:
                        return confirmed
                else:
                    _log(f"[Parser] {second_result}  耗时 {round(time.time()-start,1)}s  命中: {sel}")
                    return second_result
        time.sleep(poll_interval)

    # 超时兜底：读页面标题
    try:
        title = page.title or ""
        _log(f"[Parser] 轮询超时，页面标题: '{title}'")
        title_lower = title.lower()
        if any(k in title_lower for k in [
            "não existe",
            "não encontrada",
            "страница товара не существует",
            "такой страницы нет",
            "страницы нет",
            "not found",
            "404",
            "sorry",
        ]):
            return "BLOCKED"
        if len(title) > 30 and 'AliExpress' in title:
            return "OK"
    except Exception:
        pass

    return "ERROR"









