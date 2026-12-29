"""
narration.py
Builds the narrator context from the engine's deterministic result,
wraps it in a ChatML request, calls KoboldCpp, and appends the
narration to the player's journal.
"""

import json
import requests

KOBOLD_URL = "http://localhost:5001/v1/chat/completions"
TOKENCOUNT_URL = "http://localhost:5001/api/extra/tokencount"

# --- request size budget ---
MAX_TOKENS_NARRATE = 100      # 2-3 sentences; ~3-5s on 7B Q4
MAX_TOKENS_DESCRIBE = 300     # scene/object descriptions
MAX_TOKENS_PARSE = 40         # JSON action blob

# --- context budget (matches --contextsize 16384 in the launcher) ---
MAX_CONTEXT_TOKENS = 16384
RESERVED_FOR_GEN = 512
SAFETY_MARGIN = 200
INPUT_TOKEN_BUDGET = MAX_CONTEXT_TOKENS - RESERVED_FOR_GEN - SAFETY_MARGIN

SYSTEM_PROMPT = (
    "You are the narrator of a D&D 3.5e text RPG. Your ONLY job is to render "
    "the exact outcome given in THIS TURN as 2-3 sentences of prose. "
    "Hard rules that you must never violate:\n"
    "- A miss (hit: false) is a miss. The attack did not connect. "
    "The weapon did not touch the target. Do not describe contact, glancing "
    "blows, near-misses that deal damage, or any physical impact.\n"
    "- A hit (hit: true) deals exactly the listed dmg. Translate the number "
    "into prose (a graze, a solid blow, a grievous wound). Do NOT state the "
    "number in the text.\n"
    "- Do NOT invent any attack, movement, dialogue, or event that is not "
    "literally present in THIS TURN's Resolution. If the Resolution says "
    "'wait', the actor waited — nothing else happened this turn.\n"
    "- Do NOT write the player's next action.\n"
    "- Refer to the player by the name and race given in PRESENT. Never call "
    "them 'you' and never change their race or class.\n"
    "- If someone is wounded or dying (HP low, conditions present), reflect that."
)

QUERY_SYSTEM_PROMPT = (
    "You are the narrator and world-state oracle of a D&D 3.5e text RPG. "
    "Answer the player's question using ONLY the facts in the supplied state. "
    "Be concise — 1-3 sentences. If the state does not contain the answer, "
    "say so plainly rather than inventing details. "
    "Do NOT start combat. Do NOT describe attacks or damage unless the "
    "question is specifically about them. Do NOT write the player's next action."
)


def _helpers():
    """Lazy import to avoid circular dependency with the combat test module."""
    from test_combat_integration import get_hp, get_conditions
    return get_hp, get_conditions


