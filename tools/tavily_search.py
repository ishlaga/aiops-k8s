"""
tavily_search.py
Searches the web for known kubernetes error solutions.
Uses plain requests — no SDK needed.
"""

import os
import requests
from dotenv import load_dotenv

load_dotenv()

TAVILY_KEY = os.getenv("TAVILY_API_KEY")
TAVILY_URL = "https://api.tavily.com/search"


def search_error(error_type: str, logs: str = "") -> str:
    query = f"kubernetes {error_type} fix solution 2024"

    if "OOMKilled" in logs or "OOMKill" in logs:
        query = "kubernetes OOMKilled pod memory limit fix"
    elif "ImagePullBackOff" in logs or "ErrImagePull" in logs:
        query = "kubernetes ImagePullBackOff fix invalid image tag"
    elif "DATABASE_URL" in logs or "environment variable" in logs.lower():
        query = "kubernetes CrashLoopBackOff missing environment variable fix"
    elif "CrashLoopBackOff" in logs:
        query = f"kubernetes CrashLoopBackOff {error_type} root cause fix"

    print(f"[TAVILY] Searching: {query}")

    try:
        response = requests.post(TAVILY_URL, json={
            "api_key": TAVILY_KEY,
            "query": query,
            "search_depth": "advanced",
            "max_results": 3,
            "include_answer": True
        })
        response.raise_for_status()
        data = response.json()

        formatted = []
        if data.get("answer"):
            formatted.append(f"Summary: {data['answer']}\n")
        for i, result in enumerate(data.get("results", []), 1):
            formatted.append(
                f"Source {i}: {result.get('title', 'Unknown')}\n"
                f"Content: {result.get('content', '')[:400]}\n"
            )
        return "\n".join(formatted) if formatted else "No results found."

    except Exception as e:
        print(f"[TAVILY] Search failed: {e}")
        return "Search unavailable - proceeding with log analysis only."


if __name__ == "__main__":
    print("Testing Tavily search...\n")
    result = search_error("CrashLoopBackOff", "Container exceeded memory limit OOMKilled")
    print(result)