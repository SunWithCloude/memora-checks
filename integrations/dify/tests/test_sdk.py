# SPDX-License-Identifier: Apache-2.0
import json
import socket
import unittest
from pathlib import Path
from unittest.mock import patch
import yaml
from dify_plugin.core.entities.plugin.setup import PluginConfiguration
from dify_plugin.entities.tool import ToolProviderConfiguration
from tools.compare_retrieval import CompareRetrievalTool
import test_policy

class SDKTests(unittest.TestCase):
    def test_manifest_and_provider(self):
        manifest=PluginConfiguration.model_validate(yaml.safe_load(Path("manifest.yaml").read_text()))
        self.assertEqual(manifest.plugins.tools,["provider/memora_checks.yaml"])
        provider=ToolProviderConfiguration.model_validate(yaml.safe_load(Path(manifest.plugins.tools[0]).read_text()))
        self.assertEqual(provider.credentials_schema,[])
        tool=provider.tools[0]
        self.assertEqual(tool.identity.name,"compare_retrieval")
        self.assertEqual([param.name for param in tool.parameters],["before_json","after_json","k","require_known_sources"])
        option = tool.parameters[-1]
        self.assertEqual(option.type.value, "boolean")
        self.assertFalse(option.required)
        self.assertIs(option.default, False)
        self.assertEqual(tool.output_schema["properties"]["allow_release"]["type"],"boolean")
    def test_tool_actual_sdk_invoke(self):
        case=test_policy.PolicyTest()
        case.setUp()
        tool=CompareRetrievalTool.from_credentials({})
        gap = [dict(case.good[0], retrieved=["policy@2", None]), *case.good[1:]]
        for new, options, expected in (
            (case.bad, {}, "BLOCK"),
            (case.good, {}, "PASS"),
            (case.good[:2], {}, "INVALID"),
            (gap, {}, "PASS"),
            (gap, {"require_known_sources": False}, "PASS"),
            (gap, {"require_known_sources": True}, "INVALID"),
        ):
            with self.subTest(expected=expected, options=options):
                with patch.object(socket.socket,"connect",side_effect=AssertionError("network forbidden")), patch.object(socket,"create_connection",side_effect=AssertionError("network forbidden")):
                    messages = list(tool.invoke({
                        "before_json": json.dumps(case.old),
                        "after_json": json.dumps(new),
                        "k": 2,
                        **options,
                    }))
                self.assertEqual(len(messages),3)
                result=messages[0].message.json_object
                variables={m.message.variable_name:m.message.variable_value for m in messages[1:]}
                self.assertEqual(result["verdict"],expected)
                self.assertEqual(variables,{"verdict":expected,"allow_release":expected=="PASS"})
                if options.get("require_known_sources"):
                    self.assertEqual(result["findings"][0]["id"], "shipping")
                    self.assertEqual(result["findings"][0]["null_positions"], [2])
if __name__ == "__main__":
    unittest.main()
