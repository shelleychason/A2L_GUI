# A2L Studio

Windows 桌面 A2L 编辑器，用于浏览与编辑观测量、合并多个模块描述文件，以及根据 ELF 或 MAP 预览和更新变量地址。

## 启动

下载或克隆完整仓库，双击 `A2LStudio.exe`。请将 `a2ltool.exe` 与主程序放在同一目录。文件修改先保存在工作副本中，点击“另存为”才会写入磁盘。

## 可用功能

- 按模块、对象类别、名称或注释查找变量。编辑属性，新增测量量或标量标定量，删除与撤销。
- 一次合并多个 A2L，选择保留双方、优先当前文件或优先合入文件。
- 连续浏览 ELF/MAP 符号表；支持列拖动、数值排序、Ctrl/Shift 多选和批量导入。
- 导入时从 ELF 的 DWARF 调试信息读取支持的变量类型和数组维度；缺少调试类型时可手动指定。
- 预览地址变化、导出 CSV，然后将确认的地址应用到工作副本。未匹配项保留原值。

MAP 格式和 A2L 对象编辑范围见[使用说明](使用说明.md)。

## 从源码运行

使用带 Tk 的 Python 3.11 或更新版本，在仓库根目录执行：

```powershell
python studio.py
```

也可传入一个 A2L 文件路径。界面入口是 `studio.py`，表格交互在 `grid.py`，文档编辑在 `model.py`，文件处理与符号读取在 `engine.py`，批量导入逻辑在 `symbol_import.py`。

项目使用 [a2ltool 3.4.2](https://github.com/DanielT/a2ltool) 和 [pyelftools 0.33](https://github.com/eliben/pyelftools)。前者以 Windows 命令行程序提供，后者的 Python 模块位于 `vendor/`。第三方许可说明见 [licenses](licenses/)。
