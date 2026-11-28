import json
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
from pathlib import Path
from unittest.mock import patch

from resource_jobs import create_apply_job
from server import SimulationServer
from simulator import COMMIT, PROJECT, REF, DeploymentStore, RequestError, SimulatedResourceManager


PILOT = {
    "request_id": "dep-2-pilot",
    "project_id": PROJECT,
    "source_ref": REF,
    "source_commit_sha": COMMIT,
    "demos": ["SH_DEMO"],
}


class SimulationTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = str(Path(directory.name) / "engine.sqlite3")
        self.store = DeploymentStore(self.path)

    def test_route_plans_then_resumes_and_applies_the_same_plan_offline(self):
        with patch("socket.create_connection", side_effect=AssertionError("Unexpected outbound connection")):
            waiting = self.store.create(PILOT)
            self.assertEqual(waiting["mode"], "simulation")
            self.assertEqual(waiting["status"], "waiting_for_approval")
            self.assertEqual(waiting["plan"]["operation"], "PLAN")
            self.assertNotIn("apply_job_id", waiting)
            self.assertEqual(waiting["demos"], ["SH_DEMO"])
            self.assertEqual(waiting["post_apply_entrypoint"], "deploy/hooks/post_apply.py")

            restarted = DeploymentStore(self.path)
            self.assertEqual(restarted.get(waiting["deployment_id"]), waiting)
            self.assertEqual(restarted.create(PILOT), waiting)

            approval = {"plan_job_id": waiting["plan_job_id"], "decision": "approve_simulation"}
            with self.assertRaisesRegex(RequestError, "does not match"):
                restarted.approve(waiting["deployment_id"], {**approval, "plan_job_id": "another-plan"})
            self.assertEqual(restarted.get(waiting["deployment_id"]), waiting)

            finished = restarted.approve(waiting["deployment_id"], approval)
            self.assertEqual(finished["status"], "succeeded")
            self.assertEqual(finished["apply"]["execution_plan_strategy"], "FROM_PLAN_JOB_ID")
            self.assertEqual(finished["apply"]["execution_plan_job_id"], waiting["plan_job_id"])
            self.assertEqual(finished["functional_evidence"]["status"], "pending_live_validation")
            self.assertEqual(finished["oci_api_calls"], 0)
            self.assertEqual(restarted.approve(waiting["deployment_id"], approval), finished)

    def test_requires_explicit_approval_even_on_direct_simulator_invocation(self):
        with self.assertRaisesRegex(RuntimeError, "requires the exact approved PLAN"):
            create_apply_job(SimulatedResourceManager(), "stack", "unapproved-plan", "deployment")

    def test_conflicting_requests_and_unsafe_demo_options_are_rejected(self):
        for fields in ({"source_commit_sha": "f" * 40}, {"demos": ["SH_DEMO", "FLEXCUBE_DEMO"]}):
            with self.subTest(fields=fields), self.assertRaises(RequestError) as failure:
                self.store.create({**PILOT, **fields})
            self.assertEqual(failure.exception.status, 422)
        self.store.create(PILOT)
        with self.assertRaises(RequestError) as failure:
            self.store.create({**PILOT, "scenario": "iam_quota_failure"})
        self.assertEqual(failure.exception.status, 409)

    def test_simulated_iam_failure_preserves_resources_without_reporting_functional_success(self):
        waiting = self.store.create({**PILOT, "scenario": "iam_quota_failure"})
        failed = self.store.approve(waiting["deployment_id"], {
            "plan_job_id": waiting["plan_job_id"],
            "decision": "approve_simulation",
        })
        self.assertEqual(failed["status"], "failed")
        self.assertEqual(failed["apply"]["failure_code"], "PolicyStatementsLimitPerCompartmentChainExceeded")
        self.assertTrue(failed["apply"]["resources_created"])
        self.assertEqual(failed["functional_evidence"], {"status": "not_started"})
        self.assertEqual(failed["oci_api_calls"], 0)

    def test_concurrent_approval_records_one_apply(self):
        waiting = self.store.create(PILOT)
        approval = {"plan_job_id": waiting["plan_job_id"], "decision": "approve_simulation"}
        with ThreadPoolExecutor(max_workers=4) as executor:
            results = list(executor.map(lambda _: self.store.approve(PILOT["request_id"], approval), range(4)))
        self.assertEqual(len({result["apply_job_id"] for result in results}), 1)

    def test_http_contract_cannot_accept_oci_credentials(self):
        server = SimulationServer(("127.0.0.1", 0), self.store)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

        def call(method, path, payload=None):
            connection = HTTPConnection("127.0.0.1", server.server_port, timeout=5)
            try:
                connection.request(method, path, payload, {"Content-Type": "application/json"})
                response = connection.getresponse()
                return response.status, json.loads(response.read())
            finally:
                connection.close()

        self.assertEqual(call("GET", "/health"), (200, {"status": "ok", "mode": "simulation"}))
        self.assertEqual(call("POST", "/deployments", json.dumps({**PILOT, "key_file": "x"}))[0], 400)
        self.assertEqual(call("POST", "/deployments", '{"request_id":"one","request_id":"two"}')[0], 400)
        status, waiting = call("POST", "/deployments", json.dumps(PILOT))
        self.assertEqual(status, 200)
        path = f"/deployments/{waiting['deployment_id']}"
        self.assertEqual(call("GET", path), (200, waiting))
        status, finished = call("POST", f"{path}/approve", json.dumps({
            "plan_job_id": waiting["plan_job_id"],
            "decision": "approve_simulation",
        }))
        self.assertEqual(status, 200)
        self.assertEqual(finished["status"], "succeeded")


if __name__ == "__main__":
    unittest.main()
