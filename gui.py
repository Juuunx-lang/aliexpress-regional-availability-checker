# -*- coding: utf-8 -*-
import sys
import os
import random
import time
import traceback


# === 全局崩溃捕获 ===
def global_exception_handler(exctype, value, tb):
    error_msg = "".join(traceback.format_exception(exctype, value, tb))
    try:
        base_dir = os.path.dirname(sys.executable) if getattr(sys, 'frozen', False) \
                   else os.path.dirname(os.path.abspath(__file__))
        with open(os.path.join(base_dir, "crash_log.txt"), "w", encoding="utf-8") as f:
            f.write("=== 速卖通链接屏蔽检测 崩溃日志 ===\n\n")
            f.write(error_msg)
        import ctypes
        ctypes.windll.user32.MessageBoxW(
            0,
            f"程序启动失败！\n错误日志已保存为 crash_log.txt。\n\n报错：{str(value)[:100]}",
            "启动崩溃", 0x10,
        )
    except Exception:
        pass

sys.excepthook = global_exception_handler
# ====================

try:
    from PyQt5.QtWidgets import (
        QApplication, QWidget, QVBoxLayout, QHBoxLayout,
        QPushButton, QLabel, QTextEdit, QMessageBox,
    )
    from PyQt5.QtCore import Qt, QThread, pyqtSignal
    from PyQt5.QtGui import QIcon, QPixmap, QPainter, QColor, QFont, QLinearGradient
except ImportError as e:
    raise ImportError(f"缺少 PyQt5，请安装：pip install PyQt5 ({e})")

from src.browser_core import create_browser
from src.excel_handler import ExcelHandler
from src.parser import (
    brazil_api_detect_enabled,
    check_link_blocked,
    check_link_blocked_brazil,
    check_link_blocked_brazil_api,
    setup_brazil_once,
    set_brazil_api_cookie_from_page,
    set_brazil_api_cookie_from_env,
    set_brazil_api_cookie_from_profile,
    set_log_callback,
)

WAREHOUSE_RU = "俄仓"
WAREHOUSE_BR = "巴西仓"


def env_float(name, default):
    try:
        return float(os.environ.get(name, default))
    except (TypeError, ValueError):
        return float(default)


def env_int(name, default):
    try:
        return int(os.environ.get(name, default))
    except (TypeError, ValueError):
        return int(default)


def random_wait(min_seconds, max_seconds):
    min_seconds = max(float(min_seconds), 0.0)
    max_seconds = max(float(max_seconds), min_seconds)
    if max_seconds <= 0:
        return 0.0
    wait = random.uniform(min_seconds, max_seconds)
    time.sleep(wait)
    return wait


def safe_disconnect_browser(browser):
    """Detach DrissionPage from Chrome without killing Chrome's remote debugging session."""
    if not browser:
        return
    try:
        browser.disconnect()
    except Exception:
        pass


