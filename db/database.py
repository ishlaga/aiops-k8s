"""
db/database.py
Talks to Supabase using plain HTTP requests.
No SDK needed — works on any Python 3.12 install.
"""

import os
import requests
from datetime import datetime
from dotenv import load_dotenv

load_dotenv()

SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_KEY = os.getenv("SUPABASE_SECRET_KEY")

if not SUPABASE_URL or not SUPABASE_KEY:
    raise ValueError("Missing SUPABASE_URL or SUPABASE_SECRET_KEY in .env")

HEADERS = {
    "apikey": SUPABASE_KEY,
    "Authorization": f"Bearer {SUPABASE_KEY}",
    "Content-Type": "application/json",
    "Prefer": "return=representation"
}

def _url(table):
    return f"{SUPABASE_URL}/rest/v1/{table}"

def _insert(table, data):
    r = requests.post(_url(table), json=data, headers=HEADERS)
    r.raise_for_status()
    return r.json()[0]

def _update(table, data, match_col, match_val):
    r = requests.patch(
        f"{_url(table)}?{match_col}=eq.{match_val}",
        json=data, headers=HEADERS
    )
    r.raise_for_status()
    return r.json()[0]

def _select(table, filters="", order="", limit=50):
    params = []
    if filters:
        params.append(filters)
    if order:
        params.append(f"order={order}")
    params.append(f"limit={limit}")
    url = f"{_url(table)}?{'&'.join(params)}"


# ── Clusters ──────────────────────────────────────────────────

def get_or_create_cluster(name: str, kubeconfig_path: str = "~/.kube/config") -> dict:
    result = _select("clusters", filters=f"name=eq.{name}")
    if result:
        return result[0]
    cluster = _insert("clusters", {
        "name": name,
        "kubeconfig_path": kubeconfig_path,
        "connected_at": datetime.now().isoformat()
    })
    print(f"[DB] Registered cluster: {name}")
    return cluster


# ── Incidents ─────────────────────────────────────────────────

def create_incident(pod_name, cluster_id, error_type, trigger="auto", namespace="default") -> dict:
    incident = _insert("incidents", {
        "pod_name": pod_name,
        "cluster_id": cluster_id,
        "error_type": error_type,
        "trigger": trigger,
        "namespace": namespace,
        "status": "investigating",
        "detected_at": datetime.now().isoformat()
    })
    print(f"[DB] Created incident: {pod_name} ({incident['id']})")
    return incident


def update_incident_resolved(incident_id, root_cause, attempts_needed) -> dict:
    result = _update("incidents", {
        "status": "resolved",
        "final_root_cause": root_cause,
        "attempts_needed": attempts_needed,
        "resolved_at": datetime.now().isoformat()
    }, "id", incident_id)
    print(f"[DB] Incident resolved: {incident_id}")
    return result


def update_incident_escalated(incident_id) -> dict:
    result = _update("incidents", {
        "status": "escalated",
        "resolved_at": datetime.now().isoformat()
    }, "id", incident_id)
    print(f"[DB] Incident escalated: {incident_id}")
    return result


def get_active_incident(pod_name, cluster_id) -> dict | None:
    result = _select("incidents", filters=f"pod_name=eq.{pod_name}&cluster_id=eq.{cluster_id}&status=eq.investigating")
    return result[0] if result else None


def get_all_incidents(limit=50) -> list:
    return _select("incidents", order="detected_at.desc", limit=limit)


def get_past_incidents(cluster_id, error_type, limit=3) -> list:
    return _select("incidents", filters=f"cluster_id=eq.{cluster_id}&error_type=eq.{error_type}&status=eq.resolved", order="detected_at.desc", limit=limit)


# ── Attempts ──────────────────────────────────────────────────

def save_attempt(incident_id, attempt_number, root_cause, confidence, patch, result) -> dict:
    data = _insert("attempts", {
        "incident_id": incident_id,
        "attempt_number": attempt_number,
        "root_cause": root_cause,
        "confidence": confidence,
        "patch": patch,
        "result": result,
        "timestamp": datetime.now().isoformat()
    })
    print(f"[DB] Saved attempt {attempt_number}: {result}")
    return data


# ── Reports ───────────────────────────────────────────────────

def save_report(incident_id, summary, prevention) -> dict:
    data = _insert("reports", {
        "incident_id": incident_id,
        "summary": summary,
        "prevention": prevention,
        "generated_at": datetime.now().isoformat()
    })
    print(f"[DB] Saved report for incident {incident_id}")
    return data


def get_report(incident_id) -> dict | None:
    result = _select("reports", filters=f"incident_id=eq.{incident_id}")
    return result[0] if result else None


# ── Quick test ────────────────────────────────────────────────
if __name__ == "__main__":
    print("Testing Supabase connection...\n")

    cluster = get_or_create_cluster("test-cluster")
    print(f"Cluster: {cluster['id']}")

    incident = create_incident(
        pod_name="payment-service",
        cluster_id=cluster["id"],
        error_type="CrashLoopBackOff",
        trigger="manual"
    )
    print(f"Incident: {incident['id']}")

    save_attempt(
        incident_id=incident["id"],
        attempt_number=1,
        root_cause="Memory limit too low",
        confidence=87,
        patch={"memory": "256Mi"},
        result="failed"
    )

    update_incident_resolved(incident["id"], "Memory limit too low", 2)

    save_report(
        incident_id=incident["id"],
        summary="Pod crashed due to OOMKill. Fixed by bumping memory to 256Mi.",
        prevention="Always set memory limits above 256Mi for production services."
    )

    print("\n✅ Supabase working correctly!")