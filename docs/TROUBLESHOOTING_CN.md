# 排障指南

## 无法连接 Chrome

确认 Chrome 是通过以下命令启动的：

`powershell
chrome.exe --remote-debugging-port=9222 --user-data-dir="D:\chrome_data"
`

普通双击打开的 Chrome 无法被接管。

## Excel 保存失败

请关闭正在被 Excel 打开的目标文件。Excel 会锁文件，导致 openpyxl 保存失败。

## 页面结果异常

平台页面结构可能变化。请手动打开同一链接，查看当前页面是否还有源码中的选择器特征，然后维护 src/parser.py。

## 验证码频繁出现

降低运行频率，调大 .env 中的休眠时间，减少单次批量处理行数。这个项目适合受控运营辅助，不适合高频无人值守。

## 输出文件找不到

GUI 默认会在输入 Excel 同级目录生成带后缀的新文件。请检查拖入文件所在目录。
