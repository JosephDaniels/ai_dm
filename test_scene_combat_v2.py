"""
test_scene_combat_v2.py
Corrected architecture:
  - Player is a full character object (real class later, inline stub now)
  - NPCs/enemies are lightweight Entity objects
  - GameManager owns scene + turn loop + dispatch
  - Resolvers read attributes directly via get_ability_mod(); no conversion layer
Run: python test_scene_combat_v2.py
"""

import random
import re
import uuid
from datetime import date


# ============================================================
# 1. Lightweight Entity (NPCs / enemies only)
# ============================================================
class Entity:
    def __init__(self, name="", entity_type="npc"):
        self.entity_id = str(uuid.uuid4())
        self.name = name
        self.entity_type = entity_type
        self.abilities = {"STR": 10, "DEX": 10, "CON": 10,
                          "INT": 10, "WIS": 10, "CHA": 10}
        self.hp = {"current": 10, "max": 10}
        self.ac = 10
        self.bab = 0
        self.saves = {"fort": 0, "ref": 0, "will": 0}
        self.conditions = []
        self.initiative = 0
        self.is_alive = True
        self.attacks = []
        self.ai_profile = None

    def __repr__(self):
        return f"<{self.entity_type} {self.name} HP {self.hp['current']}/{self.hp['max']} AC {self.ac}>"


# ============================================================
# 2. Inline stub of your real character class
#    (same attribute names as Dnd35HomebrewCharacter)
# ============================================================
class PhysicalStatus:
    def __init__(self):
        self.hp_current = 10
        self.hp_max = 10
        self.conditions = []


class PlayerCharacter:
    """Stand-in for Dnd35HomebrewCharacter. Attribute names match the real class."""
    def __init__(self, name=""):
        self.character_id = str(uuid.uuid4())
        self.name = name
        self.entity_type = "player"
        self.strength = 10
        self.dexterity = 10
        self.constitution = 10
        self.intelligence = 10
        self.wisdom = 10
        self.charisma = 10
        self.class_progression = {}
        self.bab = 0
        self.ac = 10
        self.physical_status = PhysicalStatus()
        self.is_alive = True
        self.is_dead = False
        self.conditions = []
        self.attacks = []
        self.initiative = 0
        self.entity_id = self.character_id  # uniform id access

    def __repr__(self):
        return (f"<player {self.name} HP {self.physical_status.hp_current}/"
                f"{self.physical_status.hp_max} AC {self.ac}>")


# ============================================================
# 3. Attribute helpers — the ONLY adapter needed
# ============================================================
def get_ability_score(actor, ability):
    """Read an ability score from either a character (flat attrs) or Entity (dict)."""
    if hasattr(actor, ability.lower()):
        return getattr(actor, ability.lower())
    return actor.abilities[ability]


def get_ability_mod(actor, ability):
    return (get_ability_score(actor, ability) - 10) // 2


def get_hp(actor):
    """Return (current, max). Character stores on physical_status; Entity on hp dict."""
    if hasattr(actor, "physical_status"):
        return actor.physical_status.hp_current, actor.physical_status.hp_max
    return actor.hp["current"], actor.hp["max"]


def set_hp(actor, current):
    if hasattr(actor, "physical_status"):
        actor.physical_status.hp_current = current
    else:
        actor.hp["current"] = current


def get_conditions(actor):
    if hasattr(actor, "physical_status"):
        return actor.physical_status.conditions
    return actor.conditions


def add_condition(actor, cond):
    conds = get_conditions(actor)
    if cond not in conds:
        conds.append(cond)


def get_bab(actor):
    if hasattr(actor, "get_base_attack_bonus"):
        return actor.get_base_attack_bonus()
    return getattr(actor, "bab", 0)


def is_conscious(actor):
    cur, _ = get_hp(actor)
    return actor.is_alive and cur > 0 and "unconscious" not in get_conditions(actor)


