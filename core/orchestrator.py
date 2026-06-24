"""
core/orchestrator.py
The retry loop brain. Coordinates all agents.
Attempt → observe → re-diagnose → retry until fixed or escalate.
"""

import time
import json
from datetime import datetime
from agents.diagnosis import diagnose
from agents.remediation import remediate

MAX_ATTEMPTS = 3


def run(pod_name: str, trigger: str = "auto", cluster_id: str = "civo-cluster", namespace: str = "default") -> dict:
    """
    Main orchestration loop.
    Runs up to MAX_ATTEMPTS to fix a failing pod.
    """

    # use real k8s client if available, fall back to mock
    try:
        from tools.k8s_client import get_pod_status, get_pod_logs, get_pod_events, get_deployment_spec
        print("[ORCHESTRATOR] Using real k8s client")
    except Exception:
        from tools.mock_k8s import get_pod_status, get_pod_logs, get_pod_events, get_deployment_spec
        print("[ORCHESTRATOR] Using mock k8s client")

    print(f"\n{'='*60}")
    print(f"🔴 INCIDENT: {pod_name} is failing")
    print(f"   Trigger: {trigger} | Cluster: {cluster_id}")
    print(f"   Time: {datetime.now().isoformat()}")
    print(f"{'='*60}\n")

    # save incident to database
    incident_id = None
    try:
        from db.database import create_incident, get_or_create_cluster, update_incident_resolved, update_incident_escalated, save_attempt, save_report
        cluster = get_or_create_cluster(cluster_id)
        incident = create_incident(
            pod_name=pod_name,
            cluster_id=cluster["id"],
            error_type=get_pod_status(pod_name, namespace) if namespace else get_pod_status(pod_name),
            trigger=trigger,
            namespace=namespace
        )
        incident_id = incident["id"]
    except Exception as e:
        print(f"[ORCHESTRATOR] DB warning: {e}")

    incident_result = {
        "pod_name": pod_name,
        "cluster_id": cluster_id,
        "trigger": trigger,
        "started_at": datetime.now().isoformat(),
        "attempts": [],
        "status": "investigating",
        "resolved": False
    }

    previous_attempts = []

    for attempt_num in range(1, MAX_ATTEMPTS + 1):
        print(f"\n── Attempt {attempt_num}/{MAX_ATTEMPTS} ──────────────────────────")

        # collect evidence
        print(f"[ORCHESTRATOR] Collecting evidence from cluster...")
        try:
            status = get_pod_status(pod_name, namespace)
            logs = get_pod_logs(pod_name, namespace)
            events = get_pod_events(pod_name, namespace)
            spec = get_deployment_spec(pod_name, namespace)
        except TypeError:
            status = get_pod_status(pod_name)
            logs = get_pod_logs(pod_name)
            events = get_pod_events(pod_name)
            spec = get_deployment_spec(pod_name)

        print(f"[ORCHESTRATOR] Pod status: {status}")

        # diagnose
        print(f"[ORCHESTRATOR] Diagnosing with Claude + Tavily...")
        diagnosis = diagnose(
            pod_name=pod_name,
            status=status,
            logs=logs,
            events=events,
            deployment_spec=spec,
            previous_attempts=previous_attempts
        )

        attempt = {
            "attempt_number": attempt_num,
            "timestamp": datetime.now().isoformat(),
            "status_before": status,
            "diagnosis": diagnosis,
            "result": None
        }

        # apply fix
        print(f"[ORCHESTRATOR] Applying fix...")
        result = remediate(pod_name, diagnosis.get("patch", {}), namespace=namespace)

        attempt["result"] = result
        incident_result["attempts"].append(attempt)
        previous_attempts.append({
            "attempt": attempt_num,
            "root_cause": diagnosis.get("root_cause"),
            "patch": diagnosis.get("patch"),
            "outcome": result["status"]
        })

        # save attempt to database
        if incident_id:
            try:
                save_attempt(
                    incident_id=incident_id,
                    attempt_number=attempt_num,
                    root_cause=diagnosis.get("root_cause", ""),
                    confidence=diagnosis.get("confidence", 0),
                    patch=diagnosis.get("patch", {}),
                    result=result["status"]
                )
            except Exception as e:
                print(f"[ORCHESTRATOR] DB warning: {e}")

        # check if fixed
        if result["success"]:
            print(f"\n{'='*60}")
            print(f"✅ RESOLVED: {pod_name} is running!")
            print(f"   Fixed on attempt {attempt_num}")
            print(f"   Root cause: {diagnosis['root_cause']}")
            print(f"   Confidence: {diagnosis['confidence']}%")
            print(f"{'='*60}\n")

            incident_result["status"] = "resolved"
            incident_result["resolved"] = True
            incident_result["resolved_at"] = datetime.now().isoformat()
            incident_result["final_root_cause"] = diagnosis["root_cause"]
            incident_result["attempts_needed"] = attempt_num
            incident_result["report"] = _generate_report(incident_result)

            # save to database
            if incident_id:
                try:
                    update_incident_resolved(incident_id, diagnosis["root_cause"], attempt_num)
                    save_report(
                        incident_id=incident_id,
                        summary=incident_result["report"],
                        prevention=diagnosis.get("prevention", "")
                    )
                except Exception as e:
                    print(f"[ORCHESTRATOR] DB warning: {e}")

            return incident_result

        print(f"[ORCHESTRATOR] Fix attempt {attempt_num} failed. ", end="")
        if attempt_num < MAX_ATTEMPTS:
            print(f"Retrying with new strategy...\n")
            time.sleep(2)
        else:
            print(f"Max attempts reached.\n")

    # all attempts failed — escalate
    print(f"\n{'='*60}")
    print(f"⚠️  ESCALATING: {pod_name} could not be auto-fixed")
    print(f"   Tried {MAX_ATTEMPTS} different fixes — none worked")
    print(f"   Notifying on-call engineer...")
    print(f"{'='*60}\n")

    incident_result["status"] = "escalated"
    incident_result["resolved"] = False
    incident_result["escalated_at"] = datetime.now().isoformat()
    incident_result["report"] = _generate_report(incident_result)

    if incident_id:
        try:
            update_incident_escalated(incident_id)
        except Exception as e:
            print(f"[ORCHESTRATOR] DB warning: {e}")

    _escalate(pod_name, incident_result)
    return incident_result


