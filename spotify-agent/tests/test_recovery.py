"""Fallos sintéticos: sin cuenta, red, tokens ni identificadores reales."""

import copy
import json
import unittest
from unittest.mock import Mock

from spotify_agent.recovery import Outcome, WriteGate, analyze_write, reconcile_append


def gateway_error():
    # Valores deliberadamente sintéticos; la recuperación no debe transformarlos.
    return {
        "error": "Missing permissions",
        "error_code": "UNAUTHORIZED",
        "error_data": {"action": "TRIGGER_REAUTHENTICATION", "scope_error": True},
        "connector_id": "synthetic-connector",
        "link_id": "synthetic-link",
        "requested_scopes": ["synthetic-required-scope"],
    }


def spotify_error(code):
    return {"isError": True, "structuredContent": {
        "is_error": True, "error": {"error_code": code},
    }}


class ResponseContractTests(unittest.TestCase):
    def test_explicit_mcp_success_with_empty_structured_content(self):
        self.assertEqual(analyze_write({"isError": False, "structuredContent": {}}).outcome,
                         Outcome.CONFIRMED)

    def test_success_in_native_payload(self):
        self.assertEqual(analyze_write({"is_error": False}).outcome, Outcome.CONFIRMED)

    def test_missing_or_unrecognized_responses_are_never_confirmed(self):
        for response in (None, {}, [], "", {"content": []}, {"isError": "false"}):
            with self.subTest(response=response):
                self.assertEqual(analyze_write(response).outcome, Outcome.UNCERTAIN)

    def test_outer_error_overrides_inner_false(self):
        response = {"isError": True, "structuredContent": {"is_error": False}}
        self.assertEqual(analyze_write(response).outcome, Outcome.UNCERTAIN)

    def test_gateway_error_without_is_error_flag(self):
        decision = analyze_write(gateway_error())
        self.assertEqual(decision.outcome, Outcome.AUTH_REQUIRED)
        self.assertEqual(decision.error_code, "UNAUTHORIZED")
        self.assertEqual(decision.auth_request.tool_arguments(), {
            "connector_id": "synthetic-connector",
            "target_link_id": "synthetic-link",
            "requested_scopes": ["synthetic-required-scope"],
        })

    def test_wrapped_gateway_error_preserves_exact_values(self):
        raw = gateway_error()
        raw["requested_scopes"] = ["scope-two", "scope-one", "scope-one"]
        original = copy.deepcopy(raw)
        decision = analyze_write({"isError": False, "structuredContent": raw})
        self.assertEqual(decision.outcome, Outcome.AUTH_REQUIRED)
        self.assertEqual(decision.auth_request.tool_arguments()["requested_scopes"],
                         original["requested_scopes"])
        self.assertEqual(raw, original)

    def test_native_auth_error_does_not_invent_connector_identifiers(self):
        decision = analyze_write(spotify_error("AUTHENTICATION_REQUIRED"))
        self.assertEqual(decision.outcome, Outcome.AUTH_REQUIRED)
        self.assertIsNone(decision.auth_request)

    def test_incomplete_auth_metadata_is_not_fabricated(self):
        for removed in ("connector_id", "link_id"):
            response = gateway_error()
            del response[removed]
            with self.subTest(removed=removed):
                self.assertIsNone(analyze_write(response).auth_request)

    def test_absent_null_and_empty_scope_values_are_preserved(self):
        response = gateway_error()
        del response["requested_scopes"]
        self.assertNotIn("requested_scopes", analyze_write(response).auth_request.tool_arguments())
        for scopes in (None, []):
            response["requested_scopes"] = scopes
            self.assertEqual(analyze_write(response).auth_request.tool_arguments()["requested_scopes"],
                             scopes)

    def test_invalid_scope_type_does_not_trigger_a_guessed_request(self):
        response = gateway_error()
        response["requested_scopes"] = "scope-string-is-not-a-list"
        self.assertIsNone(analyze_write(response).auth_request)

    def test_auth_metadata_is_not_in_representations(self):
        decision = analyze_write(gateway_error())
        self.assertNotIn("synthetic-link", repr(decision))
        self.assertNotIn("synthetic-link", repr(decision.auth_request))
        self.assertNotIn("synthetic-required-scope", repr(decision.auth_request))

    def test_json_text_only_adapter_response(self):
        response = {"content": [{"type": "text", "text": json.dumps(gateway_error())}]}
        self.assertEqual(analyze_write(response).outcome, Outcome.AUTH_REQUIRED)

    def test_double_structured_content_wrapper(self):
        response = {"structuredContent": {"structuredContent": spotify_error("TIMEOUT")}}
        self.assertEqual(analyze_write(response).outcome, Outcome.UNCERTAIN)

    def test_excessive_nesting_never_hides_a_failure_behind_outer_success(self):
        response = spotify_error("TIMEOUT")
        for _ in range(10):
            response = {"isError": False, "structuredContent": response}
        self.assertEqual(analyze_write(response).outcome, Outcome.UNCERTAIN)

    def test_trigger_without_error_code_does_not_invent_a_provider_code(self):
        response = gateway_error()
        del response["error_code"]
        decision = analyze_write(response)
        self.assertEqual(decision.outcome, Outcome.AUTH_REQUIRED)
        self.assertIsNone(decision.error_code)

    def test_unknown_error_and_json_rpc_error_are_uncertain(self):
        for response in (spotify_error("NEW_PROVIDER_ERROR"),
                         {"error": {"code": -32603, "message": "Internal error"}},
                         {"isError": False, "error": "Contradictory failure"}):
            self.assertEqual(analyze_write(response).outcome, Outcome.UNCERTAIN)