# ─────────────────────────────────────────────
#  批量检测后台线程
# ─────────────────────────────────────────────
class BatchWorker(QThread):
    log_signal = pyqtSignal(str)
    brazil_setup_signal = pyqtSignal()
    captcha_signal = pyqtSignal(str)
    user_validate_signal = pyqtSignal(str)
    network_error_signal = pyqtSignal(str)
    finish_signal = pyqtSignal(str)
    error_signal = pyqtSignal(str)

    def __init__(self, input_file, warehouse=WAREHOUSE_RU):
        super().__init__()
        self.input_file = input_file
        self.warehouse = warehouse
        base, ext = os.path.splitext(input_file)
        self.output_file = f"{base}_检测结果{ext}"
        self.is_brazil_paused = False
        self.brazil_confirmed = False
        self.is_captcha_paused = False
        self.is_user_validate_paused = False
        self.is_network_error_paused = False
        self.shared_brazil_cookie = False
        self.env_path = None

    def _wait_for_manual_captcha(self, item_label):
        self.is_captcha_paused = True
        self.captcha_signal.emit(item_label)
        while self.is_captcha_paused:
            time.sleep(0.2)

    def _wait_for_user_validate(self, item_label):
        self.is_user_validate_paused = True
        self.user_validate_signal.emit(item_label)
        while self.is_user_validate_paused:
            time.sleep(0.2)

    def _wait_for_network_error(self, item_label):
        self.is_network_error_paused = True
        self.network_error_signal.emit(item_label)
        while self.is_network_error_paused:
            time.sleep(0.2)

    def _capture_brazil_api_cookie(self, fallback_attach=True):
        self.log_signal.emit("🍪 正在从 Chrome 用户目录读取巴西站 Cookie...")
        cookie_ready = set_brazil_api_cookie_from_profile()
        if not cookie_ready and fallback_attach:
            self.log_signal.emit("⚠️ 用户目录 Cookie 读取失败，按配置短暂重新接管 Chrome 兜底读取...")
            tmp_browser = create_browser(use_takeover=True)
            cookie_ready = set_brazil_api_cookie_from_page(tmp_browser)
            safe_disconnect_browser(tmp_browser)
        if not cookie_ready:
            self.error_signal.emit(
                "未能读取巴西站 Cookie。\n\n"
                "请确认 Chrome 是用 .env 中的 CHROME_USER_DATA_DIR 启动的，"
                "例如：chrome.exe --remote-debugging-port=9222 --user-data-dir=\"D:\\chrome_data\""
            )
        return cookie_ready

    def _reload_shared_brazil_cookie(self):
        if self.env_path:
            try:
                from dotenv import load_dotenv
                load_dotenv(self.env_path, override=True)
            except Exception as e:
                self.log_signal.emit(f"⚠️ 重新加载 .env 失败，将继续使用当前环境变量: {e}")
        cookie_ready = set_brazil_api_cookie_from_env()
        if cookie_ready:
            self.log_signal.emit("🍪 已重新加载共享 BRAZIL_COOKIE，不接管本机 Chrome。")
        return cookie_ready

    def run(self):
        try:
            from dotenv import load_dotenv
            if getattr(sys, 'frozen', False):
                base_dir = sys._MEIPASS
                target_env = os.path.join(os.path.dirname(sys.executable), '.env')
            else:
                base_dir = os.path.dirname(os.path.abspath(__file__))
                target_env = os.path.join(base_dir, '.env')
            self.env_path = target_env
            load_dotenv(target_env)
            if not os.environ.get("NORMAL_SLEEP") and getattr(sys, 'frozen', False):
                load_dotenv(os.path.join(base_dir, '.env'))

            NORMAL_SLEEP = int(os.environ.get("NORMAL_SLEEP", 0))
            russia_sleep_min = env_float("RUSSIA_RANDOM_SLEEP_MIN", 1.2)
            russia_sleep_max = env_float("RUSSIA_RANDOM_SLEEP_MAX", 2.8)
            russia_batch_size = max(env_int("RUSSIA_BATCH_SIZE", 30), 0)
            russia_batch_rest_min = max(env_float("RUSSIA_BATCH_REST_MIN", 15), 0)
            russia_batch_rest_max = max(env_float("RUSSIA_BATCH_REST_MAX", 35), russia_batch_rest_min)
            russia_rate_limit_retries = env_int("RUSSIA_RATE_LIMIT_RETRIES", -1)
            russia_rate_limit_wait = max(env_float("RUSSIA_RATE_LIMIT_WAIT", 310), 0)
            russia_rate_limit_jitter = max(env_float("RUSSIA_RATE_LIMIT_JITTER", 20), 0)
            use_brazil_api = self.warehouse == WAREHOUSE_BR and brazil_api_detect_enabled()
            brazil_cookie_fallback_attach = os.environ.get("BRAZIL_COOKIE_FALLBACK_ATTACH", "1").strip().lower() not in (
                "0", "false", "no", "off"
            )
            stop_on_user_validate = os.environ.get("BRAZIL_STOP_ON_USER_VALIDATE", "1").strip().lower() not in (
                "0", "false", "no", "off"
            )
            try:
                user_validate_max_resume = int(os.environ.get("BRAZIL_USER_VALIDATE_MAX_RESUME", "1"))
            except ValueError:
                user_validate_max_resume = 1
            try:
                net_error_max_resume = int(os.environ.get("BRAZIL_NET_ERROR_MAX_RESUME", "2"))
            except ValueError:
                net_error_max_resume = 2

            # 把 parser 的内部日志接入 GUI
            set_log_callback(self.log_signal.emit)

            self.log_signal.emit(f"⚙️ 条目间隔 {NORMAL_SLEEP}s")
            if self.warehouse == WAREHOUSE_RU and russia_sleep_max > 0:
                self.log_signal.emit(f"🇷🇺 俄仓随机间隔 {russia_sleep_min:.1f}-{russia_sleep_max:.1f}s")
                if russia_batch_size > 0 and russia_batch_rest_max > 0:
                    self.log_signal.emit(
                        f"🇷🇺 俄仓每 {russia_batch_size} 条主动休息 {russia_batch_rest_min:.0f}-{russia_batch_rest_max:.0f}s"
                    )
            self.log_signal.emit(f"🌍 检测仓库: {self.warehouse}")
            shared_brazil_cookie = False
            browser = None

            if self.warehouse == WAREHOUSE_BR and use_brazil_api:
                shared_brazil_cookie = set_brazil_api_cookie_from_env()
                self.shared_brazil_cookie = shared_brazil_cookie
                if shared_brazil_cookie:
                    self.log_signal.emit("🍪 已启用共享 BRAZIL_COOKIE，跳过 Chrome 登录/地区确认，直接使用巴西 PDP 接口检测。")

            if not shared_brazil_cookie:
                self.log_signal.emit("🚀 正在连接本地 Chrome 浏览器...")
                browser = create_browser(use_takeover=True)
                self.log_signal.emit("🔌 成功接管浏览器！")

            if self.warehouse == WAREHOUSE_BR:
                if shared_brazil_cookie:
                    self.log_signal.emit("✅ 共享 Cookie 已就绪，开始批量检测...")
                else:
                    self.log_signal.emit("🇧🇷 巴西仓初始化：清理旧地区 Cookie，并打开巴西站登录/地区确认页...")
                    setup_brazil_once(browser)
                    if use_brazil_api:
                        try:
                            safe_disconnect_browser(browser)
                            self.log_signal.emit("🔓 已彻底断开浏览器接管；请在普通 Chrome 状态下登录/切换地区。")
                        except Exception as e:
                            self.log_signal.emit(f"⚠️ 临时断开浏览器接管失败，将继续保持接管状态: {e}")
                    else:
                        self.log_signal.emit("⚠️ 当前已关闭巴西接口检测，将使用旧的浏览器页面检测方式。")
                    self.log_signal.emit("⏸️ 请在 Chrome 中完成登录，并确认 Ship to 为 Brazil，完成后点击确认...")
                    self.is_brazil_paused = True
                    self.brazil_setup_signal.emit()
                    while self.is_brazil_paused:
                        time.sleep(1)
                    if not self.brazil_confirmed:
                        self.log_signal.emit("❌ 已取消，任务终止。")
                        return
                    if use_brazil_api:
                        if not self._capture_brazil_api_cookie(brazil_cookie_fallback_attach):
                            return
                        self.log_signal.emit("🧭 巴西仓将使用后台 PDP 接口检测，不再接管浏览器打开商品页。")
                    self.log_signal.emit("✅ 巴西地区已确认，开始批量检测...")
            else:
                self.log_signal.emit("🚀 开始批量检测...")

            try:
                excel_tool = ExcelHandler(self.input_file)
            except TypeError as e:
                if 'openpyxl.styles.fills.Fill' in str(e):
                    self.error_signal.emit(
                        "表格含有无法识别的【幽灵背景色】导致加载失败。\n\n"
                        "解决：打开表格 -> 全选 -> 复制 -> 新建空白 Excel -> 粘贴为值 -> 保存后重新拖入。"
                    )
                    return
                raise

            sheet_names = excel_tool.get_sheet_names()
            self.log_signal.emit(f"✅ 成功加载表格，共 {len(sheet_names)} 个工作表。")

            handled_count = 0
            blocked_count = 0
            ok_count = 0

            for sheet_name in sheet_names:
                excel_tool.set_sheet(sheet_name)
                total_rows = excel_tool.get_max_row()
                self.log_signal.emit(f"\n{'='*40}")
                self.log_signal.emit(f"📋 工作表：【{sheet_name}】  共 {total_rows - 1} 条数据")

                for idx in range(2, total_rows + 1):
                    sku_id, model_name = excel_tool.get_row_data(idx)
                    if not sku_id or str(sku_id).strip() == "":
                        continue

                    _sku   = str(sku_id).strip()
                    _model = str(model_name).strip() if model_name else ""
                    link   = (f"https://pt.aliexpress.com/item/{_sku}.html?gatewayAdapt=glo2bra"
                              if self.warehouse == WAREHOUSE_BR
                              else f"https://aliexpress.ru/item/{_sku}.html?gatewayAdapt=glo2rus")

                    self.log_signal.emit(f"⏳ [{idx}/{total_rows}] 检测: {_model or _sku}")

                    result_written = False
                    user_validate_resume_count = 0
                    net_error_resume_count = 0
                    rate_limit_retry_count = 0

                    while not result_written:
                        if self.warehouse == WAREHOUSE_BR:
                            status = (check_link_blocked_brazil_api(_sku)
                                      if use_brazil_api
                                      else check_link_blocked_brazil(browser, _sku))
                        else:
                            status = check_link_blocked(browser, link)

                        if status == "CAPTCHA":
                            item_label = _model or _sku
                            self.log_signal.emit("  ⚠️ 触发验证码，已暂停等待人工处理...")
                            self._wait_for_manual_captcha(item_label)
                            self.log_signal.emit("  ↻ 已确认验证码处理，重试当前链接...")
                            continue

                        if status == "RATE_LIMIT" and self.warehouse == WAREHOUSE_RU:
                            item_label = _model or _sku
                            rate_limit_retry_count += 1
                            if russia_rate_limit_retries >= 0 and rate_limit_retry_count > russia_rate_limit_retries:
                                excel_tool.save(self.output_file)
                                self.log_signal.emit(
                                    "  ⚠️ 俄仓自动化限流仍未恢复，继续冷却后重试当前链接；当前结果不会写入 Excel。"
                                )
                                rate_limit_retry_count = 0
                            wait = russia_rate_limit_wait
                            if russia_rate_limit_jitter:
                                wait += random.uniform(0, russia_rate_limit_jitter)
                            excel_tool.save(self.output_file)
                            self.log_signal.emit(
                                f"  ⏳ 俄仓触发自动化限流，已保存进度，自动冷却 {wait:.0f}s 后重试当前链接..."
                            )
                            time.sleep(wait)
                            continue

                        if status == "USER_VALIDATE" and stop_on_user_validate:
                            item_label = _model or _sku
                            user_validate_resume_count += 1
                            self.log_signal.emit("  ⚠️ 巴西接口触发 mtop 风控，已暂停；当前结果不会写入 Excel。")
                            excel_tool.save(self.output_file)
                            if user_validate_max_resume >= 0 and user_validate_resume_count > user_validate_max_resume:
                                self.error_signal.emit(
                                    "巴西接口连续触发 mtop 风控，已达到恢复次数上限。\n\n"
                                    f"当前商品未写入结果：{item_label}\n"
                                    f"已保存进度到：{self.output_file}\n\n"
                                    "可以稍后更换账号/Cookie、降低频率或调整代理后重新运行。"
                                )
                                return
                            self._wait_for_user_validate(item_label)
                            if use_brazil_api:
                                if shared_brazil_cookie:
                                    if not self._reload_shared_brazil_cookie():
                                        self.error_signal.emit(
                                            "共享 Cookie 重新读取失败。\n\n"
                                            "请确认 exe 同目录 .env 中 BRAZIL_COOKIE 非空，"
                                            "并且整行 Cookie 没有换行或被截断。"
                                        )
                                        return
                                elif not self._capture_brazil_api_cookie(brazil_cookie_fallback_attach):
                                    return
                            self.log_signal.emit("  ↻ 已重新读取 Cookie，重试当前商品...")
                            continue

                        if status == "NET_ERROR" and use_brazil_api:
                            item_label = _model or _sku
                            net_error_resume_count += 1
                            self.log_signal.emit("  ⚠️ 巴西接口网络/代理请求失败，已暂停；当前结果不会写入 Excel。")
                            excel_tool.save(self.output_file)
                            if net_error_max_resume >= 0 and net_error_resume_count > net_error_max_resume:
                                self.error_signal.emit(
                                    "巴西接口连续网络/代理请求失败，已达到恢复次数上限。\n\n"
                                    f"当前商品未写入结果：{item_label}\n"
                                    f"已保存进度到：{self.output_file}\n\n"
                                    "请检查 VPN、青果余额/授权白名单、代理可用性后重新运行。"
                                )
                                return
                            self._wait_for_network_error(item_label)
                            self.log_signal.emit("  ↻ 已确认网络/代理处理，重试当前商品...")
                            continue

                        if status == "BLOCKED":
                            excel_tool.update_result(idx, "是")
                            self.log_signal.emit(f"  ✗ 已屏蔽  [{_model}]")
                            blocked_count += 1
                        elif status == "OK":
                            excel_tool.update_result(idx, "否")
                            self.log_signal.emit(f"  ✓ 正常访问 [{_model}]")
                            ok_count += 1
                        else:
                            excel_tool.update_result(idx, "错误")
                            self.log_signal.emit(f"  ? 检测失败 [{_model}]")
                        result_written = True

                    handled_count += 1
                    if NORMAL_SLEEP > 0:
                        time.sleep(NORMAL_SLEEP)
                    if self.warehouse == WAREHOUSE_RU:
                        random_wait(russia_sleep_min, russia_sleep_max)
                        if (
                            russia_batch_size > 0
                            and handled_count % russia_batch_size == 0
                            and idx < total_rows
                        ):
                            wait = random.uniform(russia_batch_rest_min, russia_batch_rest_max)
                            self.log_signal.emit(
                                f"  ⏳ 俄仓已连续检测 {handled_count} 条，主动休息 {wait:.0f}s 降低限流概率..."
                            )
                            time.sleep(wait)

                # 每个工作表完成后保存一次
                excel_tool.save(self.output_file)
                self.log_signal.emit(f"💾 【{sheet_name}】已存盘")

            self.log_signal.emit(f"\n🎉 全部完成！共检测 {handled_count} 条：屏蔽 {blocked_count} 条，正常 {ok_count} 条")
            self.finish_signal.emit(self.output_file)

        except Exception as e:
            traceback.print_exc()
            self.error_signal.emit(str(e))


