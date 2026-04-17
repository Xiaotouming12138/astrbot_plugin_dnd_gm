import json
import os
import re
import random
from astrbot.api.all import Context, Star, register, llm_tool
from astrbot.api.event import filter, AstrMessageEvent
from astrbot.api import logger

# ==================== 路径配置 ====================
_PLUGIN_DIR = os.path.dirname(os.path.abspath(__file__))
_DATA_DIR   = os.path.join(_PLUGIN_DIR, "data")
_PLAYER_FILE = os.path.join(_DATA_DIR, "player.json")
_CLASS_FILE  = os.path.join(_PLUGIN_DIR, "class.json")

# ==================== 属性名映射 ====================
ATTR_ZH_TO_EN: dict[str, str] = {
    "力量": "strength",
    "敏捷": "dexterity",
    "体质": "constitution",
    "智力": "intelligence",
    "感知": "wisdom",
    "魅力": "charisma",
}
ATTR_EN_TO_ZH: dict[str, str] = {v: k for k, v in ATTR_ZH_TO_EN.items()}

# 动作类型分类（未列出的均视为法术攻击）
_MELEE_ACTIONS  = {"近战攻击"}
_RANGED_ACTIONS = {"远程攻击"}
_HEAL_ACTIONS   = {"治疗"}
_SPELL_ACTIONS  = {"法术攻击"}

# ==================== 通用工具函数 ====================

def _load_json(path: str) -> dict:
    if not os.path.exists(path):
        return {}
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def _save_json(path: str, data: dict) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def _modifier(val: int) -> int:
    """D&D 属性调整值，向下取整（支持负值）。"""
    return (val - 10) // 2


def _roll(notation: str) -> tuple[int, str]:
    """
    投掷骰子，支持形如 '1d20'、'4d6'、'2d10+10'、'1d8-1' 的表达式，以及纯固定值（如 '10'）。
    返回 (总值, 详情字符串)，例如 (15, '(8+7)=15') 或 (22, '(5+7)+10=22')。
    """
    # 预处理：去除首尾空格以及中间多余空格，并转为小写
    notation = notation.replace(" ", "").lower()
    
    # 1. 匹配纯数字固定值（支持正负数）
    if notation.isdigit() or (notation.startswith("-") and notation[1:].isdigit()):
        val = int(notation)
        return val, f"={val}"
        
    # 2. 匹配骰子表达式，支持 XdY 或 XdY+Z / XdY-Z
    m = re.fullmatch(r"(\d+)d(\d+)(?:([+-])(\d+))?", notation)
    if not m:
        return 0, f"[无效:{notation}]"
        
    num, sides = int(m.group(1)), int(m.group(2))
    
    # 执行投掷
    rolls = [random.randint(1, sides) for _ in range(num)]
    dice_total = sum(rolls)
    
    detail = f"({'＋'.join(map(str, rolls))})"
    
    # 修正值
    if m.group(3) and m.group(4):
        sign = m.group(3)
        modifier = int(m.group(4))
        if sign == '+':
            total = dice_total + modifier
            detail += f"+{modifier}={total}"
        else:
            total = dice_total - modifier
            detail += f"-{modifier}={total}"
    else:
        total = dice_total
        detail += f"={total}"
        
    return total, detail


# ==================== 玩家数据 ====================

def _load_players() -> dict:
    """以 player_name 为 key 返回字典，兼容旧单对象格式。"""
    raw = _load_json(_PLAYER_FILE)
    if not raw:
        return {}
    # 旧格式兼容：{"player_data": {...}}
    if "player_data" in raw and isinstance(raw["player_data"], dict):
        pd = raw["player_data"]
        return {pd["player_name"]: pd}
    return raw


def _save_players(players: dict) -> None:
    _save_json(_PLAYER_FILE, players)


# ==================== 职业数据 ====================

def _load_class(class_name: str) -> dict | None:
    data = _load_json(_CLASS_FILE)
    for cls in data.get("dnd_classes", []):
        if cls["class_name"] == class_name:
            return cls
    return None


def _class_snapshot(class_name: str, level: int) -> dict:
    """
    返回角色达到 level 级时累计拥有的技能列表和资源上限字典。
    格式: {"features": [...], "max_resources": {...}}
    """
    cls = _load_class(class_name)
    if not cls:
        return {"features": [], "max_resources": {}}
    features: list[str] = []
    max_res: dict = {}
    for lv in cls.get("levels", []):
        if lv["level"] <= level:
            for feat in lv.get("features", []):
                if feat not in features:
                    features.append(feat)
            max_res.update(lv.get("resources", {}))
    return {"features": features, "max_resources": max_res, "class_data": cls}


