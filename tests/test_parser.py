import unittest

from agent.llm.types import LLMReply, ToolCall
from agent.parser.output import (
    ToolInvocation,
    load_arguments,
    parse_reply,
    parse_text_protocol,
    validate_against_schema,
)
from agent.utils.errors import ParseError


class TestLoadArguments(unittest.TestCase):
    def test_valid_json(self):
        self.assertEqual(load_arguments('{"path": "a.py"}'), {"path": "a.py"})

    def test_empty(self):
        self.assertEqual(load_arguments(""), {})

    def test_trailing_comma_repair(self):
        self.assertEqual(load_arguments('{"path": "a.py",}'), {"path": "a.py"})

    def test_markdown_fence_repair(self):
        raw = '```json\n{"path": "a.py"}\n```'
        self.assertEqual(load_arguments(raw), {"path": "a.py"})

    def test_garbage_raises(self):
        with self.assertRaises(ParseError):
            load_arguments("not json at all {{{")


class TestParseStructured(unittest.TestCase):
    def test_structured_tool_calls(self):
        reply = LLMReply(
            content=None,
            tool_calls=[ToolCall(id="c1", name="read_file", arguments='{"path": "a.py"}')],
            finish_reason="tool_calls",
        )
        invocations = parse_reply(reply)
        self.assertEqual(len(invocations), 1)
        inv = invocations[0]
        self.assertIsInstance(inv, ToolInvocation)
        self.assertEqual(inv.name, "read_file")
        self.assertEqual(inv.arguments, {"path": "a.py"})
        self.assertEqual(inv.tool_call_id, "c1")

    def test_missing_name_raises(self):
        reply = LLMReply(content=None, tool_calls=[ToolCall(id="c1", name="", arguments="{}")])
        with self.assertRaises(ParseError):
            parse_reply(reply)


class TestTextProtocol(unittest.TestCase):
    def test_tool_code_block(self):
        content = (
            "我先查看目录。\n"
            '```tool\n{"name": "list_dir", "arguments": {"path": "."}}\n```\n'
            "然后继续。"
        )
        invocations = parse_text_protocol(content)
        self.assertEqual(len(invocations), 1)
        self.assertEqual(invocations[0].name, "list_dir")
        self.assertEqual(invocations[0].arguments, {"path": "."})

    def test_fallback_when_no_tool_calls_in_reply(self):
        reply = LLMReply(
            content='```tool\n{"name": "read_file", "arguments": {"path": "x"}}\n```',
            tool_calls=[],
            finish_reason="stop",
        )
        invocations = parse_reply(reply)
        self.assertEqual(len(invocations), 1)
        self.assertEqual(invocations[0].name, "read_file")

    def test_arguments_as_json_string(self):
        content = '```tool\n{"name": "write_file", "arguments": "{\\"path\\": \\"a\\", \\"content\\": \\"hi\\"}"}\n```'
        invocations = parse_text_protocol(content)
        self.assertEqual(len(invocations), 1)
        self.assertEqual(invocations[0].arguments, {"path": "a", "content": "hi"})


class TestValidateSchema(unittest.TestCase):
    schema = {
        "type": "object",
        "properties": {
            "path": {"type": "string"},
            "start_line": {"type": "integer"},
            "replace": {"type": "boolean"},
        },
        "required": ["path"],
    }

    def test_valid(self):
        self.assertEqual(validate_against_schema(self.schema, {"path": "a.py"}), [])

    def test_missing_required(self):
        errors = validate_against_schema(self.schema, {})
        self.assertTrue(any("缺少必填字段" in e for e in errors))

    def test_wrong_type(self):
        errors = validate_against_schema(self.schema, {"path": 123})
        self.assertTrue(any("期望 string" in e for e in errors))

    def test_bool_not_integer(self):
        errors = validate_against_schema(self.schema, {"path": "a", "start_line": True})
        self.assertTrue(any("期望 integer" in e for e in errors))

    def test_enum(self):
        schema = {"type": "string", "enum": ["auto", "ask"]}
        self.assertNotEqual(validate_against_schema(schema, "deny"), [])
        self.assertEqual(validate_against_schema(schema, "auto"), [])


if __name__ == "__main__":
    unittest.main()

