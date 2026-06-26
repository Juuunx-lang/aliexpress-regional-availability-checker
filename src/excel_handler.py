# -*- coding: utf-8 -*-
import os
from openpyxl import load_workbook


class ExcelHandler:
    def __init__(self, file_path):
        """
        初始化表格处理工具。
        表格格式约定：
          A 列：sku（商品 ID，用于构造链接）
          B 列：型号（仅用于展示，不参与检测）
          C 列：是否屏蔽（写入检测结果：是 / 否 / 验证码 / 错误）
        """
        self.file_path = file_path
        if not os.path.exists(file_path):
            raise FileNotFoundError(f"找不到指定的 Excel 数据文件：{file_path}\n请确保文件已存在。")

        print(f"[ExcelHandler] 正在加载表格文件: {file_path}")
        self.workbook = load_workbook(file_path)
        self.sheet = self.workbook.active

    def get_sheet_names(self):
        """获取所有工作表名称（代表不同店铺）"""
        return self.workbook.sheetnames

    def set_sheet(self, sheet_name):
        """切换到指定工作表"""
        self.sheet = self.workbook[sheet_name]

    def get_max_row(self):
        """返回当前工作表有效行数"""
        return self.sheet.max_row

    def get_row_data(self, row):
        """
        读取指定行数据。
        :return: (sku_id, model_name)
            sku_id     - A 列商品 ID，用于构造速卖通链接
            model_name - B 列型号，仅用于日志展示
        """
        sku_id = self.sheet[f'A{row}'].value
        model_name = self.sheet[f'B{row}'].value
        return sku_id, model_name

    def update_result(self, row, result):
        """
        将检测结果写入 C 列。
        :param row: 行号
        :param result: 写入内容
            "是"     - 链接已被屏蔽
            "否"     - 链接正常可访问
            "验证码" - 触发验证码，无法判断
            "错误"   - 超时或页面异常
        """
        self.sheet[f'C{row}'] = result

    def save(self, output_path=None):
        """将数据持久化保存到磁盘"""
        save_path = output_path if output_path else self.file_path
        self.workbook.save(save_path)
        print(f"[ExcelHandler] 已安全保存至: {save_path}")