class ExecutionRecoveryTests(unittest.TestCase):
    def test_first_auth_failure_stops_all_following_playlist_writes(self):
        gate, append, auth = WriteGate(), Mock(return_value=gateway_error()), Mock()
        outcomes = [gate.execute(f"target-{i}", append, auth).outcome for i in range(5)]
        self.assertEqual(outcomes, [Outcome.AUTH_REQUIRED] + [Outcome.BLOCKED] * 4)
        append.assert_called_once()
        auth.assert_called_once_with(connector_id="synthetic-connector",
                                     target_link_id="synthetic-link",
                                     requested_scopes=["synthetic-required-scope"])

    def test_requested_auth_is_not_confirmed_or_automatic_resume(self):
        gate = WriteGate()
        auth = Mock(return_value={"status": "requested"})
        first = gate.execute("target", lambda: gateway_error(), auth)
        append = Mock(return_value={"isError": False})
        second = gate.execute("target", append, auth)
        self.assertEqual(first.outcome, Outcome.AUTH_REQUIRED)
        self.assertEqual(second.outcome, Outcome.BLOCKED)
        append.assert_not_called()

    def test_failing_auth_ui_still_blocks_following_writes(self):
        gate = WriteGate()
        gate.execute("target", lambda: gateway_error(), Mock(side_effect=RuntimeError("UI error")))
        append = Mock()
        self.assertEqual(gate.execute("other", append).outcome, Outcome.BLOCKED)
        append.assert_not_called()

    def test_auth_without_metadata_still_blocks_the_batch(self):
        gate, auth = WriteGate(), Mock()
        gate.execute("target", lambda: spotify_error("AUTHENTICATION_REQUIRED"), auth)
        auth.assert_not_called()
        self.assertEqual(gate.execute("other", Mock()).outcome, Outcome.BLOCKED)

    def test_timeout_after_apply_never_repeats_addition(self):
        playlist = ["existing", "existing"]  # Cada aparición previa se conserva.
        before, planned = list(playlist), ["discovery-a", "discovery-b"]
        def append_then_disconnect():
            playlist.extend(planned)
            raise TimeoutError("Response lost after applying append")
        append = Mock(side_effect=append_then_disconnect)
        gate = WriteGate()
        self.assertEqual(gate.execute("target", append).outcome, Outcome.UNCERTAIN)
        self.assertEqual(gate.execute("target", append).outcome, Outcome.UNCERTAIN)
        append.assert_called_once()
        self.assertEqual(reconcile_append(before, planned, playlist).status, "confirmed")
        self.assertEqual(playlist, ["existing", "existing", *planned])

    def test_uncertain_target_does_not_block_independent_target(self):
        gate = WriteGate()
        gate.execute("target-a", lambda: spotify_error("BACKEND_ERROR"))
        result = gate.execute("target-b", lambda: {"isError": False})
        self.assertEqual(result.outcome, Outcome.CONFIRMED)

    def test_definite_rejection_does_not_stop_independent_target(self):
        gate = WriteGate()
        result = gate.execute("target-a", lambda: spotify_error("NOT_PERMITTED"))
        self.assertEqual(result.outcome, Outcome.REJECTED)
        self.assertEqual(gate.execute("target-b", lambda: {"is_error": False}).outcome,
                         Outcome.CONFIRMED)

    def test_rate_limit_stops_writes_without_ignoring_provider_wait(self):
        gate = WriteGate()
        result = gate.execute("target", lambda: spotify_error("RATE_LIMITED"))
        append = Mock()
        self.assertEqual(result.outcome, Outcome.RATE_LIMITED)
        self.assertEqual(gate.execute("other", append).outcome, Outcome.BLOCKED)
        append.assert_not_called()


class ReadbackTests(unittest.TestCase):
    def test_partial_apply_identifies_only_missing_tracks(self):
        result = reconcile_append(["old", "old"], ["a", "b"], ["old", "old", "a"])
        self.assertEqual((result.status, result.missing), ("partial", ("b",)))

    def test_unchanged_does_not_claim_success(self):
        result = reconcile_append(["old"], ["a"], ["old"])
        self.assertEqual((result.status, result.missing), ("unchanged", ("a",)))

    def test_removed_duplicate_reorder_or_concurrent_edit_needs_review(self):
        for after in (["old", "a"], ["old", "new", "old"],
                      ["old", "old", "unexpected"], ["old", "old", "a", "a"]):
            with self.subTest(after=after):
                self.assertEqual(reconcile_append(["old", "old"], ["a"], after).status,
                                 "conflict")

    def test_duplicate_proposal_is_rejected_without_removing_existing_duplicates(self):
        for proposed in (["old"], ["a", "a"]):
            with self.subTest(proposed=proposed):
                with self.assertRaises(ValueError):
                    reconcile_append(["old", "old"], proposed, ["old", "old"])


if __name__ == "__main__":
    unittest.main()
