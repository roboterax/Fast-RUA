"""A truncated model reply must never hand tool calls to the episode loop."""

import json
import time
import unittest

from rua_harness.runtime.llm import AnthropicGateway, Gateway


class StubGateway(Gateway):
    def __init__(self, finish_reason, message):
        self.finish_reason = finish_reason
        self.message = message
        self.request_timeout_s = 1.0
        self.log = lambda event: None
        self.model = "test-model"

    def body(self, messages, tools):
        return {}

    def _post(self, payload, timeout_s):
        return (
            200,
            {
                "choices": [{"message": self.message, "finish_reason": self.finish_reason}],
                "usage": {},
            },
            None,
        )


class TruncatedToolCallTests(unittest.TestCase):
    def test_length_reply_does_not_return_tool_calls(self):
        pieces = Gateway.pieces()
        pieces.add(
            json.dumps(
                {
                    "choices": [
                        {
                            "index": 0,
                            "delta": {
                                "tool_calls": [
                                    {
                                        "index": 0,
                                        "id": "call_1",
                                        "type": "function",
                                        "function": {"name": "python", "arguments": '{"code":"robot.move([1, 2, 3])"}'},
                                    }
                                ]
                            },
                        }
                    ]
                }
            )
        )
        pieces.add(json.dumps({"choices": [{"index": 0, "delta": {}, "finish_reason": "length"}]}))
        _, data, _ = pieces.answer()
        choice = data["choices"][0]
        reply = StubGateway(choice["finish_reason"], choice["message"]).ask([], [], deadline=time.monotonic() + 5)

        self.assertEqual(reply.finish_reason, "length")
        self.assertEqual(reply.calls, [])

    def test_non_truncation_finish_reasons_preserve_tool_calls(self):
        call = {
            "id": "call_1",
            "type": "function",
            "function": {"name": "python", "arguments": '{"code":"pass"}'},
        }
        for finish_reason in ("stop", None, "tool_calls", "tool_use"):
            with self.subTest(finish_reason=finish_reason):
                reply = StubGateway(finish_reason, {"content": None, "tool_calls": [call]}).ask(
                    [], [], deadline=time.monotonic() + 5
                )

                self.assertEqual(reply.calls, [call])

    def test_anthropic_truncated_tool_block_is_removed_from_history(self):
        pieces = AnthropicGateway.pieces()
        events = [
            {
                "type": "content_block_start",
                "index": 0,
                "content_block": {
                    "type": "tool_use",
                    "id": "call_1",
                    "name": "python",
                    "input": {},
                },
            },
            {
                "type": "content_block_delta",
                "index": 0,
                "delta": {
                    "type": "input_json_delta",
                    "partial_json": '{"code":"robot.move([1, 2, 3])}',
                },
            },
            {"type": "message_delta", "delta": {"stop_reason": "max_tokens"}},
        ]
        for event in events:
            pieces.add(json.dumps(event))
        _, data, _ = pieces.answer()
        choice = data["choices"][0]
        reply = StubGateway(choice["finish_reason"], choice["message"]).ask([], [], deadline=time.monotonic() + 5)

        self.assertEqual(reply.calls, [])
        self.assertEqual(reply.raw_message["_blocks"], [])

    def test_anthropic_tool_use_stop_preserves_completed_call(self):
        pieces = AnthropicGateway.pieces()
        events = [
            {
                "type": "content_block_start",
                "index": 0,
                "content_block": {
                    "type": "tool_use",
                    "id": "call_1",
                    "name": "python",
                    "input": {},
                },
            },
            {
                "type": "content_block_delta",
                "index": 0,
                "delta": {
                    "type": "input_json_delta",
                    "partial_json": '{"code":"pass"}',
                },
            },
            {"type": "message_delta", "delta": {"stop_reason": "tool_use"}},
        ]
        for event in events:
            pieces.add(json.dumps(event))
        _, data, _ = pieces.answer()
        choice = data["choices"][0]
        reply = StubGateway(choice["finish_reason"], choice["message"]).ask([], [], deadline=time.monotonic() + 5)

        self.assertEqual(choice["finish_reason"], "tool_calls")
        self.assertEqual(len(reply.calls), 1)
        self.assertEqual(reply.raw_message["_blocks"][0]["type"], "tool_use")


if __name__ == "__main__":
    unittest.main()