# ============================================================
# 4. Scene
# ============================================================
class Scene:
    def __init__(self, scene_id, description, location):
        self.scene_id = scene_id
        self.description = description
        self.location = location
        self.exits = {}
        self.entities = {}
        self.player_id = None
        self.initiative_order = []
        self.turn_index = 0
        self.round = 0
        self.active = True
        self.environment = {"light": "dim", "terrain": "normal", "hazards": []}
        self.recent_events = []

    def add_entity(self, entity):
        eid = getattr(entity, "entity_id", None) or getattr(entity, "character_id", None)
        self.entities[eid] = entity
        return eid

    def present_entities(self, exclude_player=True):
        out = []
        for eid, e in self.entities.items():
            if not e.is_alive:
                continue
            if exclude_player and eid == self.player_id:
                continue
            out.append(e)
        return out

    def log_event(self, text, max_len=20):
        self.recent_events.append(text)
        if len(self.recent_events) > max_len:
            self.recent_events.pop(0)


# ============================================================
# 5. Action
# ============================================================
class Action:
    def __init__(self, actor_id, verb, target_id=None, params=None):
        self.actor_id = actor_id
        self.verb = verb
        self.target_id = target_id
        self.params = params or {}

    def __repr__(self):
        return f"<Action {self.verb} by {self.actor_id[:6]} -> {self.target_id[:6] if self.target_id else None}>"


# ============================================================
# 6. Combat resolver
# ============================================================
def roll_dice(expr):
    m = re.match(r"(\d+)d(\d+)([+-]\d+)?", expr)
    n, sides, mod = int(m.group(1)), int(m.group(2)), int(m.group(3) or 0)
    return sum(random.randint(1, sides) for _ in range(n)) + mod


def resolve_attack(scene, actor, target, weapon):
    roll = random.randint(1, 20)
    attack_bonus = get_bab(actor) + get_ability_mod(actor, "STR") + weapon.get("bonus", 0)
    total = roll + attack_bonus
    hit = total >= target.ac
    dmg = 0
    if hit:
        dmg = roll_dice(weapon["dmg"]) + get_ability_mod(actor, "STR")
        cur, mx = get_hp(target)
        new_hp = cur - dmg
        set_hp(target, new_hp)
        if new_hp <= 0:
            target.is_alive = False
            add_condition(target, "dying")
        elif new_hp <= mx // 2:
            add_condition(target, "wounded")
    msg = (f"{actor.name} attacks {target.name}: d20+{attack_bonus} = {total} "
           f"vs AC {target.ac} -> {'HIT' if hit else 'miss'}"
           + (f" for {dmg} dmg" if hit else ""))
    scene.log_event(msg)
    return {"roll": roll, "total": total, "hit": hit, "dmg": dmg,
            "attack_bonus": attack_bonus}


# ============================================================
# 7. GameManager — owns scene, turns, dispatch
# ============================================================
class GameManager:
    def __init__(self, scene, player):
        self.scene = scene
        self.player = player
        self._register_player()

    def _register_player(self):
        pid = self.scene.add_entity(self.player)
        self.scene.player_id = pid

    def roll_initiative(self):
        for e in self.scene.entities.values():
            e.initiative = random.randint(1, 20) + get_ability_mod(e, "DEX")
        self.scene.initiative_order = sorted(
            self.scene.entities.keys(),
            key=lambda eid: self.scene.entities[eid].initiative,
            reverse=True
        )
        self.scene.turn_index = 0
        self.scene.round = 1
        order = ", ".join(
            f"{self.scene.entities[eid].name}({self.scene.entities[eid].initiative})"
            for eid in self.scene.initiative_order
        )
        self.scene.log_event(f"Initiative round 1: {order}")

    def current_actor(self):
        eid = self.scene.initiative_order[self.scene.turn_index]
        return self.scene.entities[eid]

    def next_turn(self):
        self.scene.turn_index += 1
        if self.scene.turn_index >= len(self.scene.initiative_order):
            self.scene.turn_index = 0
            self.scene.round += 1
        return self.current_actor()

    def resolve_action(self, action):
        actor = self.scene.entities.get(action.actor_id)
        if actor is None or not is_conscious(actor):
            return {"skipped": True, "reason": "actor dead or missing"}
        if action.verb == "attack":
            target = self.scene.entities.get(action.target_id)
            if target is None or not is_conscious(target):
                return {"skipped": True, "reason": "target dead or missing"}
            weapon = action.params.get("weapon", {"name": "fist", "dmg": "1d3", "bonus": 0})
            return resolve_attack(self.scene, actor, target, weapon)
        if action.verb == "wait":
            self.scene.log_event(f"{actor.name} waits.")
            return {"verb": "wait"}
        return {"verb": action.verb, "note": "no resolver for this verb yet"}

    def choose_npc_action(self, npc):
        profile = npc.ai_profile or {}
        if not is_conscious(npc):
            return Action(npc.entity_id, "wait")
        if profile.get("disposition") == "hostile":
            if is_conscious(self.player) and random.random() < profile.get("aggression", 0.5):
                weapon = npc.attacks[0] if npc.attacks else {"name": "fist", "dmg": "1d3", "bonus": 0}
                return Action(npc.entity_id, "attack",
                              getattr(self.player, "entity_id", self.player.character_id),
                              {"weapon": weapon})
        return Action(npc.entity_id, "wait")


