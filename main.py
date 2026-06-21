"""
main.py
Entry point. Run this to test the full agent loop tonight.
"""

from tools.mock_k8s import reset_mock, SCENARIOS
from core.orchestrator import run


def test_scenario(scenario_name: str):
    """Run a specific failure scenario through the full agent loop."""
    import tools.mock_k8s as mock
    mock.ACTIVE_SCENARIO = scenario_name
    reset_mock()

    scenario = mock.SCENARIOS[scenario_name]
    pod_name = scenario["pod_name"]

    print(f"\nRunning scenario: {scenario_name}")
    print(f"Pod: {pod_name}")
    print(f"Expected issue: {scenario['fix_hint']}\n")

    result = run(
        pod_name=pod_name,
        trigger="manual",
        cluster_id="mock-cluster"
    )

    print("\n" + "="*60)
    print("INCIDENT REPORT:")
    print("="*60)
    print(result.get("report", "No report generated"))

    return result


if __name__ == "__main__":
    import sys

    scenario = sys.argv[1] if len(sys.argv) > 1 else "oom"

    if scenario not in SCENARIOS:
        print(f"Unknown scenario: {scenario}")
        print(f"Available: {list(SCENARIOS.keys())}")
        sys.exit(1)

    test_scenario(scenario)
