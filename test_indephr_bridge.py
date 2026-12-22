import unittest
from unittest import mock

import indephr_bridge


class IndepHRBridgeTest(unittest.TestCase):
    def setUp(self):
        for target, value in (
            ("INDEPHR_ENABLED", True),
            ("INDEPHR_BASE_URL", "https://help.example"),
            ("INDEPHR_INBOX_ID", "inbox-1"),
        ):
            patcher = mock.patch.object(indephr_bridge.config, target, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    @staticmethod
    def _response(payload, status=200):
        response = mock.Mock()
        response.status_code = status
        response.json.return_value = payload
        return response

    @mock.patch("indephr_bridge.requests.request")
    def test_start_conversation_reads_uuid_and_token(self, request):
        request.side_effect = [
            self._response({
                "status": "success",
                "data": {"conversation": {"uuid": "conv-1"}, "session_token": "token-1"},
            }),
            self._response({"status": "success", "data": {"handoff": True}}),
        ]

        conversation_uuid, session_token = indephr_bridge.start_conversation("hello", "nl")

        self.assertEqual((conversation_uuid, session_token), ("conv-1", "token-1"))
        init_call, human_call = request.call_args_list
        self.assertEqual(init_call.kwargs["headers"]["X-IndepHR-Inbox-ID"], "inbox-1")
        self.assertEqual(init_call.kwargs["json"]["lang"], "nl")
        self.assertTrue(human_call.args[1].endswith("/api/v1/widget/chat/conversations/conv-1/request-human"))
        self.assertEqual(human_call.kwargs["headers"]["Authorization"], "Bearer token-1")
        self.assertEqual(human_call.kwargs["json"], {"lang": "nl"})

    @mock.patch("indephr_bridge.requests.request")
    def test_fetch_agent_messages_skips_visitor_messages(self, request):
        request.return_value = self._response({"data": {"messages": [
            {"uuid": "m1", "content": "visitor question", "author": {"type": "visitor"}},
            {"uuid": "m2", "text_content": "agent reply", "author": {"type": "agent", "first_name": "P"}},
        ]}})

        messages = indephr_bridge.fetch_agent_messages("conv-1", "token-1")

        self.assertEqual([m["uuid"] for m in messages], ["m2"])
        self.assertEqual(messages[0]["content"], "agent reply")

    @mock.patch("indephr_bridge.requests.request")
    def test_http_error_raises_bridge_error(self, request):
        request.return_value = self._response({"message": "Not allowed"}, status=403)

        with self.assertRaises(indephr_bridge.IndepHRBridgeError):
            indephr_bridge.send_message("conv-1", "token-1", "hi")


if __name__ == "__main__":
    unittest.main()
