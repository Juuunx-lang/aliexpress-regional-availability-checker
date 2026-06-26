import os
import requests
import time
from dotenv import load_dotenv

# 加载环境变量
load_dotenv()


def _bool_api_value(value):
    value = (value or "").strip().lower()
    if value in ("1", "true", "yes", "on"):
        return "true"
    if value in ("0", "false", "no", "off"):
        return "false"
    return value


class ProxyManager:
    def __init__(self):
        """
        初始化青果代理管理器。配置信息从 .env 文件读取，完全脱离外部项目独立运行。
        """
        self.enabled = os.getenv("QG_PROXY_ENABLED", "0") == "1"
        self.extract_url = os.getenv("QG_PROXY_EXTRACT_URL", "https://share.proxy.qg.net/get")
        self.key = os.getenv("QG_PROXY_KEY", "")
        self.pwd = os.getenv("QG_PROXY_PASSWORD", "")
        self.area = os.getenv("QG_PROXY_AREA", "").strip()
        self.area_ex = os.getenv("QG_PROXY_AREA_EX", "").strip()
        self.isp = os.getenv("QG_PROXY_ISP", "").strip()
        self.distinct = os.getenv("QG_PROXY_DISTINCT", "1").strip()
        self.last_fetch_at = 0
        try:
            min_interval = float(os.getenv("QG_PROXY_EXTRACT_MIN_INTERVAL", "1.2"))
        except ValueError:
            min_interval = 1.2
        self.min_interval_ms = max(min_interval, 0) * 1000  # 青果提取接口默认限制 60 次/分钟

    def get_proxy(self):
        """
        调用青果弹性提取 API，拉 1 条代理。
        返回值字符串: 'user:pwd@ip:port'，requests 会在外层补 http:// 使用。
        """
        if not self.enabled or not self.key:
            print("[ProxyManager] 青果代理未开启或未配置KEY，将使用本地直连。")
            return None

        print("[ProxyManager] 正在向青果网络 (QingGuo IP) 请求新 IP...")
        
        now = time.time() * 1000
        elapsed = now - self.last_fetch_at
        if elapsed < self.min_interval_ms:
            time.sleep((self.min_interval_ms - elapsed) / 1000.0)
            
        try:
            params = {
                "key": self.key,
                "num": 1,
            }
            if self.area:
                params["area"] = self.area
            if self.area_ex:
                params["area_ex"] = self.area_ex
            if self.isp and self.isp != "0":
                params["isp"] = self.isp
            if self.distinct:
                params["distinct"] = _bool_api_value(self.distinct)
            resp = requests.get(self.extract_url, params=params, timeout=10)
            resp.raise_for_status()
            resp_data = resp.json()
            self.last_fetch_at = time.time() * 1000
            
            if resp_data.get('code') != 'SUCCESS':
                print(f"[ProxyManager] 提取失败: {resp_data}")
                return None
                
            data_list = resp_data.get('data', [])
            if not data_list:
                print("[ProxyManager] 青果返回空数据")
                return None
                
            server = data_list[0].get('server')
            if not server:
                return None
                
            # DrissionPage 需要的带密码的代理格式为 ip:port，如果是 HTTP Auth，可以传 "user:pass@ip:port"
            # 浏览器会把它解析为 http 代理
            proxy_str = f"{self.key}:{self.pwd}@{server}"
            print(f"[ProxyManager] ✅ 成功提取到青果代理: {server}")
            return proxy_str
            
        except Exception as e:
            print(f"[ProxyManager] 获取代理网络错误: {e}")
            return None