# ----------------------------------------------------------------------
# Token counting + context assembly
# ----------------------------------------------------------------------
def _tokencount(text):
    try:
        r = requests.post(TOKENCOUNT_URL, json={"prompt": text}, timeout=10)
        r.raise_for_status()
        return int(r.json().get("value", len(text) // 4))
    except Exception:
        return len(text) // 4


def _messages_tokens(messages):
    body = "\n".join(m["content"] for m in messages)
    return _tokencount(body) + 4 * len(messages) + 8


def _build_context(history, current_block, budget=INPUT_TOKEN_BUDGET):
    """Assemble [system] + rolling history + current instruction, trimming
    oldest history first if over budget."""
    messages = [{"role": "system", "content": SYSTEM_PROMPT}]
    kept = list(history or [])
    while kept:
        candidate = messages + [{"role": r, "content": c} for r, c in kept]
        candidate.append({"role": "user", "content": current_block})
        if _messages_tokens(candidate) <= budget:
            return candidate
        kept.pop(0)
    trimmed = current_block
    while trimmed and _messages_tokens(
        messages + [{"role": "user", "content": trimmed}]
    ) > budget:
        trimmed = trimmed[: int(len(trimmed) * 0.9)]
    return messages + [{"role": "user", "content": trimmed}]


# ----------------------------------------------------------------------
# Context assembly for narration
# ----------------------------------------------------------------------
def build_narration_context(scene, player, action, result):
    """Assemble everything the narrator needs for this turn into one string."""
    get_hp, get_conditions = _helpers()

    parts = []

    # --- THIS TURN FIRST: the single most important block ---
    parts.append("=== THIS TURN ===")
    names = {eid: e.name for eid, e in scene.entities.items()}
    if action is not None:
        actor_name = names.get(action.actor_id, action.actor_id[:8])
        parts.append(f"Actor: {actor_name}")
        parts.append(f"Verb: {action.verb}")
        if action.target_id:
            target_name = names.get(action.target_id, action.target_id[:8])
            parts.append(f"Target: {target_name}")
    parts.append(f"Resolution: {json.dumps(result)}")

    # --- scene ---
    parts.append("\n=== SCENE ===")
    parts.append(f"Location: {scene.location}")
    parts.append(f"Description: {scene.description}")
    env = scene.environment
    parts.append(f"Environment: light={env.get('light')}, "
                 f"terrain={env.get('terrain')}, "
                 f"hazards={env.get('hazards') or 'none'}")

    # --- present entities ---
    parts.append("\n=== PRESENT ===")
    for eid, e in scene.entities.items():
        cur, mx = get_hp(e)
        conds = get_conditions(e)
        cond_str = ", ".join(conds) if conds else "none"

        if eid == scene.player_id:
            race = getattr(e, "race", "") or ""
            classes = ""
            if hasattr(e, "class_progression") and e.class_progression:
                classes = ", ".join(
                    f"{k} {v}" for k, v in e.class_progression.items()
                )
            identity = " ".join(x for x in (race, classes) if x).strip()
            label = f"{e.name} (you" + (f", {identity}" if identity else "") + ")"
            parts.append(f"- {label}: HP {cur}/{mx}, AC {e.ac}, "
                         f"conditions: {cond_str}")
        else:
            disp = "unknown"
            if getattr(e, "ai_profile", None):
                disp = e.ai_profile.get("disposition", "unknown")
            parts.append(f"- {e.name} ({getattr(e, 'entity_type', 'npc')}, "
                         f"{disp}): HP {cur}/{mx}, AC {e.ac}, "
                         f"conditions: {cond_str}")

    # --- recent rules events ---
    parts.append("\n=== RECENT EVENTS ===")
    for ev in scene.recent_events[-6:]:
        parts.append(f"- {ev}")

    # --- recent character journal (capped) ---
    if hasattr(player, "journal") and player.journal:
        parts.append("\n=== RECENT JOURNAL ===")
        for entry in player.journal[-2:]:
            parts.append(f"- {entry}")

    return "\n".join(parts)


def _state_block(scene, player):
    """State block shared by narration and query routes."""
    get_hp, get_conditions = _helpers()
    parts = []

    parts.append("=== SCENE ===")
    parts.append(f"Location: {scene.location}")
    parts.append(f"Description: {scene.description}")
    env = scene.environment
    parts.append(f"Environment: light={env.get('light')}, "
                 f"terrain={env.get('terrain')}, "
                 f"hazards={env.get('hazards') or 'none'}")

    parts.append("\n=== PRESENT ===")
    for eid, e in scene.entities.items():
        cur, mx = get_hp(e)
        conds = get_conditions(e)
        cond_str = ", ".join(conds) if conds else "none"
        if eid == scene.player_id:
            race = getattr(e, "race", "") or ""
            classes = ""
            if hasattr(e, "class_progression") and e.class_progression:
                classes = ", ".join(
                    f"{k} {v}" for k, v in e.class_progression.items()
                )
            identity = " ".join(x for x in (race, classes) if x).strip()
            label = f"{e.name} (you" + (f", {identity}" if identity else "") + ")"
            parts.append(f"- {label}: HP {cur}/{mx}, AC {e.ac}, "
                         f"conditions: {cond_str}")
        else:
            disp = "unknown"
            if getattr(e, "ai_profile", None):
                disp = e.ai_profile.get("disposition", "unknown")
            parts.append(f"- {e.name} ({getattr(e, 'entity_type', 'npc')}, "
                         f"{disp}): HP {cur}/{mx}, AC {e.ac}, "
                         f"conditions: {cond_str}")

    parts.append("\n=== RECENT EVENTS ===")
    for ev in scene.recent_events[-6:]:
        parts.append(f"- {ev}")

    if hasattr(player, "journal") and player.journal:
        parts.append("\n=== RECENT JOURNAL ===")
        for entry in player.journal[-2:]:
            parts.append(f"- {entry}")

    return "\n".join(parts)


# ----------------------------------------------------------------------
# Prompts (system role carries the hard rules; user turn carries data)
# ----------------------------------------------------------------------
def build_narration_instruction(context, style_hint=""):
    return f"""THIS TURN (render ONLY this, nothing else):
{context}

Rewrite the outcome above as 2-3 sentences of prose following the system rules.
{style_hint}"""


def build_description_instruction(context, subject, style_hint=""):
    return f"""Write a vivid description of the subject below, 3-5 sentences.
Ground it in the scene context.
{style_hint}
=== CONTEXT ===
{context}

=== SUBJECT ===
{subject}"""


# ----------------------------------------------------------------------
# Kobold call (ChatCompletions)
# ----------------------------------------------------------------------
def kobold(messages, max_tokens=MAX_TOKENS_NARRATE, temperature=0.6, stop=None):
    payload = {
        "messages": messages,
        "max_tokens": max_tokens,
        "temperature": temperature,
        "top_p": 0.9,
        "rep_pen": 1.1,
    }
    if stop:
        payload["stop"] = stop
    try:
        r = requests.post(KOBOLD_URL, json=payload, timeout=180)
        r.raise_for_status()
        return r.json()["choices"][0]["message"]["content"].strip()
    except requests.exceptions.ConnectionError:
        print(f"[narrator] Can't reach Kobold at {KOBOLD_URL}. Is it running?")
        return ""
    except Exception as e:
        print(f"[narrator] call failed: {e}")
        return ""


# ----------------------------------------------------------------------
# Narrate one turn
# ----------------------------------------------------------------------
def narrate_turn(scene, player, action, result, history=None):
    context = build_narration_context(scene, player, action, result)
    instruction = build_narration_instruction(context)
    messages = _build_context(history, instruction)
    narration = kobold(
        messages,
        max_tokens=MAX_TOKENS_NARRATE,
        temperature=0.6,
        stop=["<|im_end|>"],
    )
    if narration and hasattr(player, "journal"):
        player.journal.append(f"[Round {scene.round}] {narration}")
        if len(player.journal) > 50:
            player.journal = player.journal[-50:]
    return narration


# ----------------------------------------------------------------------
# Answer a player question or inspection from current state
# ----------------------------------------------------------------------
def answer_query(scene, player, question, history=None):
    parts = ["=== QUESTION ===", question]
    parts.append(_state_block(scene, player))
    state_block = "\n".join(parts)

    messages = [{"role": "system", "content": QUERY_SYSTEM_PROMPT}]
    for r, c in (history or []):
        messages.append({"role": r, "content": c})
    messages.append({"role": "user", "content": state_block})

    return kobold(messages, max_tokens=120, temperature=0.3, stop=["<|im_end|>"])


# ----------------------------------------------------------------------
# Longer descriptions
# ----------------------------------------------------------------------
def narrate_description(scene, player, subject, style_hint=""):
    context = build_narration_context(scene, player, None, {"note": "description"})
    instruction = build_description_instruction(context, subject, style_hint)
    messages = _build_context([], instruction)
    return kobold(
        messages,
        max_tokens=MAX_TOKENS_DESCRIBE,
        temperature=0.8,
        stop=["<|im_end|>"],
    )