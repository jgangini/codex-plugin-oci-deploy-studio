import io
import json
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
import sys
import unittest
from unittest.mock import Mock, call, patch

from oci.exceptions import ServiceError
from oci.identity.models import Compartment, Tenancy
from oci.response import Response

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "plugin"
if not PACKAGE.is_dir():
    PACKAGE = ROOT / "plugins/codex-plugin-oci-deploy-studio"
sys.path.insert(0, str(PACKAGE / "scripts"))
import studio_direct


CONFIG = {"tenancy": "root-demo", "region": "us-ashburn-1"}


def row(value, name, parent, *, state="ACTIVE", accessible=True):
    return Compartment(id=value, name=name, compartment_id=parent, lifecycle_state=state, is_accessible=accessible)


def page(items, next_page=None):
    return Response(200, {"opc-next-page": next_page} if next_page else {}, items, request=None)


class CompartmentInventoryTest(unittest.TestCase):
    def setUp(self):
        self.identity = Mock()
        self.identity.list_compartments.__name__ = 'list_compartments'
        self.identity.get_tenancy.return_value = page(Tenancy(name="Demo"))
        client = patch.object(studio_direct.oci.identity, "IdentityClient", return_value=self.identity)
        self.addCleanup(client.stop)
        self.client = client.start()

    def run_inventory(self, *args):
        command = studio_direct.parser().parse_args(["inventory", "--profile", "LAB", *args])
        with patch.object(studio_direct, "credentials", return_value=CONFIG) as credentials:
            with redirect_stdout(io.StringIO()) as stdout:
                studio_direct.main(command)
        credentials.assert_called_once_with(command)
        self.assertEqual(command.profile, "LAB")
        self.assertEqual(stdout.getvalue().count("\n"), 1)
        return json.loads(stdout.getvalue())

    def test_active_tree_uses_all_pages_and_keeps_duplicate_names(self):
        self.identity.list_compartments.side_effect = [
            page([
                row("west-lab", "Lab", "west"),
                row("east", "East", "root-demo"),
                row("deleted", "Inactive", "root-demo", state="DELETING"),
                row("hidden", "Hidden", "root-demo", accessible=False),
                row("scoped", "Scoped", "hidden"),
            ], "second"),
            page([
                row("east-lab", "Lab", "east", accessible=None),
                row("west", "West", "root-demo"),
            ]),
        ]

        result = self.run_inventory("--compartments-json")
        self.assertEqual(result["region"], "us-ashburn-1")
        self.assertEqual(result["items"], [
            {"value": "root-demo", "label": "Root tenancy (Demo)", "parentValue": None, "path": ["Root tenancy (Demo)"]},
            {"value": "east", "label": "East", "parentValue": "root-demo", "path": ["Root tenancy (Demo)", "East"]},
            {"value": "east-lab", "label": "Lab", "parentValue": "east", "path": ["Root tenancy (Demo)", "East", "Lab"]},
            {"value": "west", "label": "West", "parentValue": "root-demo", "path": ["Root tenancy (Demo)", "West"]},
            {"value": "west-lab", "label": "Lab", "parentValue": "west", "path": ["Root tenancy (Demo)", "West", "Lab"]},
            {"value": "scoped", "label": "Scoped", "parentValue": None, "path": ["Scoped"]},
        ])
        list_args = {"compartment_id_in_subtree": True, "access_level": "ACCESSIBLE", "lifecycle_state": "ACTIVE"}
        self.assertEqual(self.identity.list_compartments.call_args_list, [
            call("root-demo", **list_args), call("root-demo", page="second", **list_args),
        ])
        self.client.assert_called_once_with(CONFIG)
        self.identity.get_tenancy.assert_called_once_with("root-demo")

    def test_restricted_root_preserves_children_and_empty_success(self):
        self.identity.get_tenancy.side_effect = ServiceError(404, "NotAuthorizedOrNotFound", {}, "synthetic")
        self.identity.list_compartments.return_value = page([row("lab", "Lab", "root-demo")])
        result = self.run_inventory("--compartments-json")
        self.assertEqual(result["items"], [{"value": "lab", "label": "Lab", "parentValue": None, "path": ["Lab"]}])

        self.identity.list_compartments.return_value = page([])
        self.assertEqual(self.run_inventory("--compartments-json"), {"region": "us-ashburn-1", "items": []})

    def test_list_error_and_unexpected_root_error_propagate(self):
        list_error = ServiceError(403, "NotAuthorized", {}, "synthetic")
        self.identity.list_compartments.side_effect = list_error
        with self.assertRaises(ServiceError) as failure:
            self.run_inventory("--compartments-json")
        self.assertIs(failure.exception, list_error)
        self.identity.get_tenancy.assert_not_called()

        self.identity.list_compartments.side_effect = None
        self.identity.list_compartments.return_value = page([])
        root_error = ServiceError(503, "ServiceUnavailable", {}, "synthetic")
        self.identity.get_tenancy.side_effect = root_error
        with self.assertRaises(ServiceError) as failure:
            self.run_inventory("--compartments-json")
        self.assertIs(failure.exception, root_error)

    def test_plain_inventory_retains_previous_shape_and_avoids_root_call(self):
        self.identity.list_compartments.return_value = page([row("lab", "Lab", "root-demo")])
        self.assertEqual(self.run_inventory(), [{"id": "lab", "name": "Lab"}])
        self.identity.get_tenancy.assert_not_called()

    def test_tree_mode_rejects_network_options(self):
        with redirect_stdout(io.StringIO()), patch.object(sys, "stderr", io.StringIO()):
            with self.assertRaises(SystemExit) as error:
                studio_direct.parser().parse_args(["inventory", "--compartments-json", "--compartment", "lab"])
        self.assertEqual(error.exception.code, 2)
        with self.assertRaisesRegex(ValueError, "cannot be combined with --vcn"):
            self.run_inventory("--compartments-json", "--vcn", "vcn-demo")
        self.client.assert_not_called()

    def test_form_options_only_returns_available_databases_in_the_selected_compartment(self):
        def database(value, state):
            return SimpleNamespace(id=value, lifecycle_state=state, display_name="Demo", db_name="DEMO",
                                   db_workload="OLTP", db_version="26ai")

        with (patch.object(studio_direct, "compartment", return_value={"id": "selected"}) as resolve,
              patch.object(studio_direct.oci.database, "DatabaseClient") as client,
              patch.object(studio_direct, "list_call_get_all_results",
                           return_value=page([database("available", "AVAILABLE"), database("stopped", "STOPPED")])) as query):
            result = self.run_inventory("--form-options", "oci_available_autonomous_databases", "--compartment", "Lab")
        self.assertEqual(result["items"], [{"value": "available", "label": "Demo · Transaction Processing · 26ai"}])
        self.assertEqual(result["source"], "oci_available_autonomous_databases")
        self.assertEqual(result["region"], CONFIG["region"])
        resolve.assert_called_once_with(CONFIG, "Lab")
        query.assert_called_once_with(client.return_value.list_autonomous_databases,
                                      compartment_id="selected", lifecycle_state="AVAILABLE")

    def test_form_options_only_returns_active_on_demand_base_chat_models(self):
        def model(value, **updates):
            fields = {"id": value, "lifecycle_state": "ACTIVE", "type": "BASE", "capabilities": ["CHAT"],
                      "base_model_id": None, "compartment_id": None, "time_deprecated": None,
                      "time_on_demand_retired": None, "display_name": value, "version": "", "vendor": "Demo"}
            return SimpleNamespace(**{**fields, **updates})

        data = SimpleNamespace(items=[
            model("available"), model("retired", time_on_demand_retired=datetime.now(timezone.utc) - timedelta(days=1)),
            model("custom", type="CUSTOM"), model("embed", capabilities=["TEXT_EMBEDDINGS"]),
        ])
        with (patch.object(studio_direct.oci.generative_ai, "GenerativeAiClient") as client,
              patch.object(studio_direct, "list_call_get_all_results", return_value=page(data)) as query):
            result = self.run_inventory("--form-options", "oci_genai_chat_models")
        self.assertEqual(result["items"], [{"value": "available", "label": "available · Demo"}])
        query.assert_called_once_with(client.return_value.list_models, CONFIG["tenancy"],
                                      capability=["CHAT"], lifecycle_state="ACTIVE")
        self.client.assert_not_called()