# ==================== 格式化输出 ====================

def _fmt_player(p: dict) -> str:
    attrs   = p.get("attributes", {})
    combat  = p.get("combat_status", {})
    res     = p.get("current_resources", {})
    equip   = p.get("equipment", {})

    attr_parts = [
        f"{zh}{attrs.get(en, 10)}({_modifier(attrs.get(en, 10)):+d})"
        for en, zh in ATTR_EN_TO_ZH.items()
    ]
    res_str   = "  ".join(f"{k}:{v}" for k, v in res.items())
    equip_str = "  ".join(f"{k}:{v}" for k, v in equip.items())

    return "\n".join([
        f"👤 {p['player_name']}  职业:{p.get('class_name','?')}  Lv.{p.get('level',1)}",
        f"  ❤️  HP: {combat.get('current_hp',0)}/{combat.get('max_hp',0)}  临时HP:{combat.get('temporary_hp',0)}",
        f"  ⚡ 属性: {'  '.join(attr_parts)}",
        f"  📖 技能: {', '.join(p.get('skills',[]) or ['（无）'])}",
        f"  🔋 资源: {res_str or '（无）'}",
        f"  🗡️  装备: {equip_str or '（无）'}",
        f"  🎒 物品: {', '.join(p.get('inventory',[]) or ['（无）'])}",
    ])


# ==================== 插件主类 ====================