# ============================================================
# 8. Test
# ============================================================
def make_player():
    p = PlayerCharacter("Aragorn")
    p.strength = 16
    p.dexterity = 14
    p.constitution = 15
    p.intelligence = 10
    p.wisdom = 12
    p.charisma = 8
    p.class_progression = {"Fighter": 5}
    p.bab = 5
    p.ac = 18
    p.physical_status.hp_current = 42
    p.physical_status.hp_max = 52
    p.attacks = [{"name": "Longsword", "dmg": "1d8", "bonus": 0}]
    return p


def make_goblin(name="Goblin"):
    g = Entity(name, entity_type="enemy")
    g.abilities = {"STR": 11, "DEX": 13, "CON": 12, "INT": 8, "WIS": 8, "CHA": 6}
    g.hp = {"current": 12, "max": 12}
    g.ac = 15
    g.bab = 1
    g.attacks = [{"name": "Shortsword", "dmg": "1d6", "bonus": 0}]
    g.ai_profile = {"disposition": "hostile", "aggression": 0.8, "goals": ["kill the player"]}
    return g


def run_test():
    random.seed(42)

    scene = Scene("tavern_brawl", "A fight breaks out in the tavern.", "tavern_interior")
    scene.environment = {"light": "dim", "terrain": "normal", "hazards": ["slippery floor"]}

    player = make_player()
    goblin_a = make_goblin("Goblin A")
    goblin_b = make_goblin("Goblin B")

    gm = GameManager(scene, player)
    scene.add_entity(goblin_a)
    scene.add_entity(goblin_b)

    gm.roll_initiative()
    print("\n=== INITIATIVE ===")
    for eid in scene.initiative_order:
        e = scene.entities[eid]
        print(f"  {e.initiative:2d}  {e}")

    print("\n=== ROUND 1 ===")
    for _ in range(len(scene.initiative_order)):
        current = gm.current_actor()
        print(f"\n--- {current.name}'s turn (round {scene.round}) ---")

        if current is player:
            targets = [e for e in scene.present_entities()
                       if e.ai_profile and e.ai_profile.get("disposition") == "hostile"]
            if targets:
                action = Action(player.entity_id, "attack", targets[0].entity_id,
                                {"weapon": player.attacks[0]})
            else:
                action = Action(player.entity_id, "wait")
        else:
            action = gm.choose_npc_action(current)

        print(f"  action: {action}")
        result = gm.resolve_action(action)
        print(f"  result: {result}")
        cur, mx = get_hp(player)
        print(f"  player HP: {cur}/{mx}  alive={player.is_alive}")

        gm.next_turn()

    print("\n=== EVENT LOG ===")
    for ev in scene.recent_events:
        print(f"  {ev}")

    print("\n=== FINAL STATE ===")
    for e in scene.entities.values():
        cur, mx = get_hp(e)
        print(f"  <{e.entity_type} {e.name} HP {cur}/{mx} AC {e.ac}>  "
              f"alive={e.is_alive}  conditions={get_conditions(e)}")


if __name__ == "__main__":
    run_test()