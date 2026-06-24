"""
agents/watcher.py
Watches Kubernetes cluster 24/7.
Auto-triggers the agent pipeline when a pod fails.
"""

import time
import asyncio
from datetime import datetime
from kubernetes import client, config, watch
from tools.k8s_client import list_failing_pods, get_pod_status
from core.orchestrator import run

# pods already being handled — prevents duplicate triggers
active_incidents = set()

WATCHED_STATUSES = [
    "CrashLoopBackOff",
    "ImagePullBackOff",
    "ErrImagePull",
    "OOMKilled",
    "Error"
]


def start_watcher(namespace: str = "default", cluster_id: str = "civo-cluster"):
    """
    Watch Kubernetes events in real time.
    Auto-triggers the agent pipeline when a pod fails.
    """
    config.load_kube_config()
    v1 = client.CoreV1Api()
    w = watch.Watch()

    print(f"\n{'='*60}")
    print(f"👀 WATCHER: Monitoring namespace '{namespace}'")
    print(f"   Cluster: {cluster_id}")
    print(f"   Started: {datetime.now().isoformat()}")
    print(f"   Watching for: {', '.join(WATCHED_STATUSES)}")
    print(f"{'='*60}\n")

    try:
        for event in w.stream(
            v1.list_namespaced_pod,
            namespace=namespace,
            timeout_seconds=0  # watch forever
        ):
            pod = event["object"]
            event_type = event["type"]  # ADDED, MODIFIED, DELETED
            pod_name = pod.metadata.name

            # skip deleted pods
            if event_type == "DELETED":
                active_incidents.discard(pod_name)
                continue

            # get current status
            status = _get_pod_failure_reason(pod)

            if status and status in WATCHED_STATUSES:
                # already handling this pod?
                if pod_name in active_incidents:
                    continue

                print(f"\n[WATCHER] 🔴 Detected: {pod_name} → {status}")
                active_incidents.add(pod_name)

                # trigger the agent pipeline
                _trigger_pipeline(pod_name, status, cluster_id, namespace)

    except KeyboardInterrupt:
        print("\n[WATCHER] Stopped by user")
    except Exception as e:
        print(f"[WATCHER] Error: {e}")
        print("[WATCHER] Restarting in 5 seconds...")
        time.sleep(5)
        start_watcher(namespace, cluster_id)


def _get_pod_failure_reason(pod) -> str | None:
    """Extract the failure reason from a pod object."""
    if not pod.status:
        return None

    # check container statuses
    if pod.status.container_statuses:
        for cs in pod.status.container_statuses:
            if cs.state and cs.state.waiting:
                reason = cs.state.waiting.reason
                if reason in WATCHED_STATUSES:
                    return reason
            if cs.state and cs.state.terminated:
                if cs.state.terminated.exit_code != 0:
                    return "Error"

    # check init container statuses
    if pod.status.init_container_statuses:
        for cs in pod.status.init_container_statuses:
            if cs.state and cs.state.waiting:
                reason = cs.state.waiting.reason
                if reason in WATCHED_STATUSES:
                    return reason

    return None


def _trigger_pipeline(pod_name: str, status: str, cluster_id: str, namespace: str):
    """Trigger the full agent pipeline for a failing pod."""
    print(f"[WATCHER] Triggering pipeline for {pod_name}...")

    try:
        result = run(
            pod_name=pod_name,
            trigger="auto",
            cluster_id=cluster_id,
            namespace=namespace
        )

        if result["resolved"]:
            print(f"[WATCHER] ✅ {pod_name} resolved automatically")
        else:
            print(f"[WATCHER] ⚠️  {pod_name} escalated to on-call engineer")

    except Exception as e:
        print(f"[WATCHER] Pipeline error for {pod_name}: {e}")
    finally:
        # remove from active after pipeline completes
        active_incidents.discard(pod_name)


def scan_existing_failures(namespace: str = "default", cluster_id: str = "civo-cluster"):
    """
    On startup, scan for pods that are already failing.
    Handles failures that happened before the watcher started.
    """
    print("[WATCHER] Scanning for existing failures...")
    failing = list_failing_pods(namespace)

    if not failing:
        print("[WATCHER] No existing failures found")
        return

    print(f"[WATCHER] Found {len(failing)} failing pod(s)")
    for pod in failing:
        pod_name = pod["name"]
        status = pod["status"]
        print(f"[WATCHER] Found existing failure: {pod_name} → {status}")
        active_incidents.add(pod_name)
        _trigger_pipeline(pod_name, status, cluster_id, namespace)


if __name__ == "__main__":
    import os
    cluster_id = os.getenv("CLUSTER_ID", "civo-cluster")
    namespace = os.getenv("NAMESPACE", "default")

    # first scan for existing failures
    scan_existing_failures(namespace, cluster_id)

    # then start watching for new ones
    start_watcher(namespace, cluster_id)
    