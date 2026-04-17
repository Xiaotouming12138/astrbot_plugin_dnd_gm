#astrbot_plugin_dnd_gm
本仓库为 [AstrBot](https://github.com/AstrBotDevs/AstrBot) 的插件程序.

DND GM 插件 —— 为您的机器人注入龙与地下城（D&D）城主之魂。

本插件旨在利用函数调用能力，让 AI 能够胜任 DND 跑团中的地下城主（GM）一职。它集成了属性鉴定、战斗逻辑计算以及完善的玩家数据管理系统，能够自动处理复杂的数值逻辑，让玩家专注于剧情与角色扮演。

主要功能
1. 角色与数据管理
玩家角色创建：支持通过指令或对话引导玩家创建 DND 角色卡。

持久化存储：利用数据库记录玩家的各项属性、生命值（HP）、经验值等数据。

状态更新：实时查询与更新角色的当前状态，支持等级提升与属性变动。

2. 核心规则自动化
属性鉴定：AI 可根据剧情需要发起属性检验（Ability Checks）或豁免投骰（Saving Throws）。

战斗系统：集成战斗计算引擎，处理伤害数值、护甲等级（AC）判定及战斗流程。

回合与休息：支持短休（Short Rest）与长休（Long Rest）逻辑，自动刷新角色资源与状态。

3. 函数工具驱动
插件通过预设的一系列 Function Tools，使 AI 能够精准地执行规则书中的机械性操作，避免了模型在数值计算上的幻觉问题。

安装方式
请确保您已安装 AstrBot 框架。

进入 AstrBot 的插件目录。
./AstrBot\data\plugins\

克隆本仓库：
git clone https://github.com/Xiaotouming12138/astrbot_plugin_dnd_gm
重启 AstrBot 即可加载插件。
