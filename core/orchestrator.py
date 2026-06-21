"""
orchestrator.py
The retry loop brain. Coordinates all agents.
Attempt → observe → re-diagnose → retry until fixed or escalate.
"""

import time
import json
from datetime import datetime
from agents.diagnosis import diagnose
from agents.remediation import remediate
from tools.mock_k8s import (
    get_pod_status, get_pod_logs,
    get_pod_events, get_deployment_spec
)

MAX_ATTEMPTS = 3


def run(pod_name: str, trigger: str = "auto", cluster_id: str = "local") -> dict:
    """
    Main orchestration loop.
    Runs up to MAX_ATTEMPTS to fix a failing pod.
    Returns full incident report.
    """

    print(f"\n{'='*60}")
    print(f"🔴 INCIDENT: {pod_name} is failing")
    print(f"   Trigger: {trigger} | Cluster: {cluster_id}")
    print(f"   Time: {datetime.now().isoformat()}")
    print(f"{'='*60}\n")

    incident = {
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

        # step 1: collect evidence
        print(f"[ORCHESTRATOR] Collecting evidence from cluster...")
        status = get_pod_status(pod_name)
        logs = get_pod_logs(pod_name)
        events = get_pod_events(pod_name)
        spec = get_deployment_spec(pod_name)

        print(f"[ORCHESTRATOR] Pod status: {status}")

        # step 2: diagnose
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

        # step 3: apply fix
        print(f"[ORCHESTRATOR] Applying fix...")
        result = remediate(pod_name, diagnosis.get("patch", {}))

        attempt["result"] = result
        incident["attempts"].append(attempt)
        previous_attempts.append({
            "attempt": attempt_num,
            "root_cause": diagnosis.get("root_cause"),
            "patch": diagnosis.get("patch"),
            "outcome": result["status"]
        })

        # step 4: check if fixed
        if result["success"]:
            print(f"\n{'='*60}")
            print(f"✅ RESOLVED: {pod_name} is running!")
            print(f"   Fixed on attempt {attempt_num}")
            print(f"   Root cause: {diagnosis['root_cause']}")
            print(f"   Confidence: {diagnosis['confidence']}%")
            print(f"{'='*60}\n")

            incident["status"] = "resolved"
            incident["resolved"] = True
            incident["resolved_at"] = datetime.now().isoformat()
            incident["final_root_cause"] = diagnosis["root_cause"]
            incident["attempts_needed"] = attempt_num

            # generate final report
            incident["report"] = _generate_report(incident)
            return incident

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

    incident["status"] = "escalated"
    incident["resolved"] = False
    incident["escalated_at"] = datetime.now().isoformat()
    incident["report"] = _generate_report(incident)

    _escalate(pod_name, incident)

    return incident


def _generate_report(incident: dict) -> str:
    """Generate a human readable incident report."""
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
    # wired up at hackathon with real API keys
    print(f"[ESCALATION] Would send alert for {pod_name}")
    print(f"[ESCALATION] GiraffyReach → message on-call engineer")
    print(f"[ESCALATION] CallFort → phone call if no response in 5min")


# ── Quick test ────────────────────────────────────────────────
if __name__ == "__main__":
    from tools.mock_k8s import reset_mock

    reset_mock()

    result = run(
        pod_name="payment-service",
        trigger="auto",
        cluster_id="mock-cluster"
    )

    print("\nFinal incident object:")
    print(json.dumps(result, indent=2, default=str))