# ─────────────────────────────────────────────
#  主窗口
# ─────────────────────────────────────────────
class AppWindow(QWidget):
    def __init__(self):
        super().__init__()
        self.setAcceptDrops(True)
        self.worker = None
        self._warehouse = WAREHOUSE_RU
        self._dialogs = []  # 非模态弹窗引用，防止被垃圾回收
        self._init_ui()

    def _init_ui(self):
        self.setWindowTitle("速卖通链接屏蔽检测 v2.0")
        self.resize(700, 540)
        self.setMinimumSize(600, 440)
        self.setWindowIcon(self._make_icon())
        self.setStyleSheet("AppWindow { background-color: #f7f9fc; }")

        root = QVBoxLayout()
        root.setContentsMargins(25, 20, 25, 20)
        root.setSpacing(14)

        # ── 仓库切换按钮组 ──
        wh_row = QHBoxLayout()
        wh_row.setSpacing(0)

        self.btn_ru = QPushButton("俄仓  (aliexpress.ru)")
        self.btn_br = QPushButton("巴西仓  (pt.aliexpress.com)")
        for btn in (self.btn_ru, self.btn_br):
            btn.setCheckable(True)
            btn.setFixedHeight(38)
            btn.setFont(QFont("Microsoft YaHei", 12, QFont.Bold))
            btn.setCursor(Qt.PointingHandCursor)

        self.btn_ru.setChecked(True)
        self._apply_wh_style()

        self.btn_ru.clicked.connect(lambda: self._switch_warehouse(WAREHOUSE_RU))
        self.btn_br.clicked.connect(lambda: self._switch_warehouse(WAREHOUSE_BR))

        wh_row.addWidget(self.btn_ru)
        wh_row.addWidget(self.btn_br)
        wh_row.addStretch()
        root.addLayout(wh_row)

        # ── 拖拽区 ──
        self.drop_label = QLabel("📥 将 Excel 表格文件拖入此处开始批量检测\n\n格式要求：A列=SKU商品ID  B列=型号  C列=结果（自动填写）")
        self.drop_label.setAlignment(Qt.AlignCenter)
        self.drop_label.setStyleSheet(self._drop_style_idle())
        root.addWidget(self.drop_label, stretch=2)

        # ── 日志区 ──
        log_title = QLabel("🖥️ 运行日志：")
        log_title.setStyleSheet('font-family:"Microsoft YaHei"; font-size:13px; font-weight:bold; color:#37474f;')
        root.addWidget(log_title)

        self.log_box = QTextEdit()
        self.log_box.setReadOnly(True)
        self.log_box.setStyleSheet("""
            QTextEdit {
                background:#1e1e1e; color:#4db6ac;
                font-family:"Consolas","Courier New"; font-size:13px;
                border-radius:10px; padding:12px; border:1px solid #cfd8dc;
            }
            QScrollBar:vertical { border:none; background:#2d2d30; width:10px; border-radius:5px; }
            QScrollBar::handle:vertical { background:#555; min-height:20px; border-radius:5px; }
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { border:none; background:none; }
        """)
        self.log_box.append("欢迎使用速卖通链接屏蔽检测工具 v2.0")
        self.log_box.append("支持多 Sheet 的 Excel 批量检测，结果自动写回 C 列。")
        root.addWidget(self.log_box, stretch=3)

        self.setLayout(root)

    # ── 仓库切换 ──
    def _switch_warehouse(self, warehouse):
        self._warehouse = warehouse
        self.btn_ru.setChecked(warehouse == WAREHOUSE_RU)
        self.btn_br.setChecked(warehouse == WAREHOUSE_BR)
        self._apply_wh_style()

    def _apply_wh_style(self):
        active   = "background:#e53935; color:white; border:2px solid #e53935; border-radius:6px 0 0 6px;"
        inactive = "background:#eceff1; color:#546e7a; border:2px solid #cfd8dc; border-radius:6px 0 0 6px;"
        active_r = active.replace("6px 0 0 6px", "0 6px 6px 0")
        inactive_r = inactive.replace("6px 0 0 6px", "0 6px 6px 0")

        base = "QPushButton { padding:0 18px; font-family:'Microsoft YaHei'; font-size:13px; font-weight:bold; %s }"

        if self._warehouse == WAREHOUSE_RU:
            self.btn_ru.setStyleSheet(base % active)
            self.btn_br.setStyleSheet(base % inactive_r)
        else:
            self.btn_ru.setStyleSheet(base % inactive)
            self.btn_br.setStyleSheet(base % active_r)

    # ── 拖拽事件 ──
    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            urls = event.mimeData().urls()
            if urls and urls[0].toLocalFile().endswith(('.xlsx', '.xls')):
                event.accept()
                self.drop_label.setStyleSheet(
                    "QLabel { border:3px dashed #4CAF50; border-radius:15px; "
                    "font-size:18px; background:#e8f5e9; padding:40px; color:#2E7D32; "
                    "font-family:'Microsoft YaHei'; font-weight:bold; }"
                )
                self.drop_label.setText("👉 松开鼠标开始检测")
                return
        event.ignore()

    def dragLeaveEvent(self, event):
        self.drop_label.setStyleSheet(self._drop_style_idle())
        self.drop_label.setText("📥 将 Excel 表格文件拖入此处开始批量检测\n\n格式要求：A列=SKU商品ID  B列=型号  C列=结果（自动填写）")

    def dropEvent(self, event):
        self.drop_label.setStyleSheet(self._drop_style_idle())
        if self.worker and self.worker.isRunning():
            self._show_info("任务进行中", "当前有检测任务正在运行，请等待完成。", QMessageBox.Warning)
            return
        file_path = event.mimeData().urls()[0].toLocalFile()
        self.drop_label.setText(f"🤖 正在检测: {os.path.basename(file_path)}\n（运行时请勿关闭此窗口）")
        self.log_box.clear()
        self._start_batch(file_path)

    # ── 启动批量检测 ──
    def _start_batch(self, file_path):
        self.worker = BatchWorker(file_path, self._warehouse)
        self.worker.log_signal.connect(self._append_log)
        self.worker.brazil_setup_signal.connect(self._handle_brazil_setup)
        self.worker.captcha_signal.connect(self._handle_captcha)
        self.worker.user_validate_signal.connect(self._handle_user_validate)
        self.worker.network_error_signal.connect(self._handle_network_error)
        self.worker.finish_signal.connect(self._on_finish)
        self.worker.error_signal.connect(self._on_error)
        self.worker.start()

    # ── 信号处理 ──
    def _append_log(self, text):
        self.log_box.append(text)
        self.log_box.verticalScrollBar().setValue(self.log_box.verticalScrollBar().maximum())

    def _handle_brazil_setup(self):
        msg = QMessageBox(self)
        msg.setIcon(QMessageBox.Information)
        msg.setWindowTitle("巴西仓登录与地区初始化")
        self._make_minimizable(msg)
        msg.setText(
            "已在接管的 Chrome 中打开速卖通巴西站：\n"
            "https://pt.aliexpress.com/?gatewayAdapt=glo2bra\n\n"
            "如果没有看到网页，请先切换到任务栏中的 Chrome 窗口。\n\n"
            "请在 Chrome 浏览器中：\n"
            "1. 如果未登录，先点击页面上的 Sign in / 登录并完成登录\n"
            "2. 点击右上角语言 / 货币切换按钮\n"
            "3. 确认 Ship to 为 Brazil\n"
            "4. 点击 Save\n\n"
            "完成后点击【✅ 已完成登录和地区确认，开始检测】"
        )
        ok_btn = msg.addButton("✅ 已完成登录和地区确认，开始检测", QMessageBox.AcceptRole)
        msg.addButton("❌ 取消", QMessageBox.RejectRole)

        def on_clicked(_btn):
            if self.worker:
                if msg.clickedButton() == ok_btn:
                    self.worker.brazil_confirmed = True
                self.worker.is_brazil_paused = False
            self._close_dialog(msg)

        msg.buttonClicked.connect(on_clicked)
        self._dialogs.append(msg)
        msg.show()
        msg.raise_()

    def _handle_captcha(self, item_label):
        self.drop_label.setText("⚠️ 检测暂停：请先在 Chrome 里完成验证码")
        msg = QMessageBox(self)
        msg.setIcon(QMessageBox.Warning)
        msg.setWindowTitle("检测到验证码")
        self._make_minimizable(msg)
        msg.setText(
            f"当前条目触发了速卖通图片验证码：\n{item_label}\n\n"
            "请先在左侧 Chrome 浏览器中手动完成验证码并提交。\n"
            "完成后点击【已完成，重试当前链接】。"
        )
        msg.addButton("已完成，重试当前链接", QMessageBox.AcceptRole)

        def on_clicked(_btn):
            if self.worker:
                self.worker.is_captcha_paused = False
            self.drop_label.setText("🤖 正在检测中，请勿关闭此窗口")
            self._close_dialog(msg)

        msg.buttonClicked.connect(on_clicked)
        self._dialogs.append(msg)
        msg.show()
        msg.raise_()

    def _handle_user_validate(self, item_label):
        self.drop_label.setText("⚠️ 检测暂停：巴西接口触发 mtop 风控")
        msg = QMessageBox(self)
        msg.setIcon(QMessageBox.Warning)
        msg.setWindowTitle("巴西接口触发风控")
        self._make_minimizable(msg)
        msg.setText(
            f"当前条目触发了 AliExpress mtop 风控：\n{item_label}\n\n"
            "当前结果不会写入 Excel，程序已保存现有进度。\n\n"
            "如果使用共享 Cookie 分发版，请先更新 exe 同目录 .env 里的 BRAZIL_COOKIE；"
            "如果使用本机 Chrome 模式，再去 Chrome 中刷新巴西站并确认地区。\n\n"
            "处理完成后点击【重新读取 Cookie 并重试当前商品】。"
        )
        msg.addButton("重新读取 Cookie 并重试当前商品", QMessageBox.AcceptRole)

        def on_clicked(_btn):
            if self.worker:
                self.worker.is_user_validate_paused = False
            self.drop_label.setText("🤖 正在检测中，请勿关闭此窗口")
            self._close_dialog(msg)

        msg.buttonClicked.connect(on_clicked)
        self._dialogs.append(msg)
        msg.show()
        msg.raise_()

    def _handle_network_error(self, item_label):
        self.drop_label.setText("⚠️ 检测暂停：巴西接口网络/代理失败")
        msg = QMessageBox(self)
        msg.setIcon(QMessageBox.Warning)
        msg.setWindowTitle("巴西接口网络/代理失败")
        self._make_minimizable(msg)
        msg.setText(
            f"当前条目的巴西 PDP 接口请求失败：\n{item_label}\n\n"
            "当前结果不会写入 Excel，程序已保存现有进度。\n\n"
            "程序已经丢弃当前代理；请检查 VPN、青果代理余额/授权白名单，"
            "或等待代理池恢复后继续。\n\n"
            "处理完成后点击【重试当前商品】。"
        )
        msg.addButton("重试当前商品", QMessageBox.AcceptRole)

        def on_clicked(_btn):
            if self.worker:
                self.worker.is_network_error_paused = False
            self.drop_label.setText("🤖 正在检测中，请勿关闭此窗口")
            self._close_dialog(msg)

        msg.buttonClicked.connect(on_clicked)
        self._dialogs.append(msg)
        msg.show()
        msg.raise_()

    def _on_finish(self, out_path):
        self.drop_label.setText("✅ 检测完成！可继续拖入新的 Excel 文件")
        self._append_log(f"\n结果文件：{out_path}")
        self._show_info("检测完毕", f"批量检测已完成！\n\n结果文件：\n{out_path}", QMessageBox.Information)

    def _on_error(self, err_msg):
        self.drop_label.setText("❌ 发生异常，请查看底部日志")
        self._append_log(f"\n[错误] {err_msg}")
        self._show_info("运行出错", f"发生了意外错误：\n{err_msg}", QMessageBox.Critical)

    # ── 弹窗工具：非模态 + 可最小化 ──
    def _make_minimizable(self, msg):
        """把弹窗变成可最小化、非模态的独立窗口，不再卡住主流程。"""
        msg.setWindowModality(Qt.NonModal)
        msg.setWindowFlags(
            Qt.Window
            | Qt.WindowTitleHint
            | Qt.WindowMinimizeButtonHint
            | Qt.WindowCloseButtonHint
            | Qt.WindowSystemMenuHint
        )

    def _close_dialog(self, msg):
        msg.close()
        if msg in self._dialogs:
            self._dialogs.remove(msg)

    def _show_info(self, title, text, icon):
        msg = QMessageBox(self)
        msg.setIcon(icon)
        msg.setWindowTitle(title)
        self._make_minimizable(msg)
        msg.setText(text)
        msg.addButton("确定", QMessageBox.AcceptRole)
        msg.buttonClicked.connect(lambda _b: self._close_dialog(msg))
        self._dialogs.append(msg)
        msg.show()
        msg.raise_()

    # ── 工具 ──
    def _drop_style_idle(self):
        return (
            "QLabel { border:3px dashed #b0bec5; border-radius:15px; "
            "font-family:'Microsoft YaHei','Segoe UI'; font-size:17px; font-weight:bold; "
            "background:#f9f9f9; padding:40px; color:#546e7a; }"
            "QLabel:hover { background:#fce4e4; border:3px dashed #ef9a9a; color:#c62828; }"
        )

    def _make_icon(self):
        pixmap = QPixmap(256, 256)
        pixmap.fill(Qt.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.Antialiasing)
        g = QLinearGradient(0, 0, 256, 256)
        g.setColorAt(0.0, QColor("#e53935"))
        g.setColorAt(1.0, QColor("#b71c1c"))
        painter.setBrush(g)
        painter.setPen(Qt.NoPen)
        painter.drawEllipse(10, 10, 236, 236)
        pen = painter.pen()
        pen.setColor(QColor(255, 255, 255, 180))
        pen.setWidth(8)
        painter.setPen(pen)
        painter.setBrush(Qt.NoBrush)
        painter.drawEllipse(20, 20, 216, 216)
        painter.setPen(QColor(255, 255, 255))
        painter.setFont(QFont("Arial", 72, QFont.Bold))
        painter.drawText(pixmap.rect(), Qt.AlignCenter, "AE")
        painter.end()
        icon_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'app_icon.ico')
        if not os.path.exists(icon_path):
            pixmap.save(icon_path, "ICO")
        return QIcon(pixmap)


if __name__ == '__main__':
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps)
    app = QApplication(sys.argv)
    window = AppWindow()
    window.show()
    sys.exit(app.exec_())







