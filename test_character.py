"""
test_character.py
Exercises Dnd35HomebrewCharacter (merged flat-identity version):
validity, progression math, combat surface, damage/heal, save/load round-trip,
old-save migration, equipment, status/summary.

Run from project root:  python test_character.py
"""

import os
import sys
import json

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from models.character.dnd35homebrew.character import Dnd35HomebrewCharacter


def section(title):
    print(f"\n{'=' * 60}\n{title}\n{'=' * 60}")


def test_construction_and_validity():
    section("1. Construction + validity gate + flat identity")
    c = Dnd35HomebrewCharacter("Testy")
    print(f"  fresh abilities: STR={c.strength} DEX={c.dexterity} ...")
    print(f"  has identity object? {hasattr(c, 'identity')} (should be False)")
    print(f"  has full_name attr?  {hasattr(c, 'full_name')} (should be False)")
    print(f"  flat identity fields: race={c.race!r} alignment={c.alignment!r} "
          f"first_name={c.first_name!r} aliases={c.aliases!r}")

    assert not hasattr(c, "identity"), "identity object should be gone"
    assert not hasattr(c, "full_name"), "full_name should not exist"

    valid, problems = c.validate()
    print(f"  validate() on fresh sheet -> valid={valid}")
    for p in problems:
        print(f"    - {p}")
    assert not valid, "fresh sheet should be invalid"
    assert any("STR" in p for p in problems), "should complain about STR"

    # Fill it out
    for k, v in [("STR", 16), ("DEX", 14), ("CON", 15),
                 ("INT", 10), ("WIS", 12), ("CHA", 8)]:
        c.set_ability(k, v)
    c.class_progression["Fighter"] = 5
    c.hp_max = 52
    c.hp_current = 42
    c.first_name = "Aragorn"
    c.last_name = "Elessar"
    c.aliases = ["Strider"]
    c.race = "Human"
    c.alignment = "Neutral Good"

    valid, problems = c.validate()
    print(f"  validate() after filling out -> valid={valid}")
    for p in problems:
        print(f"    - {p}")
    if not valid:
        print("  (expected if CSVs are missing — see section 2)")
    return c


def test_progression_math(c):
    section("2. Progression math (CSV lookup)")
    try:
        bab = c.get_base_attack_bonus()
        print(f"  Fighter 5 BAB = {bab}  (SRD: +5)")
    except Exception as e:
        print(f"  BAB FAILED: {e}")
        bab = None

    for save in ("fort", "ref", "will"):
        try:
            st = c.get_saving_throw(save)
            print(f"  {save}: base={st['base_bonus']} + "
                  f"{st['ability_name']}({st['ability_score']}) mod={st['ability_modifier']} "
                  f"= {st['total_bonus']}")
        except Exception as e:
            print(f"  {save} FAILED: {e}")
    return bab


def test_combat_surface(c):
    section("3. Combat surface properties")
    print(f"  ac   = {c.ac}   (10 + DEX mod 2 = 12, no armor)")
    print(f"  bab  = {c.bab}")
    print(f"  attacks = {c.attacks}")

    c.equip({"name": "Longsword", "dmg": "1d8", "bonus": 0}, "right_hand")
    print(f"  after equip: attacks = {c.attacks}")
    assert any(a["name"] == "Longsword" for a in c.attacks), "equip not reflected"
    return c


def test_damage_and_heal(c):
    section("4. damage() / heal()")
    start = c.hp_current
    print(f"  start HP = {start}/{c.hp_max}")

    c.damage(8)
    print(f"  after damage(8): HP = {c.hp_current}/{c.hp_max}  "
          f"conditions={c.conditions}")
    assert c.hp_current == start - 8

    c.damage(20)
    print(f"  after damage(20): HP = {c.hp_current}/{c.hp_max}  "
          f"conditions={c.conditions}")
    assert "wounded" in c.conditions, "should be wounded below half"

    # Temp HP absorbs
    c.physical_status.temp_health = 10
    pool_before = c.physical_status.current_health
    effective_before = c.hp_current
    c.damage(6)
    print(f"  temp HP 10, damage(6): HP = {c.hp_current}  "
          f"temp = {c.physical_status.temp_health}")
    assert c.physical_status.temp_health == 4, "temp HP should absorb first"
    assert c.physical_status.current_health == pool_before, \
        "current_health pool should not change while temp absorbs"
    assert c.hp_current == effective_before - 6, \
        "effective HP should drop by the damage amount"

    # Kill
    c.damage(1000)
    print(f"  after damage(1000): HP = {c.hp_current}  alive={c.is_alive}  "
          f"conditions={c.conditions}")
    assert not c.is_alive
    assert "dying" in c.conditions

    # Heal back
    c.heal(20)
    print(f"  after heal(20): HP = {c.hp_current}  alive={c.is_alive}  "
          f"conditions={c.conditions}")
    assert c.hp_current == 10, "heal from -10 floor by 20 -> 10"
    assert c.is_alive
    assert "dying" not in c.conditions


