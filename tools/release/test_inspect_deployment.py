"""Offline proof that read-only discovery never emits raw credentials/hooks."""
import contextlib
import io
import json
import os
import subprocess
import unittest
from unittest.mock import patch
from tools.release.inspect_deployment import github, aws_triggers, run, REPOSITORY


class DiscoverySafetyTests(unittest.TestCase):
    def test_github_output_redacts_credentials_and_full_hook_url(self):
        def response(request, **kwargs):
            url = request.full_url
            data = {"default_branch": "main", "permissions": {"admin": True}}
            if url.endswith("/hooks"):
                data = [{"id": 1, "active": True, "events": ["push"],
                         "config": {"url": "https://hooks.example/PRIVATE_HOOK_SECRET?token=PRIVATE_QUERY_SECRET"}}]
            elif "/actions/workflows" in url:
                data = {"workflows": []}
            elif "/contents/" in url or "/deployments" in url:
                data = []
            elif url.endswith("/status"):
                data = {"statuses": []}
            elif "/branches/" in url:
                data = {"name": "skholar-world-dev", "commit": {"sha": "synthetic"}}
            result = io.BytesIO(json.dumps(data).encode())
            result.status = 200
            return result
        output = io.StringIO()
        with patch.dict(os.environ, {"GITHUB_TOKEN": "PRIVATE_GITHUB_CREDENTIAL"}), \
                patch("urllib.request.urlopen", side_effect=response), contextlib.redirect_stdout(output):
            github()
        self.assertIn("hooks.example", output.getvalue())
        self.assertNotIn("PRIVATE_", output.getvalue())

    def test_aws_output_whitelists_source_fields_and_only_read_commands(self):
        seen = []
        def command(arguments, **kwargs):
            seen.append(arguments)
            operation = arguments[2]
            payload = {}
            if arguments[1:3] == ["configure", "get"]:
                return subprocess.CompletedProcess(arguments, 0, "us-east-1\n", "")
            if operation == "list-pipelines":
                payload = {"pipelines": [{"name": "Synthetic"}]}
            elif operation == "get-pipeline":
                payload = {"pipeline": {"stages": [{"actions": [{"actionTypeId": {"category": "Source"},
                    "configuration": {"FullRepositoryId": REPOSITORY, "BranchName": "main", "OAuthToken": "PRIVATE_OAUTH"}}]}]}}
            elif operation == "list-projects":
                payload = {"projects": ["Synthetic"]}
            elif operation == "batch-get-projects":
                payload = {"projects": [{"name": "Synthetic", "source": {"location": "https://github.com/"+REPOSITORY},
                    "sourceVersion": "main", "webhook": {"url": "PRIVATE_WEBHOOK", "filterGroups": [[{"type": "HEAD_REF", "pattern": "refs/heads/main"}]]},
                    "environment": {"environmentVariables": [{"name": "TOKEN", "value": "PRIVATE_ENV"}]}}]}
            elif operation == "list-rules":
                payload = {"Rules": []}
            else:
                self.fail("Unexpected or mutating AWS operation")
            return subprocess.CompletedProcess(arguments, 0, json.dumps(payload), "")
        output = io.StringIO()
        with patch.dict(os.environ, {"AWS_REGION": "us-east-1"}), patch("tools.release.inspect_deployment.run", side_effect=command), \
                contextlib.redirect_stdout(output):
            aws_triggers()
        self.assertIn("refs/heads/main", output.getvalue())
        self.assertNotIn("PRIVATE_", output.getvalue())
        self.assertTrue(seen)

    def test_timeout_captured_output_is_not_printed(self):
        output = io.StringIO()
        with patch("subprocess.run", side_effect=subprocess.TimeoutExpired("synthetic", 1, output="PRIVATE_CAPTURE")), \
                contextlib.redirect_stdout(output):
            self.assertIsNone(run(["synthetic"]))
        self.assertEqual(output.getvalue(), "")
