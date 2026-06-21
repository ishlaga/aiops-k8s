"""
mock_k8s.py
Fake Kubernetes cluster for testing tonight.
Same function signatures as real k8s_client.py.
Swap the import on hackathon day — nothing else changes.
"""

import random
import time

# ── Scenario definitions ─────────────────────────────────────
# Each scenario simulates a different type of k8s failure.
# Change ACTIVE_SCENARIO to test different agent behaviors.

SCENARIOS = {
    "oom": {
        "pod_name": "payment-service",
        "status": "CrashLoopBackOff",
        "logs": """
2024-01-15T03:22:11Z Starting payment-service...
2024-01-15T03:22:11Z Connecting to database...
2024-01-15T03:22:12Z Fatal error: Killed
2024-01-15T03:22:12Z signal: killed (OOMKilled)
Container exceeded memory limit of 10Mi
Killed process 1 with signal 9
        """.strip(),
        "events": """
Warning  BackOff     54s   kubelet  Back-off restarting failed container payment-service
Warning  OOMKilling  55s   kubelet  Memory limit reached: Container payment-service was OOM-killed
Normal   Pulled      60s   kubelet  Successfully pulled image "payment-service:latest"
Warning  Failed      60s   kubelet  Error: failed to create containerd task: OOM
        """.strip(),
        "deployment_spec": {
            "metadata": {"name": "payment-service"},
            "spec": {
                "template": {
                    "spec": {
                        "containers": [{
                            "name": "payment-service",
                            "image": "payment-service:latest",
                            "resources": {
                                "limits": {"memory": "10Mi", "cpu": "100m"},
                                "requests": {"memory": "10Mi", "cpu": "50m"}
                            },
                            "env": [
                                {"name": "PORT", "value": "8080"},
                                {"name": "DATABASE_URL", "value": "postgres://db:5432/payments"}
                            ]
                        }]
                    }
                }
            }
        },
        "fix_hint": "memory limit too low"
    },

    "image_pull": {
        "pod_name": "auth-service",
        "status": "ImagePullBackOff",
        "logs": """
2024-01-15T03:22:11Z Pulling image "auth-service:v2.broken-tag"
2024-01-15T03:22:11Z Failed to pull image "auth-service:v2.broken-tag"
Error response from daemon: manifest for auth-service:v2.broken-tag not found
        """.strip(),
        "events": """
Warning  Failed     30s   kubelet  Failed to pull image "auth-service:v2.broken-tag": rpc error
Warning  Failed     30s   kubelet  Error: ErrImagePull
Warning  BackOff    15s   kubelet  Back-off pulling image "auth-service:v2.broken-tag"
Warning  Failed     15s   kubelet  Error: ImagePullBackOff
        """.strip(),
        "deployment_spec": {
            "metadata": {"name": "auth-service"},
            "spec": {
                "template": {
                    "spec": {
                        "containers": [{
                            "name": "auth-service",
                            "image": "auth-service:v2.broken-tag",
                            "resources": {
                                "limits": {"memory": "256Mi", "cpu": "200m"}
                            },
                            "env": [
                                {"name": "JWT_SECRET", "value": "supersecret"}
                            ]
                        }]
                    }
                }
            }
        },
        "fix_hint": "image tag does not exist"
    },

    "missing_env": {
        "pod_name": "worker-service",
        "status": "CrashLoopBackOff",
        "logs": """
2024-01-15T03:22:11Z Starting worker-service...
2024-01-15T03:22:11Z Loading configuration...
2024-01-15T03:22:11Z FATAL: Required environment variable DATABASE_URL is not set
2024-01-15T03:22:11Z Error: missing required config
2024-01-15T03:22:11Z Process exited with code 1
        """.strip(),
        "events": """
Warning  BackOff    45s   kubelet  Back-off restarting failed container worker-service
Normal   Started    50s   kubelet  Started container worker-service
Normal   Pulled     50s   kubelet  Successfully pulled image "worker-service:latest"
Warning  Failed     50s   kubelet  Error: failed to start container
        """.strip(),
        "deployment_spec": {
            "metadata": {"name": "worker-service"},
            "spec": {
                "template": {
                    "spec": {
                        "containers": [{
                            "name": "worker-service",
                            "image": "worker-service:latest",
                            "resources": {
                                "limits": {"memory": "256Mi", "cpu": "200m"}
                            },
                            "env": [
                                {"name": "PORT", "value": "9090"}
                                # DATABASE_URL intentionally missing
                            ]
                        }]
                    }
                }
            }
        },
        "fix_hint": "DATABASE_URL environment variable missing"
    }
}

