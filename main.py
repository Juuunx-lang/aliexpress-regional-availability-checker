# -*- coding: utf-8 -*-
import os
import sys
import time

from src.browser_core import create_browser
from src.excel_handler import ExcelHandler
from src.parser import check_link_blocked


def main(input_path=None, output_path=None):
    """
    速卖通链接屏蔽批量检测程序主入口。
    读取 Excel 中的商品 SKU ID，逐一访问速卖通商品页面，
    检测链接是否被屏蔽，并将结果（是/否）写回 C 列。
    """

    # --------- 1. 基础配置 ---------
    from dotenv import load_dotenv
    env_path = os.path.join(os.getcwd(), '.env')
    if not os.path.exists(env_path):
        env_path = os.path.join(os.path.dirname(__file__), '.env')
    load_dotenv(env_path)

    NORMAL_SLEEP = int(os.environ.get("NORMAL_SLEEP", 1))
    LONG_SLEEP = int(os.environ.get("LONG_SLEEP", 3))
    LONG_SLEEP_INTERVAL = int(os.environ.get("LONG_SLEEP_INTERVAL", 5))

    data_dir = os.path.join(os.path.dirname(__file__), 'data')
    input_file_path = input_path if input_path else os.path.join(data_dir, 'input.xlsx')
    output_file_path = output_path if output_path else os.path.join(data_dir, 'output_blocked.xlsx')

    if not os.path.exists(input_file_path):
        print(f"未找到输入文件: {input_file_path}")
        print("请准备好 Excel 表格（A列=SKU商品ID，B列=型号），再启动程序。")
        return

    # --------- 2. 初始化浏览器与表格 ---------
    browser = create_browser(use_takeover=True)
    excel_tool = ExcelHandler(input_file_path)
    sheet_names = excel_tool.get_sheet_names()
    print(f"\n>>>> 成功加载报表，共 {len(sheet_names)} 个工作表。")

    # --------- 3. 批量检测主循环 ---------
    handled_count = 0

    for sheet_name in sheet_names:
        excel_tool.set_sheet(sheet_name)
        total_rows = excel_tool.get_max_row()
        print(f"\n正在处理工作表: 【{sheet_name}】 共 {total_rows} 行")

        for idx in range(2, total_rows + 1):
            sku_id, model_name = excel_tool.get_row_data(idx)

            if not sku_id or str(sku_id).strip() == "":
                continue

            _sku = str(sku_id).strip()
            _model = str(model_name).strip() if model_name else ""
            link = f"https://aliexpress.ru/item/{_sku}.html?gatewayAdapt=glo2rus"

            print(f"\n----- [{sheet_name}] 行{idx}/{total_rows}  SKU:{_sku}  型号:{_model} -----")

            MAX_RETRIES = 3
            retry_count = 0
            result_written = False

            while retry_count < MAX_RETRIES and not result_written:
                status = check_link_blocked(browser, link)

                if status == "CAPTCHA":
                    print("触发验证码，请在 Chrome 中手动通过后按 [Enter] 继续...")
                    try:
                        import tkinter as tk
                        from tkinter import messagebox
                        root = tk.Tk()
                        root.withdraw()
                        root.attributes('-topmost', True)
                        messagebox.showwarning(
                            "验证码拦截",
                            "请在 Chrome 浏览器中手动完成验证码，\n完成后点击【确定】继续检测。"
                        )
                        root.destroy()
                    except Exception:
                        input("按 [Enter] 继续：")
                    retry_count += 1
                    continue

                if status == "BLOCKED":
                    excel_tool.update_result(idx, "是")
                    print(f"结果: 已屏蔽 → 写入「是」")
                elif status == "OK":
                    excel_tool.update_result(idx, "否")
                    print(f"结果: 正常访问 → 写入「否」")
                else:
                    excel_tool.update_result(idx, "错误")
                    print(f"结果: 检测失败 → 写入「错误」")

                result_written = True

            if not result_written:
                excel_tool.update_result(idx, "验证码")
                print(f"结果: 验证码未过 → 写入「验证码」")

            handled_count += 1

            # 防频率限制休眠
            if handled_count % LONG_SLEEP_INTERVAL == 0:
                excel_tool.save(output_file_path)
                print(f"\n已检测 {LONG_SLEEP_INTERVAL} 条，自动存盘，休眠 {LONG_SLEEP} 秒...")
                time.sleep(LONG_SLEEP)
            else:
                time.sleep(NORMAL_SLEEP)

    # --------- 5. 收尾保存 ---------
    excel_tool.save(output_file_path)
    print(f"\n全部检测完成！结果已保存至: {output_file_path}")


if __name__ == '__main__':
    main()
