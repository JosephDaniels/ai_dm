import requests

requests.post("http://localhost:5001/v1/chat/completions", json={
    "messages": [{"role": "user", "content": "Say OK."}],
    "max_tokens": 50,
    "stop": ["<|im_end|>", "</s>"]
}).json()