# 全成就指引工具 - 艾尔登法环 (Elden Ring Achievement Toolbox)

一站式《艾尔登法环》本地成就追踪、收集指引、Boss 统计、存档快照备份、游戏内穿透浮窗与离线掉落率助手。

## 核心功能

- **42 项 Steam 成就追踪与 30 件传说收集扫档**：自动读取 Steam 成就缓存（AppID `1245620`）与 `ER0000.sl2` / `ER0000.co2` 存档，检查 9 把传说武器、6 种传说骨灰、7 种传说魔法与祷告、8 种传说护符缺口（含灰城前会错过的古兰桑克斯的雷电提醒）。
- **核心装备与重要物收集**：覆盖本体与《黄金树幽影》DLC 核心武器、盾牌、触媒、护符、骨灰、防具、大卢恩、矿工铃珠、关键符节、砥石刀、幽影树碎片与灵灰。
- **41 位核心 Boss 战胜统计**：覆盖本体 15 位追忆 Boss、16 位成就关键大 Boss 及 10 位《黄金树幽影》DLC 追忆 Boss。
- **本地存档快照管理**：独立快照备份、重命名、SHA-256 校验、启动自动保护、游戏运行锁定、确认后还原（适合多结局保护）。
- **游戏内迷你穿透浮窗与无边框适配**：`F5-F10` 全局热键，一键写入 `GraphicsConfig.xml` 无边框全屏。
- **离线掉落率助手**：修改 `regulation.bin` 中的 `ItemLotParam_enemy.param`，内置 12 项高频稀有刷取目标（熔岩刀、贵族纤细剑、使者长笛、光环镰刀等），自动备份原版与一键还原。**仅限离线使用。**
- **多语言支持**：简体中文、日语、英语（默认跟随系统语言）。

## 快速开始

```powershell
# 开发启动（最新源码）
.\start_dev.bat

# 运行单元测试
python -m unittest discover -s tests -v

# 打包独立 Windows exe
.\build_desktop.bat
```

## 存档统计口径

桌面版每次刷新读取一次存档，同一角色的装备、重要物和 Boss 统计共用这份数据。Steam 成就取自本机 Steam 缓存。持有量来自背包、重要物栏和仓库，识别武器强化、质变与骨灰强化。已消耗或转交的物品，只有目录提供了对应事件时才可补判。周目显示从 1 开始，Boss 进度按当前周目计算。存档损坏、未选择有效角色或旗标不可读时，相关进度显示未知。

解析布局参考 [ER-Save-Lib](https://github.com/ClayAmore/ER-Save-Lib/blob/master/src/save/user_data_x.rs) 和 [EldenRingMap 的变长段说明](https://github.com/egormagurin/EldenRingMap/blob/main/docs/HOW-IT-WORKS.md)。块索引按 [eventflag_bst.txt](https://github.com/Hapfel1/er-save-manager/blob/main/src/resources/eventflag_bst.txt) 中实际用到的组号收录。目录分别核对了 [Boss 旗标](https://github.com/Hapfel1/er-save-manager/blob/main/src/er_save_manager/data/boss_data.py)、[全局事件](https://github.com/Hapfel1/er-save-manager/blob/main/src/er_save_manager/data/event_flags.json) 和 [物品参数表](https://github.com/Hapfel1/er-save-manager/tree/main/src/er_save_manager/data/items)。

可将 `ER_TEST_SAVE` 指向本机 PC 存档，再运行单元测试以启用只读交叉检查。测试会对照周目字段和周目标记，以及地图与全局两组 Boss 标记。未指定时跳过该项。请勿提交或分发存档、备份及游戏参数文件。当前实档验证涵盖 PC 版 SL2，未用联机模组 CO2 实档验收。

构建采用 Windows x64、Python 3.14 和 WebView2。发布前需在游戏内验证浮窗与离线助手。掉落助手会改动游戏参数，仅限离线使用，恢复原版后再考虑联网。

## 设置 → 本地数据

打开运行数据或备份目录，查看各类文件占用的空间。清理缓存保留配置和备份。清除全部本地数据默认保留备份，勾选删除备份后还需单独确认。退出程序时执行，退出前可以取消。仅清理本工具管理的文件，旧版程序旁的原文件会保留。删除原版备份前会核对当前游戏文件，无法确认已经还原时会阻止删除。
