"""
tools/k8s_client.py
Real Kubernetes client — replaces mock_k8s.py
Same function signatures so swapping is one import change.
"""

import os
import json
from kubernetes import client, config
from kubernetes.client.rest import ApiException
from dotenv import load_dotenv

load_dotenv()

# ── Connect to cluster ────────────────────────────────────────
kubeconfig = os.getenv("KUBECONFIG", os.path.expanduser("~/.kube/config"))
config.load_kube_config(kubeconfig)

v1 = client.CoreV1Api()
apps_v1 = client.AppsV1Api()

print(f"[K8S] Connected to cluster via {kubeconfig}")


# ── Pod info ──────────────────────────────────────────────────

def get_pod_status(pod_name: str, namespace: str = "default") -> str:
    """Returns pod phase or container waiting reason."""
    try:
        pod = v1.read_namespaced_pod(name=pod_name, namespace=namespace)
        phase = pod.status.phase

        # check container statuses for more specific reason
        if pod.status.container_statuses:
            for cs in pod.status.container_statuses:
                if cs.state.waiting:
                    return cs.state.waiting.reason or phase
                if cs.state.terminated:
                    return f"Error (exit {cs.state.terminated.exit_code})"

        return phase or "Unknown"

    except ApiException as e:
        print(f"[K8S] Error getting pod status: {e}")
        return "Unknown"


def get_pod_logs(pod_name: str, namespace: str = "default", previous: bool = False) -> str:
    """Returns container logs."""
    try:
        logs = v1.read_namespaced_pod_log(
            name=pod_name,
            namespace=namespace,
            previous=previous,
            tail_lines=100
        )
        return logs or "No logs available"
    except ApiException as e:
        # try previous container logs if current fails
        if not previous:
            try:
                logs = v1.read_namespaced_pod_log(
                    name=pod_name,
                    namespace=namespace,
                    previous=True,
                    tail_lines=100
                )
                return logs or "No logs available"
            except:
                pass
        return f"Could not retrieve logs: {e.reason}"


def get_pod_events(pod_name: str, namespace: str = "default") -> str:
    """Returns kubernetes events for a pod."""
    try:
        events = v1.list_namespaced_event(
            namespace=namespace,
            field_selector=f"involvedObject.name={pod_name}"
        )
        if not events.items:
            return "No events found"

        lines = []
        for event in events.items[-10:]:  # last 10 events
            lines.append(
                f"{event.type or 'Unknown':<8} "
                f"{event.reason or 'Unknown':<20} "
                f"{event.message or ''}"
            )
        return "\n".join(lines)

    except ApiException as e:
        return f"Could not retrieve events: {e.reason}"


def get_deployment_spec(pod_name: str, namespace: str = "default") -> dict:
    """Returns the deployment spec for a pod's owner deployment."""
    try:
        # find the deployment that owns this pod
        pod = v1.read_namespaced_pod(name=pod_name, namespace=namespace)

        # get owner reference
        if pod.metadata.owner_references:
            for owner in pod.metadata.owner_references:
                if owner.kind == "ReplicaSet":
                    # get replicaset to find deployment
                    apps_v1_client = client.AppsV1Api()
                    rs = apps_v1_client.read_namespaced_replica_set(
                        name=owner.name,
                        namespace=namespace
                    )
                    if rs.metadata.owner_references:
                        for rs_owner in rs.metadata.owner_references:
                            if rs_owner.kind == "Deployment":
                                deployment = apps_v1_client.read_namespaced_deployment(
                                    name=rs_owner.name,
                                    namespace=namespace
                                )
                                return deployment.to_dict()

        # if no deployment found, return pod spec
        return pod.to_dict()

    except ApiException as e:
        print(f"[K8S] Could not get deployment spec: {e.reason}")
        return {}


# ── Apply fixes ───────────────────────────────────────────────

