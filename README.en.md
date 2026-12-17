# Stellaris-STL

[简体中文](README.md) · English

**STL 1.0** is an unofficial desktop launcher for Stellaris. After a game update, you can check which mods might be out of date and see which DLC is enabled before starting a campaign. You can also look up a game mechanic and read a translated guide in the same window.

## Getting started

You need your own copy of Stellaris to play. STL does not include the game, DLC, or mods. These instructions cover 64-bit Windows. **The app interface is in Simplified Chinese.** The Chinese labels below match the buttons in the app.

**If you already have `STL.exe`**

Extract the packaged build and double-click `STL.exe`. You do not need a separate Python installation.

**If you downloaded the source from GitHub**

Choose **Code → Download ZIP** and extract the archive. The source archive does not include `STL.exe`. Install 64-bit Python 3.12 with the Python Launcher for Windows. Open PowerShell in the folder containing `main.py` and run these commands one at a time. Installing dependencies requires internet access.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py
```

For later launches, double-click `run.bat`. If the home page shows **设置游戏目录** (Set game folder), open **设置** (Settings). Choose **自动检测** (Auto-detect) or select the installation folder containing `stellaris.exe`. Click **保存设置** (Save settings), then **启动游戏** (Start game) on the home page.

## What you can do in 1.0

| Goal | How STL helps |
| --- | --- |
| Check a campaign setup | See your game version and installed DLC. Enable or disable DLC and mods, then launch directly or through Steam. |
| Find mods to investigate | Search by name, author, or Workshop ID. Filter for broken files or version mismatches. Install local mods from ZIP files and view Workshop subscriptions already on your computer. |
| Read a guide in another language | Search the Stellaris Wiki in **攻略查询** (Guides). Translate results and articles. In **发现** (Discover), read web pages, GitHub project descriptions, and READMEs. Switch back to the original text at any time. |
| Ask about a guide | Once you configure an AI service, open a guide and select **让 AI 解读** (Ask AI). You can include an excerpt from the original guide with your question. |
| Customize your setup | Choose a preset background or import an image and adjust its brightness. Set separate locations for game data, launcher data, settings, and logs. |

## Current limitations

- **Mod warnings are clues.** A version mismatch does not prove that two mods conflict. Sorting the list by load order only changes the display. It does not change the order in which the game loads mods.
- **Some features depend on online services.** Workshop search requires a Steam Web API key. The reader does not run web scripts, so dynamic pages may be incomplete. Automatic translation of guides and web pages is off by default. You can enable it under **设置 → 翻译** (Settings → Translation).
- **Close the game and back up saves before moving data.** Game data moves when you save settings. Launcher data moves on restart. After verification and activation, STL deletes the old copies of migrated files. Steam Cloud saves and Workshop downloads are excluded.
- **A custom game data folder applies to launches from STL.** Starting the game elsewhere may still use the default folder.

## Privacy and online services

You do not need an AI key to manage local content. Online translation sends the text to your chosen provider. AI requests may include your question, recent conversation, game version, enabled DLC, and an excerpt from a guide. Providers may charge fees or impose usage limits.

STL saves successful AI conversations locally by default. To turn this off, clear **把每次提问和回答记入训练文档** in Settings and save. The default data folder is `%APPDATA%\StellarisLauncher`. If you changed the locations, check the paths in Settings. Keep `config.json`, credentials, and private conversations out of bug reports.

## Development and testing

After installing from source, run the test suite and the offline interface check from the project folder.

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests
.\.venv\Scripts\python.exe main.py --self-test
```

To build your own Windows executable, run the commands below. The output is `dist\STL.exe`.

```powershell
.\.venv\Scripts\python.exe -m pip install pyinstaller
.\.venv\Scripts\python.exe -m PyInstaller --onefile --windowed --noupx --name STL --icon assets/app.ico --version-file version.txt --add-data "assets:assets" main.py
.\dist\STL.exe --self-test
```

## License and copyright

The original code in this project is available under the [MIT License](LICENSE). STL is an unofficial, fan-made launcher. The game, DLC, trademarks, images, and other third-party materials belong to their respective rights holders.

**If any content infringes your rights, please contact us. We will remove it once we verify the claim.** Open a [GitHub issue](https://github.com/liusucy/Stellaris-STL/issues) identifying the file or page and include a link to the original work or other public information about ownership. Issues are public. Please keep identity documents, personal contact details, and other sensitive information out of your report.
