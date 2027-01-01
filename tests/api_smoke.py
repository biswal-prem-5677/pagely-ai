"""Ask real questions through a running API server (CI runs this against the Docker image with the real embedding model).

    python tests/api_smoke.py pgl_your_key            # server on http://127.0.0.1:8787 with the e-commerce pack loaded"""
import json
import os
import sys
import urllib.request


def ask(question: str, key: str) -> dict:
    req = urllib.request.Request("http://127.0.0.1:8787/v1/ask", data=json.dumps({"question": question}).encode(),
                                 headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.load(r)["answer"]


def report(question: str, a: dict) -> None:
    line = f"{question} -> {a['status']}: {' '.join(a['text'].split())[:220]}"
    print(line)
    if os.getenv("GITHUB_ACTIONS"):                      # shows on the run page (and in the checks API) as a notice
        print("::notice title=Answer from the real model::" + line.replace("%", "%25"))


if __name__ == "__main__":
    key = sys.argv[1]
    a = ask("How long does standard delivery take?", key)
    report("How long does standard delivery take?", a)
    assert a["status"] == "answered" and "3-7" in a["text"], "the basic question must be answered from the shipping policy"
    # Reported, not asserted: how the real embedding model behaves on Hinglish, Hindi and an out-of-scope question
    for q in ("Standard delivery mein kitne din lagte hain?", "डिलीवरी में कितने दिन लगते हैं?", "Do you ship to Japan?", "What is the capital of France?"):
        report(q, ask(q, key))
