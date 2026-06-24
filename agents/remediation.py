"""
agents/remediation.py
Applies Claude-generated patches to kubernetes.
Verifies the fix worked by watching pod status.
"""

import time


def remediate(pod_name: str, patch: dict, namespace: str = "default", timeout: int = 60) -> dict:
    """
    Apply a patch to a pod and verify it fixed the issue.
    Uses real k8s client if available, falls back to mock.
    """

    try:
        from tools.k8s_client import apply_patch, watch_pod
    except Exception:
        from tools.mock_k8s import apply_patch, watch_pod

    if not patch:
        return {"success": False, "status": "no_patch", "message": "No patch provided"}

    print(f"[REMEDIATION] Applying patch to {pod_name}...")

    try:
        applied = apply_patch(pod_name, patch, namespace)
    except TypeError:
        applied = apply_patch(pod_name, patch)

    if not applied:
        return {"success": False, "status": "patch_failed", "message": "Failed to apply patch"}

    print(f"[REMEDIATION] Patch applied. Watching pod recovery...")
    time.sleep(5)

    try:
        new_status = watch_pod(pod_name, namespace, timeout=timeout)
    except TypeError:
        new_status = watch_pod(pod_name, timeout=timeout)

    success = new_status in ["Running", "Succeeded"]

    result = {
        "success": success,
        "status": new_status,
        "patch_applied": patch,
        "message": (
            f"Pod {pod_name} recovered successfully"
            if success
            else f"Pod {pod_name} still failing: {new_status}"
        )
    }

    if success:
        print(f"[REMEDIATION] ✅ {pod_name} is Running!")
    else:
        print(f"[REMEDIATION] ❌ {pod_name} still failing: {new_status}")

    return result