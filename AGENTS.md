# er-toolbox

全成就指引工具-艾尔登法环：以**成就检测与收集指引**为核心，整合**核心装备收集**、**重要物收集**、**本体与黄金树幽影 DLC Boss 战胜统计**、**游戏内迷你穿透浮窗**、**无边框全屏适配**、**本地存档备份管理**，以及**离线掉落率辅助工具**。

## 入口

- `dist/ERAchievementGuide-<版本号>.exe`：独立桌面窗口程序（当前初始版本 `0.0.1` → `ERAchievementGuide-0.0.1.exe`）
- `start_dev.bat`：始终用 Python 源码启动，读取当前 `er_toolbox/ui/web/` 最新界面
- `start_toolbox.bat`：优先启动 `dist/` 下已打包 exe，无 exe 时回退到源码
- `build_desktop.bat`：打包独立 exe，图标使用项目内 `logo/app.ico`（兼容上级工作区 `logo/app.ico`）
- `prepare_icons.py`：生成内置界面图标与 `app_logo.png`
- `python er_achievement_toolbox.py`：打开暗黑黄金树主窗口
- `python er_achievement_toolbox.py --mini`：直接以右上角迷你穿透 HUD 模式启动
- `python er_achievement_toolbox.py --tab overview|guide|gear|keys|bosses|drop|save|overlay|settings|about`
- `python er_achievement_toolbox.py --dump [--all]`：命令行打印当前角色成就缺口
- `python er_achievement_toolbox.py --dump-gear [--all]`：命令行打印核心装备缺口
- `python er_achievement_toolbox.py --dump-keys [--all]`：命令行打印重要物缺口
- `python er_achievement_toolbox.py --dump-bosses [--all]`：命令行打印 Boss 战胜统计
- `python er_achievement_toolbox.py drop --inspect|-i <regulation.bin>|--restore|--list-targets`：离线掉落助手命令行模式

## 约束

- 只读分析 `ER0000.sl2` / `ER0000.co2` 与 Steam 成就缓存（AppID `1245620`），禁止伪造成就或修补存档内容。
- 存档备份在用户确认后完整覆盖还原，且运行中检测到 `eldenring.exe` 时默认锁定防止误操作。
- 离线掉落助手支持 3 项独立可组合功能（均强制备份原版 `regulation.bin` 且仅限离线使用）：① `ItemLotParam_enemy.param` 可重复怪物掉落组 100% 必定掉落（不改一次性奖励概率）；② 32 种消耗型卢恩道具（本体 21 + DLC 11）拾取/掉落数量自定义倍率（2～99，上限 99）；③ 25 种 Boss 追忆（本体 15 + DLC 10，即 Boss 大卢恩/追忆）掉落数量自定义倍率（2～99，上限 99，不改堆叠上限为 1 的赐福装备型大卢恩）。支持 Elden Ring 1.12+ 的 DCX-ZSTD 与旧版 KRAK/DFLT。
- 禁止把 `regulation.bin` 或 `.sl2` / `.co2` 提交进仓库或打包分发。打包 exe 运行数据默认隔离写入 `%LOCALAPPDATA%\GameMods\ERAchievementGuide\`（启动时无损迁移旧版 exe 同级备份与偏好设置，支持 `.portable` 便携模式与 `ER_TOOLBOX_DATA_DIR` 覆盖）；存档备份默认写到系统用户 Documents 下的 `ERAchievementGuide`。
- 完整支持简体中文、日语、英语；默认跟随系统语言，不支持时默认英语。
- 版本号初始为 `0.0.1`，定义在 `er_toolbox/__init__.py` 的 `__version__`。
- 测试：`python -m unittest discover -s tests -v`
