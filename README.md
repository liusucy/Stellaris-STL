# Stellaris-STL

简体中文 · [English](README.en.md)

**STL 1.0** 是一款非官方的《群星》桌面启动器。游戏更新后，如果你想知道哪些 MOD 可能过时、这一局启用了哪些 DLC，可以在启动前一起检查。遇到不熟悉的游戏机制，也能在同一个窗口里查攻略、看译文。

## 第一次运行

你需要自己安装《群星》才能开始游戏。STL 不包含游戏、DLC 或 MOD。以下步骤适用于 Windows 64 位，程序界面为简体中文。

**已经有 `STL.exe`**

如果拿到的是打包版，解压后双击 `STL.exe` 即可，无需另装 Python。

**从 GitHub 下载了源码**

用 **Code → Download ZIP** 下载并解压。源码包里没有 `STL.exe`。安装 64 位 Python 3.12（含 Windows Python 启动器）后，在能看到 `main.py` 的文件夹里打开 PowerShell，逐行运行下面的命令。首次安装依赖需要联网。

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py
```

以后可以双击 `run.bat`。如果首页显示「设置游戏目录」，进入「设置」点「自动检测」，或手动选择包含 `stellaris.exe` 的游戏安装文件夹。点「保存设置」，回到首页选择「启动游戏」。

## 1.0 版能做什么

| 想做的事 | 在 STL 里怎么做 |
| --- | --- |
| 开局前检查内容 | 查看游戏版本和已安装的 DLC，选择要启用的 DLC 与 MOD。可以直接启动游戏，也可以通过 Steam 启动。 |
| 找到可能有问题的 MOD | 按名称、作者或工坊 ID 搜索，筛选文件损坏、声明版本不符的项目。可以从 ZIP 安装本地 MOD，也能查看本机已有的工坊订阅。 |
| 看懂英文攻略 | 在「攻略查询」搜索 Stellaris Wiki，翻译结果和正文。在「发现」阅读网页、GitHub 项目简介和 README，随时切回原文。 |
| 针对攻略提问 | 配置 AI 后，打开一篇攻略，点「让 AI 解读」。提问时可带上攻略原文节选。 |
| 调整背景和文件位置 | 选择预设背景或导入本机图片，调节亮度。游戏数据、启动器数据、配置文件和日志可分别指定目录。 |

## 使用前请留意

- **MOD 提示只能帮助排查。** 版本不符不一定会导致冲突。按加载顺序排列列表只改变显示，不会调整游戏实际加载顺序。
- **部分功能依赖外部服务。** 在启动器里搜索创意工坊需要 Steam Web API Key。网页阅读器不执行网页脚本，动态内容可能缺失。自动翻译攻略和网页默认关闭，可在「设置 → 翻译」开启。
- **迁移前请先退出游戏并备份存档。** 游戏数据在保存设置时迁移，启动器数据在重启时迁移。新目录启用且校验通过后，已迁移的旧文件会被删除。迁移不包括 Steam 云存档或工坊下载。
- **自定义游戏数据目录只对从 STL 发起的启动生效。** 从其他入口启动时，游戏可能仍读取默认目录。

## 隐私与在线服务

管理本地内容不需要 AI 密钥。使用在线翻译时，待翻译文字会发给所选服务。使用 AI 时，服务商可能收到问题、近期对话、游戏版本、启用的 DLC 和所选攻略节选。服务可能收费或限制用量。

成功的 AI 问答默认会保存在本机。可在「设置」里取消勾选「把每次提问和回答记入训练文档」，再点「保存设置」。默认数据目录为 `%APPDATA%\StellarisLauncher`。如果你更改过存储位置，请以设置页显示的路径为准。分享故障信息时，请勿附上 `config.json`、密钥或私人对话。

## 开发与测试

完成源码安装后，可在项目根目录运行测试和离线界面自检。

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests
.\.venv\Scripts\python.exe main.py --self-test
```

如果想自己打包 Windows 程序，可以运行以下命令。生成的文件位于 `dist\STL.exe`。

```powershell
.\.venv\Scripts\python.exe -m pip install pyinstaller
.\.venv\Scripts\python.exe -m PyInstaller --onefile --windowed --noupx --name STL --icon assets/app.ico --version-file version.txt --add-data "assets:assets" main.py
.\dist\STL.exe --self-test
```

## 许可证与版权

本项目的原创代码采用 [MIT 许可证](LICENSE)。STL 是玩家制作的非官方启动器。游戏、DLC、商标、图片及其他第三方内容的权利归各自的权利人所有。

**如有侵权，请联系我们，核实后必删。** 请通过本仓库的 [GitHub Issues](https://github.com/liusucy/Stellaris-STL/issues) 指出涉及的文件或页面，并附上原作链接或其他可公开的权属说明。Issue 公开可见，请勿上传身份证件、私人联系方式或其他敏感信息。