def apply_patch(pod_name: str, patch: dict, namespace: str = "default") -> bool:
    """
    Apply a patch to a deployment or pod.
    Tries deployment first, falls back to pod patch.
    """
    try:
        # find deployment name from pod
        pod = v1.read_namespaced_pod(name=pod_name, namespace=namespace)
        deployment_name = None

        if pod.metadata.owner_references:
            for owner in pod.metadata.owner_references:
                if owner.kind == "ReplicaSet":
                    apps_v1_client = client.AppsV1Api()
                    rs = apps_v1_client.read_namespaced_replica_set(
                        name=owner.name,
                        namespace=namespace
                    )
                    if rs.metadata.owner_references:
                        for rs_owner in rs.metadata.owner_references:
                            if rs_owner.kind == "Deployment":
                                deployment_name = rs_owner.name

        if deployment_name:
            # patch the deployment
            apps_v1_client = client.AppsV1Api()
            apps_v1_client.patch_namespaced_deployment(
                name=deployment_name,
                namespace=namespace,
                body=patch
            )
            print(f"[K8S] Patched deployment: {deployment_name}")
        else:
            # patch the pod directly
            v1.patch_namespaced_pod(
                name=pod_name,
                namespace=namespace,
                body=patch
            )
            print(f"[K8S] Patched pod: {pod_name}")

        return True

    except ApiException as e:
        print(f"[K8S] Failed to apply patch: {e.reason}")
        return False


def watch_pod(pod_name: str, namespace: str = "default", timeout: int = 60) -> str:
    """
    Watch pod status after a patch is applied.
    Returns final status after timeout.
    """
    import time

    print(f"[K8S] Watching {pod_name} for {timeout}s...")

    start = time.time()
    while time.time() - start < timeout:
        status = get_pod_status(pod_name, namespace)
        print(f"[K8S] {pod_name} status: {status}")

        if status == "Running":
            return "Running"
        if status in ["Succeeded", "Completed"]:
            return "Running"

        time.sleep(5)

    # return final status after timeout
    return get_pod_status(pod_name, namespace)


# ── Cluster overview ──────────────────────────────────────────

def list_failing_pods(namespace: str = "default") -> list:
    """Returns list of pods that are currently failing."""
    try:
        pods = v1.list_namespaced_pod(namespace=namespace)
        failing = []

        for pod in pods.items:
            phase = pod.status.phase
            reason = None

            if pod.status.container_statuses:
                for cs in pod.status.container_statuses:
                    if cs.state.waiting:
                        reason = cs.state.waiting.reason
                    elif cs.state.terminated and cs.state.terminated.exit_code != 0:
                        reason = f"Error (exit {cs.state.terminated.exit_code})"

            status = reason or phase

            if status in [
                "CrashLoopBackOff",
                "ImagePullBackOff",
                "ErrImagePull",
                "OOMKilled",
                "Error",
                "Pending"
            ]:
                failing.append({
                    "name": pod.metadata.name,
                    "namespace": namespace,
                    "status": status
                })

        return failing

    except ApiException as e:
        print(f"[K8S] Error listing pods: {e}")
        return []


def get_cluster_health(namespace: str = "default") -> dict:
    """Returns overall cluster health summary."""
    try:
        pods = v1.list_namespaced_pod(namespace=namespace)
        nodes = v1.list_node()

        total_pods = len(pods.items)
        running = sum(1 for p in pods.items if p.status.phase == "Running")
        failing = len(list_failing_pods(namespace))

        return {
            "nodes": len(nodes.items),
            "total_pods": total_pods,
            "running_pods": running,
            "failing_pods": failing,
            "healthy": failing == 0
        }

    except ApiException as e:
        return {"error": str(e)}


# ── Quick test ────────────────────────────────────────────────
if __name__ == "__main__":
    print("Testing real k8s connection...\n")

    print("Cluster health:")
    health = get_cluster_health()
    print(health)

    print("\nFailing pods:")
    failing = list_failing_pods()
    for pod in failing:
        print(f"  {pod['name']} → {pod['status']}")

    if failing:
        pod_name = failing[0]["name"]
        print(f"\nLogs for {pod_name}:")
        print(get_pod_logs(pod_name))
        print(f"\nEvents for {pod_name}:")
        print(get_pod_events(pod_name))