def test_save_load(c):
    section("5. Save / load round-trip + flat fields")
    path = os.path.join(HERE, "_testy_save.json")
    if os.path.exists(path):
        os.remove(path)

    c.save_to_json(path)
    print(f"  saved to {path}")
    with open(path, encoding="utf-8") as f:
        raw = json.load(f)
    print(f"  JSON keys: {sorted(raw.keys())[:8]} ... ({len(raw)} total)")
    print(f"  'identity' in JSON? {'identity' in raw} (should be False)")
    print(f"  'full_name' in JSON? {'full_name' in raw} (should be False)")
    print(f"  race in JSON? {raw.get('race')!r}  aliases: {raw.get('aliases')!r}")

    loaded = Dnd35HomebrewCharacter.from_json(path)
    print(f"  loaded: name={loaded.name} STR={loaded.strength} "
          f"race={loaded.race} aliases={loaded.aliases}")
    print(f"  loaded hp: {loaded.hp_current}/{loaded.hp_max}")
    print(f"  loaded physical_status is dict? "
          f"{isinstance(loaded.physical_status, dict)} (should be False)")
    print(f"  loaded conditions: {loaded.conditions}")
    print(f"  loaded attacks: {loaded.attacks}")

    assert loaded.name == c.name
    assert loaded.strength == c.strength
    assert loaded.hp_max == c.hp_max
    assert loaded.race == c.race
    assert loaded.aliases == c.aliases
    assert loaded.first_name == c.first_name
    assert loaded.last_name == c.last_name
    assert not isinstance(loaded.physical_status, dict), \
        "physical_status overwritten with dict — from_dict bug"
    assert not hasattr(loaded, "identity"), "identity object leaked back in"
    assert not hasattr(loaded, "full_name"), "full_name leaked back in"
    assert loaded.hp_current == c.hp_current
    assert "Longsword" in [a["name"] for a in loaded.attacks]

    os.remove(path)
    print("  round-trip OK")


def test_old_save_migration():
    section("6. Old-save migration (identity dict + full_name)")
    old_save = {
        "name": "",                       # empty so full_name folds in
        "full_name": "Old Hero",
        "identity": {
            "race": "Elf",
            "alignment": "Chaotic Good",
            "age": 120,
            "personality_traits": "Curious",
            "eye_colour": "green",
        },
        "strength": 12, "dexterity": 16, "constitution": 10,
        "intelligence": 14, "wisdom": 10, "charisma": 12,
        "class_progression": {"Fighter": 2},
        "physical_status": {"max_health": 20.0, "current_health": 20.0,
                            "temp_health": 0.0, "nonlethal_damage": 0.0},
        "tags": ["legacy"],
    }

    c = Dnd35HomebrewCharacter.from_dict(old_save)
    print(f"  migrated name={c.name!r} (from full_name)")
    print(f"  migrated race={c.race!r} alignment={c.alignment!r} age={c.age!r}")
    print(f"  migrated eye_colour={c.eye_colour!r} traits={c.personality_traits!r}")
    print(f"  migrated hp={c.hp_current}/{c.hp_max}  level={c.total_level()}")
    print(f"  has identity object? {hasattr(c, 'identity')} (should be False)")

    assert c.name == "Old Hero", "full_name should fold into name when name empty"
    assert c.race == "Elf"
    assert c.alignment == "Chaotic Good"
    assert c.age == 120
    assert c.eye_colour == "green"
    assert not hasattr(c, "identity")
    assert c.hp_max == 20.0
    print("  migration OK")


def test_equipment(c):
    section("7. Equipment equip / unequip")
    before = list(c.attacks)
    print(f"  before unequip: {[a['name'] for a in before]}")
    removed = c.unequip("right_hand", "Longsword")
    print(f"  unequipped: {removed}")
    print(f"  after unequip: {[a['name'] for a in c.attacks]}")

    c.equip({"name": "Dagger", "dmg": "1d4", "bonus": 1}, "left_hand")
    print(f"  after equip dagger: {[a['name'] for a in c.attacks]}")
    assert any(a["name"] == "Dagger" for a in c.attacks)


def test_status_and_summary(c):
    section("8. get_status() / to_combat_summary()")
    print(f"  status: {c.get_status()}")
    print(f"  summary: {c.to_combat_summary()}")


def main():
    c = test_construction_and_validity()
    test_progression_math(c)
    test_combat_surface(c)
    test_damage_and_heal(c)
    test_save_load(c)
    test_old_save_migration()
    test_equipment(c)
    test_status_and_summary(c)
    print("\nAll sections ran.")


if __name__ == "__main__":
    main()