import requests
import json
import random
import sys

KOBOLD_URL = "http://localhost:5001/v1/chat/completions"
TOKENCOUNT_URL = "http://localhost:5001/api/extra/tokencount"
DEBUG = True

MAX_CONTEXT_TOKENS = 16384
RESERVED_FOR_GEN = 512
SAFETY_MARGIN = 200
INPUT_TOKEN_BUDGET = MAX_CONTEXT_TOKENS - RESERVED_FOR_GEN - SAFETY_MARGIN  # ~15672

SYSTEM_PROMPT = (
    "You are the narrator and rules-engine of a text RPG. "
    "You are concise, concrete, and never invent events outside the supplied resolution. "
    "Never change numbers. Never write the player's next action."
)


def _tokencount(text):
    """Exact token count against the loaded model via Kobold's endpoint.
    Falls back to a rough estimate if the endpoint is unavailable."""
    try:
        r = requests.post(TOKENCOUNT_URL, json={"prompt": text}, timeout=10)
        r.raise_for_status()
        return int(r.json().get("value", len(text) // 4))
    except Exception:
        return len(text) // 4


def _messages_tokens(messages):
    body = "\n".join(m["content"] for m in messages)
    return _tokencount(body) + 4 * len(messages) + 8


def kobold(messages, max_tokens=300, temperature=0.7, stop=None):
    """Chat-completions call. `messages` is a list of {role, content} dicts."""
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
        print("\n[ERROR] Can't reach Kobold at", KOBOLD_URL)
        print("[ERROR] Is koboldcpp still running in the other terminal?")
        sys.exit(1)
    except Exception as e:
        print(f"\n[ERROR] Kobold call failed: {e}")
        return ""


def build_context(history, system_prompt, current_block, budget=INPUT_TOKEN_BUDGET):
    """Assemble a messages array that fits the token budget.
    Drops oldest history turns first, then trims current_block if still over."""
    messages = [{"role": "system", "content": system_prompt}]

    kept = list(history)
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


def llm_parse(player_input, scene, history):
    instruction = (
        "Parse the player's input into a JSON action. "
        "verb must be one of: attack, talk, move, take, use, look. "
        "Output ONLY JSON, nothing else: "
        '{"verb": "...", "target": "..."}.\n\n'
        f"Current scene: {scene}\n"
        f"Player input: {player_input}"
    )
    messages = build_context(history, SYSTEM_PROMPT, instruction)

    for attempt in range(2):
        raw = kobold(
            messages,
            max_tokens=120,
            temperature=0.1 if attempt == 0 else 0.3,
            stop=["<|im_end|>"],
        )
        start = raw.find("{")
        end = raw.rfind("}")
        if start != -1 and end != -1:
            try:
                action = json.loads(raw[start : end + 1])
                if action.get("verb") not in (
                    "attack", "talk", "move", "take", "use", "look"
                ):
                    action["verb"] = "look"
                action.setdefault("target", None)
                action.setdefault("raw", player_input)
                return action
            except json.JSONDecodeError:
                pass
        if DEBUG:
            print(f"[parse attempt {attempt + 1} failed, raw={raw!r}]")

    return {"verb": "look", "target": None, "raw": player_input}


def llm_narrate(player_input, action, result, state, history):
    instruction = (
        "Describe the outcome below in 2-3 sentences. "
        "Do NOT invent events outside the resolution. "
        "Do NOT change any numbers. Do NOT write the player's next action.\n\n"
        f"Player action: {player_input}\n"
        f"Parsed action: {json.dumps(action)}\n"
        f"Resolution: {json.dumps(result)}\n"
        f"Current state: {json.dumps(state)}"
    )
    messages = build_context(history, SYSTEM_PROMPT, instruction)
    return kobold(messages, max_tokens=200, temperature=0.8, stop=["<|im_end|>"])


def resolve(action, state):
    verb = action.get("verb", "look")
    if verb == "attack":
        roll = random.randint(1, 20)
        hit = roll >= 12
        dmg = random.randint(3, 8) if hit else 0
        return {
            "verb": "attack",
            "roll": roll,
            "hit": hit,
            "dmg": dmg,
            "deltas": {"hp": -dmg} if hit else {},
        }
    if verb == "move":
        return {"verb": "move", "success": True, "deltas": {}}
    if verb == "talk":
        return {"verb": "talk", "npc": action.get("target"), "deltas": {}}
    if verb == "take":
        item = action.get("target", "something")
        return {"verb": "take", "item": item, "deltas": {}}
    if verb == "use":
        item = action.get("target", "something")
        return {"verb": "use", "item": item, "deltas": {}}
    return {"verb": verb, "deltas": {}}


def apply_deltas(state, deltas):
    for k, v in deltas.items():
        if k in state:
            state[k] += v


def main():
    state = {"hp": 100, "location": "tavern", "inventory": [], "flags": {}}
    scene = "You stand at the tavern door. Noise spills out."
    history = []

    print("Text RPG — type an action, or 'quit' to exit.\n")

    while state["hp"] > 0:
        print(f"\n{scene}\n")
        player_input = input("> ").strip()
        if not player_input:
            continue
        if player_input.lower() in ("quit", "exit"):
            break

        action = llm_parse(player_input, scene, history)
        if DEBUG:
            print(f"[parsed: {action}]")

        result = resolve(action, state)
        apply_deltas(state, result["deltas"])
        if DEBUG:
            print(f"[result: {result}]")

        scene = llm_narrate(player_input, action, result, state, history)

        history.append(
            ("user", f"{player_input}\n[parsed: {json.dumps(action)}]\n[result: {json.dumps(result)}]")
        )
        history.append(("assistant", scene))

    if state["hp"] <= 0:
        print("\nYou fall.")
    else:
        print("\nGoodbye.")


if __name__ == "__main__":
    main()