# ── Change this to test different scenarios ───────────────────
ACTIVE_SCENARIO = "oom"

# ── Track patch attempts for retry loop testing ───────────────
_patch_attempts = []
_attempt_count = 0


# ── Public API (same signatures as k8s_client.py) ────────────

def get_pod_status(pod_name: str) -> str:
    """Returns pod phase/reason."""
    scenario = _get_scenario(pod_name)
    return scenario["status"]


def get_pod_logs(pod_name: str, previous: bool = False) -> str:
    """Returns container logs."""
    scenario = _get_scenario(pod_name)
    return scenario["logs"]


def get_pod_events(pod_name: str) -> str:
    """Returns kubernetes events for a pod."""
    scenario = _get_scenario(pod_name)
    return scenario["events"]


def get_deployment_spec(pod_name: str) -> dict:
    """Returns the deployment spec as a dict."""
    scenario = _get_scenario(pod_name)
    return scenario["deployment_spec"]


def apply_patch(pod_name: str, patch: dict) -> bool:
    """
    Pretends to apply a patch.
    Tracks attempts so retry loop works correctly.
    First attempt always fails (to trigger retry).
    Second attempt succeeds.
    """
    global _attempt_count
    _attempt_count += 1
    _patch_attempts.append({
        "attempt": _attempt_count,
        "pod_name": pod_name,
        "patch": patch
    })

    print(f"\n[MOCK K8S] Applying patch attempt {_attempt_count} to {pod_name}")
    print(f"[MOCK K8S] Patch: {patch}\n")

    # simulate network delay
    time.sleep(1)
    return True


def watch_pod(pod_name: str, timeout: int = 30) -> str:
    """
    Watches pod after a patch is applied.
    Attempt 1 → still failing (forces retry)
    Attempt 2 → running (success)
    Attempt 3+ → running
    """
    print(f"[MOCK K8S] Watching {pod_name} for {timeout}s...")
    time.sleep(2)  # simulate watch delay

    if _attempt_count < 2:
        print(f"[MOCK K8S] Pod still failing after attempt {_attempt_count}")
        return "CrashLoopBackOff"  # first fix didn't work → retry triggers
    else:
        print(f"[MOCK K8S] Pod recovered after attempt {_attempt_count}")
        return "Running"  # second fix worked


def list_failing_pods(namespace: str = "default") -> list:
    """Returns list of pods that are currently failing."""
    scenario = SCENARIOS[ACTIVE_SCENARIO]
    return [{
        "name": scenario["pod_name"],
        "namespace": namespace,
        "status": scenario["status"]
    }]


def reset_mock():
    """Reset attempt counter between test runs."""
    global _attempt_count, _patch_attempts
    _attempt_count = 0
    _patch_attempts = []
    print("[MOCK K8S] Reset complete")


# ── Internal helpers ──────────────────────────────────────────

def _get_scenario(pod_name: str) -> dict:
    """Returns scenario matching pod name, or active scenario."""
    for scenario in SCENARIOS.values():
        if scenario["pod_name"] == pod_name:
            return scenario
    return SCENARIOS[ACTIVE_SCENARIO]


# ── Quick test ────────────────────────────────────────────────
if __name__ == "__main__":
    print("Testing mock_k8s.py...\n")

    pod = "payment-service"

    print(f"Status: {get_pod_status(pod)}")
    print(f"\nLogs:\n{get_pod_logs(pod)}")
    print(f"\nEvents:\n{get_pod_events(pod)}")
    print(f"\nDeployment spec:\n{get_deployment_spec(pod)}")

    print("\nApplying fake patch...")
    apply_patch(pod, {"spec": {"containers": [{"resources": {"limits": {"memory": "256Mi"}}}]}})

    print(f"\nWatch result: {watch_pod(pod)}")
    print("\nmock_k8s.py working correctly!")
