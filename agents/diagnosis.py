"""
diagnosis.py
Claude Sonnet 4.6 powered diagnosis agent.
Uses plain requests — no SDK needed.
"""

import os
import json
import requests
from dotenv import load_dotenv
from tools.tavily_search import search_error

load_dotenv()

ANTHROPIC_KEY = os.getenv("ANTHROPIC_API_KEY")
ANTHROPIC_URL = "https://api.anthropic.com/v1/messages"
HEADERS = {
    "x-api-key": ANTHROPIC_KEY,
    "anthropic-version": "2023-06-01",
    "content-type": "application/json"
}

SYSTEM_PROMPT = """You are an expert Kubernetes SRE with 10 years of experience debugging production failures.

You will be given pod status, logs, events, deployment spec, and web search results.

Your job:
1. Identify the exact root cause
2. Generate a minimal JSON patch to fix it
3. Provide a confidence score

CRITICAL RULES:
- Never rewrite the entire deployment spec
- Only patch what is broken
- The patch must be valid Kubernetes JSON patch format

Always respond with valid JSON in exactly this format:
{
    "root_cause": "specific description of what is wrong",
    "confidence": 85,
    "reasoning": "step by step explanation",
    "patch": {
        "spec": {
            "template": {
                "spec": {
                    "containers": [{"name": "container-name", "key": "value"}]
                }
            }
        }
    },
    "prevention": "how to prevent this in future"
}"""


def diagnose(pod_name, status, logs, events, deployment_spec, previous_attempts=[]) -> dict:
    """
    Diagnose a kubernetes failure using Claude + Tavily.
    Returns structured diagnosis with patch.
    """
    print(f"[DIAGNOSIS] Searching for known fixes for {status}...")
    search_results = search_error(status, logs)

    retry_context = ""
    if previous_attempts:
        retry_context = f"""
PREVIOUS FIX ATTEMPTS THAT FAILED:
{json.dumps(previous_attempts, indent=2)}

The above fixes did not work. Try a different approach.
Look for secondary issues that may have been missed.
"""

    prompt = f"""
Kubernetes pod is failing. Investigate and provide a fix.

POD NAME: {pod_name}
CURRENT STATUS: {status}

CONTAINER LOGS:
{logs}

KUBERNETES EVENTS:
{events}

CURRENT DEPLOYMENT SPEC:
{json.dumps(deployment_spec, indent=2, default=str)}

WEB SEARCH RESULTS:
{search_results}

{retry_context}

Respond ONLY with the JSON diagnosis. No other text.
"""

    print(f"[DIAGNOSIS] Asking Claude to diagnose {pod_name}...")

    try:
        response = requests.post(ANTHROPIC_URL, headers=HEADERS, json={
            "model": "claude-sonnet-4-6",
            "max_tokens": 1000,
            "system": [
                {
                    "type": "text",
                    "text": SYSTEM_PROMPT,
                    "cache_control": {"type": "ephemeral"}  # <-- Add this
                }
            ],
            "messages": [{"role": "user", "content": prompt}]
        })
        response.raise_for_status()
        raw = response.json()["content"][0]["text"].strip()

        if raw.startswith("```"):
            raw = raw.split("```")[1]
            if raw.startswith("json"):
                raw = raw[4:]

        result = json.loads(raw)
        print(f"[DIAGNOSIS] Root cause: {result['root_cause']}")
        print(f"[DIAGNOSIS] Confidence: {result['confidence']}%")
        return result

    except json.JSONDecodeError as e:
        print(f"[DIAGNOSIS] Failed to parse Claude response: {e}")
        return {"root_cause": "Unable to parse diagnosis", "confidence": 0, "reasoning": str(e), "patch": {}, "prevention": ""}
    except Exception as e:
        print(f"[DIAGNOSIS] API error: {e}")
        raise


if __name__ == "__main__":
    from tools.mock_k8s import get_pod_status, get_pod_logs, get_pod_events, get_deployment_spec
    pod = "payment-service"
    print(f"Testing diagnosis agent on {pod}...\n")
    result = diagnose(
        pod_name=pod,
        status=get_pod_status(pod),
        logs=get_pod_logs(pod),
        events=get_pod_events(pod),
        deployment_spec=get_deployment_spec(pod),
        previous_attempts=[]
    )
    print(f"\nFull diagnosis:")
    print(json.dumps(result, indent=2))