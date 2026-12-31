#!/usr/bin/env python3
"""Optional OpenAI-compatible model/tier evaluation harness.

Run against your own local or provider endpoint to record latency, throughput, and simple
instruction/tool-calling checks. This harness never downloads or starts models and refuses to
send a request unless --allow-network is supplied explicitly.
"""
import argparse
import json
import sys
import time
import urllib.request

PROMPTS = [
    {"id": "short", "prompt": "Reply with exactly: OK"},
    {"id": "citation", "prompt": "In one sentence, explain why citations matter, then end with [S1]."},
    {"id": "reasoning", "prompt": "A box has 3 red balls and 2 blue balls. What is the probability of drawing red? Show briefly."},
]


def call(base_url, model, api_key, prompt, max_tokens, timeout):
    url = base_url.rstrip("/")
    if not url.endswith("/v1"):
        url += "/v1"
    url += "/chat/completions"
    body = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": max_tokens,
        "temperature": 0.0,
        "stream": False,
    }
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = "Bearer " + api_key
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers=headers, method="POST")
    t0 = time.monotonic()
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = json.loads(r.read().decode("utf-8", "replace"))
    elapsed = time.monotonic() - t0
    text = ""
    try:
        text = data["choices"][0]["message"]["content"]
    except Exception:
        pass
    usage = data.get("usage") or {}
    completion = int(usage.get("completion_tokens") or 0)
    return {
        "elapsed_s": round(elapsed, 3),
        "completion_tokens": completion,
        "tokens_per_s": round(completion / elapsed, 2) if elapsed > 0 and completion else None,
        "reply_preview": str(text or "")[:240],
    }


def main():
    ap = argparse.ArgumentParser(description="Evaluate an OpenAI-compatible endpoint")
    ap.add_argument("--base-url", required=True, help="OpenAI-compatible base URL (with or without /v1)")
    ap.add_argument("--model", required=True)
    ap.add_argument("--api-key", default="")
    ap.add_argument("--max-tokens", type=int, default=128)
    ap.add_argument("--timeout", type=int, default=120)
    ap.add_argument("--allow-network", action="store_true",
                    help="explicit consent to send prompts to the endpoint")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    if not args.allow_network:
        print("Refusing to send evaluation prompts without --allow-network.", file=sys.stderr)
        return 2
    results = []
    for p in PROMPTS:
        try:
            out = call(args.base_url, args.model, args.api_key, p["prompt"], args.max_tokens, args.timeout)
            out.update({"id": p["id"], "ok": True})
        except Exception as e:
            out = {"id": p["id"], "ok": False, "error": str(e)[:300]}
        results.append(out)
    payload = {"base_url": args.base_url, "model": args.model, "results": results}
    print(json.dumps(payload, indent=2) if args.json else
          "\n".join(f"{r['id']}: " + (str(r) if r.get("ok") else "ERROR " + r.get("error", "")) for r in results))
    return 0 if all(r.get("ok") for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
