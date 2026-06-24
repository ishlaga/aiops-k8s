"""
api/main.py
FastAPI backend — REST + WebSocket endpoints.
Dashboard talks to this. This talks to agents and Supabase.
"""

import os
import json
import asyncio
from datetime import datetime
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from dotenv import load_dotenv

load_dotenv()

app = FastAPI(title="K8s AIOps Agent API", version="1.0.0")

# allow all origins for hackathon
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# connected websocket clients
ws_clients: list[WebSocket] = []


# ── WebSocket broadcast ───────────────────────────────────────

async def broadcast(message: dict):
    """Send a message to all connected dashboard clients."""
    dead = []
    for ws in ws_clients:
        try:
            await ws.send_json(message)
        except:
            dead.append(ws)
    for ws in dead:
        ws_clients.remove(ws)


@app.websocket("/ws/live")
async def websocket_endpoint(websocket: WebSocket):
    """WebSocket for real-time agent progress streaming."""
    await websocket.accept()
    ws_clients.append(websocket)
    print(f"[WS] Client connected. Total: {len(ws_clients)}")
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        ws_clients.remove(websocket)
        print(f"[WS] Client disconnected. Total: {len(ws_clients)}")


# ── Cluster endpoints ─────────────────────────────────────────

@app.get("/cluster/health")
async def cluster_health():
    """Get overall cluster health."""
    try:
        from tools.k8s_client import get_cluster_health
        return get_cluster_health()
    except Exception as e:
        return {"error": str(e), "status": "disconnected"}


@app.get("/cluster/pods")
async def list_pods():
    """List all pods and their status."""
    try:
        from kubernetes import client, config
        config.load_kube_config()
        v1 = client.CoreV1Api()
        pods = v1.list_namespaced_pod(namespace="default")
        return [{
            "name": p.metadata.name,
            "namespace": p.metadata.namespace,
            "status": p.status.phase,
            "age": str(p.metadata.creation_timestamp)
        } for p in pods.items]
    except Exception as e:
        return {"error": str(e)}


@app.get("/cluster/failing")
async def list_failing():
    """List only failing pods."""
    try:
        from tools.k8s_client import list_failing_pods
        return list_failing_pods()
    except Exception as e:
        return {"error": str(e)}


# ── Incident endpoints ────────────────────────────────────────

@app.get("/incidents")
async def get_incidents():
    """Get all incidents from Supabase."""
    try:
        from db.database import get_all_incidents
        return get_all_incidents()
    except Exception as e:
        return {"error": str(e)}


@app.get("/incidents/{incident_id}/report")
async def get_incident_report(incident_id: str):
    """Get the report for a specific incident."""
    try:
        from db.database import get_report, get_attempts
        report = get_report(incident_id)
        attempts = get_attempts(incident_id)
        return {"report": report, "attempts": attempts}
    except Exception as e:
        return {"error": str(e)}


# ── Agent trigger endpoints ───────────────────────────────────

@app.post("/diagnose/{pod_name}")
async def manual_diagnose(pod_name: str, background_tasks: BackgroundTasks):
    """
    Manually trigger diagnosis for a pod.
    Runs the full agent pipeline in background.
    """
    background_tasks.add_task(_run_pipeline, pod_name, "manual")
    return {
        "status": "started",
        "pod": pod_name,
        "message": f"Diagnosis started for {pod_name}. Watch /ws/live for progress."
    }


@app.post("/watcher/start")
async def start_watcher(background_tasks: BackgroundTasks):
    """Start the watcher agent in background."""
    background_tasks.add_task(_start_watcher_bg)
    return {"status": "started", "message": "Watcher agent started"}


# ── Security scan ─────────────────────────────────────────────

@app.post("/checks/security")
async def security_scan():
    """Run a security scan on the cluster."""
    try:
        from kubernetes import client, config
        config.load_kube_config()
        v1 = client.CoreV1Api()
        pods = v1.list_namespaced_pod(namespace="default")

        findings = []

        for pod in pods.items:
            pod_name = pod.metadata.name
            if not pod.spec.containers:
                continue

            for container in pod.spec.containers:
                # check for missing resource limits
                if not container.resources or not container.resources.limits:
                    findings.append({
                        "pod": pod_name,
                        "severity": "warning",
                        "issue": "No resource limits set",
                        "fix": "Add memory and CPU limits to container spec"
                    })

                # check for latest image tag
                if container.image and container.image.endswith(":latest"):
                    findings.append({
                        "pod": pod_name,
                        "severity": "warning",
                        "issue": f"Using :latest image tag ({container.image})",
                        "fix": "Pin to a specific image version"
                    })

                # check for env vars that look like secrets
                if container.env:
                    for env in container.env:
                        if env.value and any(k in env.name.upper() for k in ["SECRET", "PASSWORD", "KEY", "TOKEN"]):
                            findings.append({
                                "pod": pod_name,
                                "severity": "critical",
                                "issue": f"Plaintext secret in env var: {env.name}",
                                "fix": "Move to Kubernetes Secret and use secretKeyRef"
                            })

        return {
            "scanned_pods": len(pods.items),
            "findings": findings,
            "critical": len([f for f in findings if f["severity"] == "critical"]),
            "warnings": len([f for f in findings if f["severity"] == "warning"])
        }

    except Exception as e:
        return {"error": str(e)}


# ── Background tasks ──────────────────────────────────────────

async def _run_pipeline(pod_name: str, trigger: str):
    """Run the agent pipeline and broadcast progress via WebSocket."""
    await broadcast({
        "type": "incident_started",
        "pod": pod_name,
        "trigger": trigger,
        "timestamp": datetime.now().isoformat()
    })

    try:
        from core.orchestrator import run
        result = run(
            pod_name=pod_name,
            trigger=trigger,
            cluster_id=os.getenv("CLUSTER_ID", "civo-cluster")
        )

        await broadcast({
            "type": "incident_resolved" if result["resolved"] else "incident_escalated",
            "pod": pod_name,
            "result": result,
            "timestamp": datetime.now().isoformat()
        })

    except Exception as e:
        await broadcast({
            "type": "error",
            "pod": pod_name,
            "error": str(e),
            "timestamp": datetime.now().isoformat()
        })


def _start_watcher_bg():
    """Start watcher in background thread."""
    from agents.watcher import scan_existing_failures, start_watcher
    scan_existing_failures()
    start_watcher()


# ── Health check ──────────────────────────────────────────────

@app.get("/")
async def root():
    return {
        "name": "K8s AIOps Agent API",
        "version": "1.0.0",
        "status": "running",
        "endpoints": [
            "GET  /cluster/health",
            "GET  /cluster/pods",
            "GET  /cluster/failing",
            "GET  /incidents",
            "POST /diagnose/{pod_name}",
            "POST /checks/security",
            "POST /watcher/start",
            "WS   /ws/live"
        ]
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000, reload=True)