@register(
    "astrbot_plugin_dnd_gm",
    "DND_Dev",
    "让 LLM 担任 DND GM，支持属性鉴定、战斗计算、玩家数据管理",
    "1.0.0",
)
class DndGmPlugin(Star):

    def __init__(self, context: Context):
        super().__init__(context)

    async def initialize(self):
        os.makedirs(_DATA_DIR, exist_ok=True)
        if not os.path.exists(_PLAYER_FILE):
            _save_json(_PLAYER_FILE, {})
        logger.info("[DND GM] 插件初始化完成，数据目录: %s", _DATA_DIR)

    # ──────────────────────────────────────────────────────
    # 玩家指令
    # ──────────────────────────────────────────────────────

    @filter.command("dnd")
    async def cmd_dnd_help(self, event: AstrMessageEvent):
        """显示 DND GM 插件帮助"""
        yield event.plain_result(
            "🎲 DND GM 插件 v1.0.0\n"
            "══════════════════════════\n"
            "📌 玩家指令:\n"
            "  /dnd          — 显示本帮助\n"
            "  /dnd_list     — 列出所有角色\n"
            "  /dnd_me <名>  — 查询角色详情\n\n"
            "🤖 GM（LLM）可调用工具:\n"
            "  attribute_check    — 属性鉴定\n"
            "  perform_action     — 战斗动作计算\n"
            "  create_player      — 创建角色\n"
            "  get_player_info    — 查询角色信息\n"
            "  update_player_data — 修改角色数据\n"
            "  update_turn        — 回合/休息刷新\n"
            "══════════════════════════\n"
            "💡 直接与 AI 对话即可开始冒险！"
        )

    @filter.command("dnd_list")
    async def cmd_dnd_list(self, event: AstrMessageEvent):
        """列出所有已创建的角色"""
        players = _load_players()
        if not players:
            yield event.plain_result("📋 当前没有任何角色，请让 GM 创建角色。")
            return
        lines = [f"📋 共 {len(players)} 名角色:"]
        for name, p in players.items():
            c = p.get("combat_status", {})
            lines.append(
                f"  • {name}  ({p.get('class_name','?')} Lv.{p.get('level',1)})"
                f"  HP: {c.get('current_hp',0)}/{c.get('max_hp',0)}"
            )
        yield event.plain_result("\n".join(lines))

    @filter.command("dnd_me")
    async def cmd_dnd_me(self, event: AstrMessageEvent):
        """查询角色信息，用法: /dnd_me 角色名"""
        parts = event.message_str.strip().split(maxsplit=1)
        if len(parts) < 2:
            yield event.plain_result("用法: /dnd_me <角色名>")
            return
        name = parts[1].strip()
        players = _load_players()
        if name not in players:
            yield event.plain_result(f"❌ 找不到角色：{name}")
            return
        yield event.plain_result(_fmt_player(players[name]))

    # ──────────────────────────────────────────────────────
    # LLM 工具
    # ──────────────────────────────────────────────────────

    @llm_tool(name="attribute_check")
    async def attribute_check(
        self,
        event: AstrMessageEvent,
        player_name: str,
        attribute: str,
        difficulty: int,
    ) -> str:
        """
        为玩家进行属性鉴定
        触发条件：玩家进行非攻击类且有失败风险的动作（如说服、推门、躲避等）。
        注意：difficulty 由 GM 根据动作合理推断（参考：5易/10中/15难/20极难）。

        Args:
            player_name(string): 角色名字
            attribute(string): 属性名，支持中文（力量/敏捷/体质/智力/感知/魅力）
            difficulty(int): 鉴定难度 DC 值（整数，如 5、10、15、20）
        """
        players = _load_players()
        if player_name not in players:
            return f"❌ 错误：找不到角色【{player_name}】"

        attrs: dict = players[player_name].get("attributes", {})

        # 标准化属性名
        attr_key = ATTR_ZH_TO_EN.get(attribute, attribute.lower())
        if attr_key not in attrs:
            valid = "、".join(list(ATTR_ZH_TO_EN.keys()))
            return f"❌ 错误：未知属性【{attribute}】，可用：{valid}"

        attr_val = attrs[attr_key]
        mod      = _modifier(attr_val)
        roll, detail = _roll("1d20")
        total    = roll + mod
        success  = total >= difficulty
        attr_zh  = ATTR_EN_TO_ZH.get(attr_key, attr_key)

        return (
            f"🎲 {player_name} 进行【{attr_zh}】鉴定\n"
            f"  难度 DC: {difficulty}\n"
            f"  骰子: 1d20 → {detail}\n"
            f"  调整值: {mod:+d}（{attr_zh} = {attr_val}）\n"
            f"  总计: {roll} {mod:+d} = {total}\n"
            f"  结果: {'✅ 鉴定成功' if success else '❌ 鉴定失败'}"
        )

    @llm_tool(name="perform_action")
    async def perform_action(
        self,
        event: AstrMessageEvent,
        player_name: str,
        action_name: str,
        action_type: str,
        damage_dice: str,
        target_ac: int,
    ) -> str:
        """
        执行战斗/施法动作并完成投掷计算。
        触发条件：玩家发起战斗动作、施法或进行治疗。
        支持：近战攻击、远程攻击、法术攻击、治疗、其他动作。

        Args:
            player_name(string): 发起动作的角色名
            action_name(string): 技能/动作的具体名称（例如：长剑攻击、火球术、治愈真言）
            action_type(string): 动作类型，决定计算公式。请固定从以下选择其一："近战攻击"、"远程攻击"、"法术攻击"、"治疗"、"其他动作"
            damage_dice(string): 伤害或治疗骰子表达式（如 1d6、4d6、8d6），不投伤害时填 "0"
            target_ac(int): 目标护甲等级 AC（仅攻击动作需要，治疗类填 0）
        """
        players = _load_players()
        if player_name not in players:
            return f"❌ 错误：找不到角色【{player_name}】"

        player  = players[player_name]
        skills: list = player.get("skills", [])

        attrs: dict = player.get("attributes", {})
        level: int  = player.get("level", 1)
        cls         = _load_class(player.get("class_name", "")) or {}

        lines = []
        if action_name not in skills:
            lines.append(f"⚠️ 提示：{player_name} 并没有技能【{action_name}】，或者该行动为环境伤害。")
            lines.append(f"⚔️  {player_name} 触发【{action_name}】")
        else:
            lines.append(f"⚔️  {player_name} 使用【{action_name}】")
        
        def _atk_block(prof_attr: str) -> None:
            """通用攻击投掷块，写入 lines。"""
            pv  = attrs.get(prof_attr, 10)
            mod = _modifier(pv)
            bonus = mod + level * 2
            roll, detail = _roll("1d20")
            total = roll + bonus
            lines.append(f"  攻击投掷: 1d20{detail} {bonus:+d} = {total}")
            if target_ac > 0:
                hit = total >= target_ac
                lines.append(f"  目标 AC: {target_ac} → {'命中 ✅' if hit else '未命中 ❌'}")
                return hit, mod
            return None, mod

        # ── 近战攻击 ──
        if action_type in _MELEE_ACTIONS:
            prof_attr = cls.get("attack_proficiency", "strength")
            hit, mod  = _atk_block(prof_attr)
            if (hit is None or hit) and damage_dice != "0":
                dmg, dd = _roll(damage_dice)
                total_dmg = dmg + mod
                lines.append(
                    f"  伤害: {damage_dice}{dd} {mod:+d} = {total_dmg}"
                    f"（{ATTR_EN_TO_ZH.get(prof_attr, prof_attr)} 调整）"
                )

        # ── 远程攻击（弓） ──
        elif action_type in _RANGED_ACTIONS:
            prof_attr = cls.get("bow_proficiency", "dexterity")
            hit, mod  = _atk_block(prof_attr)
            if (hit is None or hit) and damage_dice != "0":
                dmg, dd = _roll(damage_dice)
                total_dmg = dmg + mod
                lines.append(
                    f"  伤害: {damage_dice}{dd} {mod:+d} = {total_dmg}"
                    f"（{ATTR_EN_TO_ZH.get(prof_attr, prof_attr)} 调整）"
                )

        # ── 治疗 ──
        elif action_type in _HEAL_ACTIONS:
            if damage_dice != "0":
                heal, hd = _roll(damage_dice)
                lines.append(f"  治疗量: {damage_dice}{hd} = {heal}")
            else:
                lines.append("  ⚠️ 未指定治疗骰子表达式")

        # ── 法术攻击 ──
        elif action_type in _SPELL_ACTIONS:
            prof_attr = cls.get("spell_proficiency", "intelligence")
            pv  = attrs.get(prof_attr, 10)
            mod = _modifier(pv)
            bonus = mod + level * 2
            roll, detail = _roll("1d20")
            total = roll + bonus
            lines.append(f"  法术攻击投掷: 1d20{detail} {bonus:+d} = {total}")
            if target_ac > 0:
                hit = total >= target_ac
                lines.append(f"  目标 AC: {target_ac} → {'命中 ✅' if hit else '未命中 ❌'}")
                if (hit is None or hit) and damage_dice != "0":
                    dmg, dd = _roll(damage_dice)
                    lines.append(f"  法术伤害: {damage_dice}{dd} = {dmg}")
            elif damage_dice != "0":
                dmg, dd = _roll(damage_dice)
                lines.append(f"  法术伤害: {damage_dice}{dd} = {dmg}")
                
        # ── 未知或环境动作──
        else:
            lines.append(f"  ⚠️ 未知动作类型: {action_type}，视为基础动作。")
            # 有AC 命中投掷
            if target_ac > 0:
                roll, detail = _roll("1d20")
                lines.append(f"  基础投掷: 1d20{detail} = {roll}")
                hit = roll >= target_ac
                lines.append(f"  目标 AC: {target_ac} → {'命中 ✅' if hit else '未命中 ❌'}")
                # 有AC 伤害
                if hit and damage_dice != "0":
                    dmg, dd = _roll(damage_dice)
                    lines.append(f"  基础伤害: {damage_dice}{dd} = {dmg}")
            # 无AC 伤害
            elif damage_dice != "0":
                dmg, dd = _roll(damage_dice)
                lines.append(f"  基础效果: {damage_dice}{dd} = {dmg}")

        return "\n".join(lines)

    @llm_tool(name="create_player")
    async def create_player(
        self,
        event: AstrMessageEvent,
        player_name: str,
        class_name: str,
        strength: int,
        dexterity: int,
        constitution: int,
        intelligence: int,
        wisdom: int,
        charisma: int,
    ) -> str:
        """
        创建新的玩家角色（初始 1 级）。角色名必须唯一。
        触发条件：玩家要求创建新角色时。
        
        Args:
            player_name(string): 角色名字（全局唯一，若重复返回错误）
            class_name(string): 职业名称，必须是 class.json 中存在的职业（如 战士、法师）
            strength(int): 力量属性值（建议 3-20）
            dexterity(int): 敏捷属性值
            constitution(int): 体质属性值
            intelligence(int): 智力属性值
            wisdom(int): 感知属性值
            charisma(int): 魅力属性值
        """
        players = _load_players()
        if player_name in players:
            return f"❌ 角色名重复：【{player_name}】已存在，请换一个名字。"

        cls = _load_class(class_name)
        if cls is None:
            raw   = _load_json(_CLASS_FILE)
            valid = [c["class_name"] for c in raw.get("dnd_classes", [])]
            return f"❌ 错误：找不到职业【{class_name}】，可用职业：{', '.join(valid)}"

        level   = 1
        con_mod = _modifier(constitution)
        max_hp  = 10 + level * (5 + con_mod)

        snap     = _class_snapshot(class_name, level)
        features: list[str] = snap["features"]
        max_res:  dict       = snap["max_resources"]

        resources: dict = {"action": 1}
        resources.update(max_res)

        new_player = {
            "player_name": player_name,
            "class_name":  class_name,
            "level":        level,
            "combat_status": {
                "max_hp":       max_hp,
                "current_hp":   max_hp,
                "temporary_hp": 0,
            },
            "current_resources": resources,
            "attributes": {
                "strength":     strength,
                "dexterity":    dexterity,
                "constitution": constitution,
                "intelligence": intelligence,
                "wisdom":       wisdom,
                "charisma":     charisma,
            },
            "skills": features,
            "equipment": {
                "weapon":     "普通的长剑",
                "bow_weapon": "普通的短弓",
                "armor":      "普通的皮甲",
                "shield":     "无",
            },
            "inventory": [],
        }

        players[player_name] = new_player
        _save_players(players)

        res_str  = "  ".join(f"{k}:{v}" for k, v in resources.items())
        attr_str = (
            f"力量{strength}/敏捷{dexterity}/体质{constitution}/"
            f"智力{intelligence}/感知{wisdom}/魅力{charisma}"
        )
        return (
            f"✅ 角色创建成功！\n"
            f"  名字: {player_name}  职业: {class_name}  等级: Lv.1\n"
            f"  最大HP: {max_hp}\n"
            f"  初始技能: {', '.join(features) or '（无）'}\n"
            f"  初始资源: {res_str}\n"
            f"  属性: {attr_str}"
        )

    @llm_tool(name="get_player_info")
    async def get_player_info(
        self,
        event: AstrMessageEvent,
        player_name: str,
    ) -> str:
        """
        查询玩家角色的信息（属性、职业、等级、装备、物品、技能、资源）。
        触发条件：需要核对角色当前信息时。务必在玩家使用技能前查看是否拥有资源和技能
        传入 "all" 可一次性获取所有角色信息。

        Args:
            player_name(string): 角色名字；填 "all" 则返回全部角色信息
        """
        players = _load_players()
        if not players:
            return "📋 当前没有任何角色数据。"

        if player_name == "all":
            blocks = [_fmt_player(p) for p in players.values()]
            sep    = f"\n{'─' * 32}\n"
            return f"📋 共 {len(players)} 名角色\n{'═' * 32}\n" + sep.join(blocks)

        if player_name not in players:
            return (
                f"❌ 找不到角色【{player_name}】\n"
                f"已有角色：{', '.join(players.keys())}"
            )
        return _fmt_player(players[player_name])

    @llm_tool(name="update_player_data")
    async def update_player_data(
        self,
        event: AstrMessageEvent,
        player_name: str,
        update_type: str,
        update_data: str,
    ) -> str:
        """
        修改玩家角色数据。
        触发条件：
        玩家在战斗时进行动作，必须减少所需资源点（法术位等）和所需要的"action"或者"bonus_action"。
        玩家在非战斗时进行动作，必须减少所需资源点，不需要减少"action"或者"bonus_action"。
        玩家升级时，更改等级。
        玩家受到伤害或治疗时，更改血量。
        玩家获得或使用道具时，更改道具。
        玩家装备物品时，更改装备。
        玩家学习技能时，更改技能。

        update_type 与对应的 update_data JSON 格式：
          hp        → {"delta": -10}（相对增减）或 {"set": 30}（直接设值）或 {"temp": 5}（临时HP）
          level     → {"level": 3}（升/降级，自动重算HP上限和技能）
          resource  → {"spell_slot_level_1": -1, "action": -1}（负数消耗，正数恢复，不超过上限）
          inventory → {"add": ["治疗药水", "火把"], "remove": ["袋子"]}
          equipment → {"weapon": "火焰之剑", "armor": "魔法长袍"}
          skill     → {"add": ["火球术"], "remove": ["近战攻击"]}

        Args:
            player_name(string): 角色名字
            update_type(string): 更新类型，固定值为 hp / level / resource / inventory / equipment / skill
            update_data(string): JSON 格式字符串，详见上方各类型格式说明
        """
        players = _load_players()
        if player_name not in players:
            return f"❌ 错误：找不到角色【{player_name}】"

        player = players[player_name]

        try:
            data: dict = json.loads(update_data)
        except json.JSONDecodeError as e:
            return f"❌ 错误：update_data 不是合法 JSON。({e})"

        lines = [f"📝 更新角色【{player_name}】"]

        # ── 血量 ──
        if update_type == "hp":
            combat  = player.setdefault("combat_status", {})
            max_hp  = combat.get("max_hp", 10)
            cur_hp  = combat.get("current_hp", max_hp)

            if "delta" in data:
                delta = int(data["delta"])
                if delta < 0:
                    # 受到伤害，优先扣除临时HP
                    dmg = -delta
                    temp_hp = combat.get("temporary_hp", 0)
                    if temp_hp > 0:
                        if temp_hp >= dmg:
                            combat["temporary_hp"] = temp_hp - dmg
                            lines.append(f"  临时生命抵消伤害: 临时HP {temp_hp} → {combat['temporary_hp']}")
                            dmg = 0
                        else:
                            combat["temporary_hp"] = 0
                            dmg -= temp_hp
                            lines.append(f"  临时生命: 抵消 {temp_hp} 点伤害，剩余 {dmg} 点")
                    
                    new_hp = max(0, min(max_hp, cur_hp - dmg))
                    combat["current_hp"] = new_hp
                    lines.append(f"  HP: {cur_hp} - {dmg} → {new_hp}/{max_hp}")
                else:
                    # 恢复生命值
                    new_hp = max(0, min(max_hp, cur_hp + delta))
                    combat["current_hp"] = new_hp
                    lines.append(f"  HP: {cur_hp} + {delta} → {new_hp}/{max_hp}")

        # ── 等级 ──
        elif update_type == "level":
            new_lv = int(data.get("level", player.get("level", 1)))
            old_lv = player.get("level", 1)
            player["level"] = new_lv

            # 重算最大HP
            con = player.get("attributes", {}).get("constitution", 10)
            new_max_hp = 10 + new_lv * (5 + _modifier(con))
            combat = player.setdefault("combat_status", {})
            
            old_max_hp = combat.get("max_hp", 10)
            hp_diff = new_max_hp - old_max_hp
            
            combat["max_hp"] = new_max_hp
            # 同步当前生命值的差值
            combat["current_hp"] = max(0, min(new_max_hp, combat.get("current_hp", 0) + hp_diff))

            # 累计技能（只增不减）
            snap     = _class_snapshot(player.get("class_name", ""), new_lv)
            cur_skls = player.setdefault("skills", [])
            added    = []
            for feat in snap["features"]:
                if feat not in cur_skls:
                    cur_skls.append(feat)
                    added.append(feat)

            # 资源上限更新
            max_res = snap["max_resources"]
            res     = player.setdefault("current_resources", {})
            res["action"] = max_res.get("action", 1)
            if "bonus_action" in max_res:
                res["bonus_action"] = max_res.get("bonus_action", 1)
            for rk, rv in max_res.items():
                res[rk] = rv

            lines.append(f"  等级: Lv.{old_lv} → Lv.{new_lv}")
            lines.append(f"  最大HP: {new_max_hp}")
            if added:
                lines.append(f"  新增技能: {', '.join(added)}")

        # ── 资源 ──
        elif update_type == "resource":
            res     = player.setdefault("current_resources", {})
            snap    = _class_snapshot(player.get("class_name", ""), player.get("level", 1))
            max_res = snap["max_resources"]

            for rk, delta in data.items():
                delta   = int(delta)
                cur_val = res.get(rk, 0)
                max_val = max_res.get(rk, max(cur_val, cur_val + delta))
                new_val = max(0, min(max_val, cur_val + delta))
                res[rk] = new_val
                lines.append(f"  {rk}: {cur_val} {delta:+d} → {new_val}/{max_val}")

        # ── 背包 ──
        elif update_type == "inventory":
            inv: list = player.setdefault("inventory", [])
            for item in data.get("add", []):
                inv.append(item)
                lines.append(f"  ＋ 获得: {item}")
            for item in data.get("remove", []):
                if item in inv:
                    inv.remove(item)
                    lines.append(f"  − 移除: {item}")
                else:
                    lines.append(f"  ⚠️ 背包中没有: {item}")

        # ── 装备 ──
        elif update_type == "equipment":
            equip: dict = player.setdefault("equipment", {})
            for slot, item in data.items():
                old = equip.get(slot, "无")
                equip[slot] = item
                lines.append(f"  [{slot}]: {old} → {item}")

        # ── 技能 ──
        elif update_type == "skill":
            skls: list = player.setdefault("skills", [])
            for s in data.get("add", []):
                if s not in skls:
                    skls.append(s)
                    lines.append(f"  ＋ 学会: {s}")
                else:
                    lines.append(f"  ⚠️ 已有技能: {s}")
            for s in data.get("remove", []):
                if s in skls:
                    skls.remove(s)
                    lines.append(f"  − 失去: {s}")
                else:
                    lines.append(f"  ⚠️ 无此技能: {s}")

        else:
            return (
                f"❌ 未知更新类型【{update_type}】\n"
                f"支持: hp / level / resource / inventory / equipment / skill"
            )

        players[player_name] = player
        _save_players(players)
        return "\n".join(lines)

    @llm_tool(name="update_turn")
    async def update_turn(
        self,
        event: AstrMessageEvent,
        player_name: str,
        rest_type: str,
    ) -> str:
        """
        刷新角色的回合或休息状态。
        触发条件：战斗回合结束、玩家进行短休或长休时。

        turn       (回合): 刷新 action，以及 bonus_action。
        short_rest (短休): 在回合刷新基础上，增加最大HP的一半。
        long_rest  (长休): 当前HP恢复至最大HP，所有资源恢复。

        Args:
            player_name(string): 角色名字；填 "all" 则对所有角色同时生效
            rest_type(string): 类型，固定值为 turn / short_rest / long_rest
        """
        players = _load_players()
        if not players:
            return "❌ 当前没有任何角色数据。"

        REST_LABEL = {"turn": "新回合", "short_rest": "短休", "long_rest": "长休"}
        if rest_type not in REST_LABEL:
            return f"❌ 未知类型【{rest_type}】，请使用 turn / short_rest / long_rest"

        if player_name == "all":
            targets = list(players.keys())
        elif player_name in players:
            targets = [player_name]
        else:
            return f"❌ 找不到角色【{player_name}】"

        result_lines = [
            f"🔄 {REST_LABEL[rest_type]} 刷新"
            f"{'（所有角色）' if player_name == 'all' else f'：{player_name}'}"
        ]

        for name in targets:
            p      = players[name]
            combat = p.setdefault("combat_status", {})
            res    = p.setdefault("current_resources", {})
            snap   = _class_snapshot(p.get("class_name", ""), p.get("level", 1))
            max_res = snap["max_resources"]
            max_hp  = combat.get("max_hp", 10)

            # 所有类型都刷新动作
            res["action"] = max_res.get("action", 1)
            
            if "bonus_action" in max_res:
                res["bonus_action"] = max_res.get("bonus_action", 1)
            elif "bonus_action" in res:
                res["bonus_action"] = 1

            if rest_type == "short_rest":
                heal   = max_hp // 2
                cur_hp = combat.get("current_hp", 0)
                new_hp = min(max_hp, cur_hp + heal)
                combat["current_hp"] = new_hp
                result_lines.append(
                    f"  {name}: HP {cur_hp}+{heal}={new_hp}/{max_hp}  动作已刷新"
                )

            elif rest_type == "long_rest":
                combat["current_hp"] = max_hp
                for rk, rv in max_res.items():
                    res[rk] = rv
                res_str = "  ".join(f"{k}:{v}" for k, v in res.items())
                result_lines.append(
                    f"  {name}: HP 全满({max_hp})  所有资源已刷新 [{res_str}]"
                )

            else:  # turn
                act_count = res.get('action', 1)
                b_act_count = res.get('bonus_action', 1)
                result_lines.append(f"  {name}: 动作({act_count}) 与 附赠动作({b_act_count}) 已刷新")

            players[name] = p

        _save_players(players)
        return "\n".join(result_lines)

    async def terminate(self):
        logger.info("[DND GM] 插件已卸载")
