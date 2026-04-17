# astrbot_plugin_dnd_gm

**DND GM 插件** —— 为您的机器人注入龙与地下城（D&D）城主之魂。

本插件旨在利用大语言模型的函数调用（Function Calling）能力，让 AI 能够胜任 DND 跑团中的地下城主（GM）一职。它集成了属性鉴定、战斗逻辑计算以及完善的玩家数据管理系统，能够自动处理复杂的数值逻辑，让玩家专注于剧情与角色扮演。

## 核心功能

### 1. 玩家数据管理
* **角色创建与查询**：支持创建新角色卡，并随时调用数据库查询玩家当前的各项属性。
* **数据持久化**：系统自动保存玩家的等级、生命值等重要信息。
* **属性更新**：支持对角色属性、生命值（HP）及状态进行动态更新。

### 2. DND 规则自动化
* **属性鉴定**：AI 可根据当前剧情，调用函数进行 D20 投骰并结合属性修正值进行鉴定。
* **战斗逻辑计算**：自动处理战斗回合，计算伤害数值与投掷判定。
* **状态刷新**：一键处理短休（Short Rest）与长休（Long Rest），自动刷新角色的各项资源与生命值。

## 可自定义风格

本插件职业与技能基于仓库中的 class.json 文件，可更改并结合 prompt 工程进行模组创作

## 安装方式

请确保您已部署 [AstrBot](https://github.com/Soulter/AstrBot) 机器人框架。

1. 进入 AstrBot 的插件存放目录。
2. 使用 Git 克隆本仓库：
   git clone [https://github.com/Xiaotouming12138/astrbot_plugin_dnd_gm](https://github.com/Xiaotouming12138/astrbot_plugin_dnd_gm)