def _generate_report(incident: dict) -> str:
    attempts = incident["attempts"]
    status = incident["status"]

    lines = [
        f"INCIDENT REPORT — {incident['pod_name']}",
        f"Cluster: {incident['cluster_id']}",
        f"Started: {incident['started_at']}",
        f"Status: {status.upper()}",
        f"",
    ]

    for a in attempts:
        lines.append(
            f"Attempt {a['attempt_number']}: "
            f"{a['diagnosis'].get('root_cause', 'unknown')} "
            f"[{a['diagnosis'].get('confidence', 0)}% confidence] "
            f"→ {a['result']['status']}"
        )

    if status == "resolved":
        lines.append(f"\nResolved in {len(attempts)} attempt(s)")
        lines.append(f"Final root cause: {incident.get('final_root_cause')}")

    return "\n".join(lines)


def _escalate(pod_name: str, incident: dict):
    """Trigger escalation via GiraffyReach + CallFort."""
    import os
    giraffyreach_key = os.getenv("GIRAFFYREACH_API_KEY")
    callfort_key = os.getenv("CALLFORT_API_KEY")

    if giraffyreach_key and giraffyreach_key != "claim_at_hackathon":
        print(f"[ESCALATION] Sending GiraffyReach alert for {pod_name}")
        # wire GiraffyReach API here
    else:
        print(f"[ESCALATION] GiraffyReach not configured — skipping")

    if callfort_key and callfort_key != "claim_at_hackathon":
        print(f"[ESCALATION] Triggering CallFort phone call for {pod_name}")
        # wire CallFort API here
    else:
        print(f"[ESCALATION] CallFort not configured — skipping")