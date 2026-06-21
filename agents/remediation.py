"""
remediation.py
Applies Claude-generated patches to kubernetes.
Verifies the fix worked by watching pod status.
"""

import time
from tools.mock_k8s import apply_patch, watch_pod


def remediate(pod_name: str, patch: dict, timeout: int = 30) -> dict:
    """
    Apply a patch to a pod and verify it fixed the issue.
    Returns result with success status and new pod state.
    """

    if not patch:
        return {
            "success": False,
            "status": "no_patch",
            "message": "No patch provided to apply"
        }

    print(f"[REMEDIATION] Applying patch to {pod_name}...")

    # apply the patch
    applied = apply_patch(pod_name, patch)

    if not applied:
        return {
            "success": False,
            "status": "patch_failed",
            "message": "Failed to apply patch to cluster"
        }

    print(f"[REMEDIATION] Patch applied. Watching pod recovery...")

    # wait and watch
    time.sleep(2)
    new_status = watch_pod(pod_name, timeout=timeout)

    success = new_status == "Running"

    result = {
        "success": success,
        "status": new_status,
        "patch_applied": patch,
        "message": (
            f"Pod {pod_name} recovered successfully"
            if success
            else f"Pod {pod_name} still failing after patch: {new_status}"
        )
    }

    if success:
        print(f"[REMEDIATION] ✅ {pod_name} is Running!")
    else:
        print(f"[REMEDIATION] ❌ {pod_name} still failing: {new_status}")

    return result


# ── Quick test ────────────────────────────────────────────────
if __name__ == "__main__":
    import json
    from tools.mock_k8s import reset_mock

    reset_mock()

    patch = {
        "spec": {
            "template": {
                "spec": {
                    "containers": [{
                        "name": "payment-service",
                        "resources": {
                            "limits": {"memory": "256Mi"}
                        }
                    }]
                }
            }
        }
    }

    result = remediate("payment-service", patch)
    print(json.dumps(result, indent=2))
