# A2L Studio

Windows 桌面 A2L 编辑器，用于浏览与编辑观测量、合并多个模块描述文件，以及根据 ELF 或 MAP 预览和更新变量地址。

## 启动

Windows x64 用户只需下载 [A2LStudio.exe](https://github.com/shelleychason/A2L_GUI/raw/refs/heads/main/A2LStudio.exe)，双击即可离线运行。程序内置 Python/Tk、符号解析库和 a2ltool 3.4.2，启动时由单文件运行时临时释放所需文件。仓库中的独立 `a2ltool.exe` 供源码运行和重新打包使用。编辑后点击“另存为”才会写入目标文件。

## 引擎更新与开源声明

启动后会在后台向 PyPI 检查同一主版本的稳定 Windows x64 引擎。新版 wheel 使用 PyPI 的 SHA-256 校验，包名、版本、许可证、命令参数及创建 A2L 的运行检查均通过后，存入当前用户的 `%LOCALAPPDATA%\A2LStudio\engines`，下次启动启用。断网、校验失败或更新失败时仍可使用当前引擎。“引擎与许可”可查看本次使用的版本、许可全文，关闭自动检查或手动检查。联网请求只涉及发行包元数据和下载，不上传工程文件。此机制只更新引擎，GUI 版本需单独更新。

本项目通过子进程调用 [Daniel Thaler 的 a2ltool](https://github.com/DanielT/a2ltool) 进行合并、一致性检查和 DWARF 辅助处理。内置的是未经修改的上游可执行文件。上游采用 **MIT OR Apache-2.0** 双许可；本项目按 **MIT** 选项分发，保留 **Copyright (c) 2021 Daniel Thaler**、[MIT 许可全文](licenses/LICENSE-MIT)及上游随附的 Apache 许可证。第三方声明也嵌入单文件程序，可以离线查看。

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

在安装了 PyInstaller 的 Windows Python 环境中运行 `python -m PyInstaller --noconfirm A2LStudio.spec` 可构建单文件程序。运行 `A2LStudio.exe --self-test` 可通过退出码核对 Tk、内置许可和引擎的严格检查功能。

项目使用 [a2ltool 3.4.2](https://github.com/DanielT/a2ltool) 和 [pyelftools 0.33](https://github.com/eliben/pyelftools)。前者以 Windows 命令行程序提供，后者的 Python 模块位于 `vendor/`。第三方许可说明见 [licenses](licenses/)。
