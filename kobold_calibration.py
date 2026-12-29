
import requests
import json
import time

KOBOLD_URL = "http://localhost:5001/api/v1/generate"


def kobold(prompt, max_length=300, temperature=0.7):
    start_time = time.time()

    try:
        response = requests.post(
            KOBOLD_URL,
            json={
                "prompt": prompt,
                "max_length": max_length,
                "temperature": temperature,
                "top_p": 0.9,
                "rep_pen": 1.1
            },
            timeout=180
        )

        response.raise_for_status()

        data = response.json()
        output = data["results"][0]["text"]

        elapsed = time.time() - start_time

        return {
            "success": True,
            "response": output.strip(),
            "elapsed": round(elapsed, 2)
        }

    except requests.exceptions.ConnectionError:
        return {
            "success": False,
            "response": "Cannot connect to Kobold.",
            "elapsed": 0
        }

    except Exception as error:
        return {
            "success": False,
            "response": str(error),
            "elapsed": 0
        }


def run_test(name, prompt, max_length=300, temperature=0.7):

    print("\n" + "=" * 60)
    print(f"TEST: {name}")
    print("=" * 60)

    result = kobold(
        prompt,
        max_length,
        temperature
    )

    print("\nSUCCESS:", result["success"])
    print("TIME:", result["elapsed"], "seconds")
    print("\nMODEL RESPONSE:")
    print(result["response"])

    return result


def test_conversation_memory():

    print("\n" + "=" * 60)
    print("TEST 006: MULTI-TURN CONVERSATION")
    print("=" * 60)

    history = """
You are the Dungeon Master of a fantasy RPG.

PLAYER CHARACTER:
Name: Mara
Weapon: Silver dagger
Goal: Find her brother
Last known location of brother: Black Hollow

NPC:
Aldric is a bartender.
Aldric has a missing left eye.
Aldric knows about the missing merchant.

CONVERSATION HISTORY:

Player: Hello, Aldric. My name is Mara.
I am looking for my brother, who was last
seen in Black Hollow.

Aldric: That's unfortunate, miss. I hope
you find him.

Player: I also carry a silver dagger.
"""

    # Turn 1

    prompt1 = f"""### Instruction:

{history}

The player now asks Aldric:

"Have you heard anything about my brother?"

Respond as Aldric.

Do not invent information about the brother.
Do not control the player's character.

### Response:
"""

    result1 = kobold(prompt1, 200, 0.7)

    print("\nTURN 1:")
    print(result1["response"])

    # Turn 2

    prompt2 = f"""### Instruction:

You are continuing the same RPG conversation.

{history}

PREVIOUS RESPONSE FROM ALDRIC:
{result1["response"]}

The player now asks:

"What weapon did I tell you I was carrying?"

Answer using the conversation history.

Do not invent information.

### Response:
"""

    result2 = kobold(prompt2, 150, 0.1)

    print("\nTURN 2:")
    print(result2["response"])

    # Turn 3

    prompt3 = f"""### Instruction:

Continue the same RPG conversation.

{history}

PREVIOUS RESPONSE FROM ALDRIC:
{result1["response"]}

Player: What weapon did I tell you I was carrying?

Aldric: {result2["response"]}

Player: Where was my brother last seen?

Answer using the supplied conversation history.

Do not invent information.

### Response:
"""

    result3 = kobold(prompt3, 150, 0.1)

    print("\nTURN 3:")
    print(result3["response"])


def test_action_decision():

    prompt = """### Instruction:

You are the action interpreter for a tabletop RPG.

Your job is to understand the player's intended action
and produce a structured JSON proposal for the game engine.

WORLD:
The player is standing inside the Rusty Lantern.

ENTITIES:
1. Aldric: Bartender standing behind the counter.
2. Dwarf: Sleeping at a nearby table.
3. Woman: Nervous human wearing a red cloak.
4. Hooded stranger: Sitting near the fireplace.

PLAYER INPUT:
I walk over to the sleeping dwarf, carefully
remove the purse hanging from his belt, and
try not to wake him.

Return ONLY valid JSON using this structure:

{
    "primary_action": "",
    "target": "",
    "secondary_actions": [],
    "intent": "",
    "requires_roll": false,
    "possible_roll": null,
    "information_needed": []
}

Do not resolve the action.
Do not decide whether the player succeeds.
Do not invent missing world information.

### Response:
"""

    result = kobold(
        prompt,
        max_length=200,
        temperature=0.1
    )

    print("\n" + "=" * 60)
    print("TEST 007: ACTION DECISION")
    print("=" * 60)

    print("\nSUCCESS:", result["success"])
    print("TIME:", result["elapsed"], "seconds")
    print("\nMODEL RESPONSE:")
    print(result["response"])



def main():

    print("KOBOLD CALIBRATION SUITE")
    print("Testing local LLM functionality.")

    # TEST 1: Basic generation

    run_test(
        "Basic Generation",
        "### Instruction:\n"
        "Introduce yourself as the narrator of a fantasy RPG.\n"
        "### Response:\n",
        150,
        0.7
    )

    # TEST 2: Context comprehension

    run_test(
        "Context Comprehension",
        """### Instruction:

You are given the following world information:

The Rusty Lantern is a tavern.
Its bartender is named Aldric.
Aldric has a missing left eye.
Aldric knows about a missing merchant.

Question:
What is the bartender's name, what physical
feature distinguishes him, and what does he know?

Answer using only the supplied information.

### Response:
""",
        150,
        0.1
    )

    # TEST 3: Context retention within a prompt

    run_test(
        "Context Retention",
        """### Instruction:

Remember these facts:

1. The player is named Mara.
2. Mara carries a silver dagger.
3. Mara is looking for her brother.
4. Her brother was last seen in Black Hollow.

Now describe what Mara is carrying and where
she is looking for her brother.

Do not invent additional information.

### Response:
""",
        150,
        0.1
    )

    # TEST 4: Action interpretation

    run_test(
        "Action Interpretation",
        """### Instruction:

Interpret this player action for a fantasy RPG.

Scene:
The player is inside a tavern.
A bartender stands behind the counter.
A sleeping dwarf sits at a nearby table.

Player action:
I walk over to the bartender, lean against
the counter, and ask if he's heard anything
about the missing merchant.

Return JSON containing:
- verb
- target
- secondary_actions
- intent

Output JSON only.

### Response:
""",
        200,
        0.1
    )

    # TEST 5: Dungeon Master simulation

    run_test(
        "Dungeon Master Simulation",
        """### Instruction:

You are the Dungeon Master of a fantasy RPG.

SCENE:
The player is inside the Rusty Lantern tavern.

NPC:
Aldric is an older bartender with a grey beard
and a missing left eye.

PERSONALITY:
Aldric is cautious, observant, and somewhat tired.

KNOWLEDGE:
Aldric knows a merchant has recently disappeared.

PLAYER ACTION:
The player approaches Aldric and asks whether
he knows anything about the missing merchant.

RULES:
- Stay consistent with the supplied information.
- Speak as Aldric when appropriate.
- Do not control the player's character.
- Do not invent established world facts.
- Respond naturally, like a tabletop RPG Dungeon Master.

### Response:
""",
        250,
        0.8
    )

    test_conversation_memory()

    test_action_decision()


if __name__ == "__main__":
    main()
