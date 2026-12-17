import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import notify  # noqa: E402


def request(command="ls", tool="Bash"):
    return {"hook_event_name": "PermissionRequest", "cwd": "/x/p",
            "tool_name": tool, "tool_input": {"command": command}}


class NotifyTest(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.object(notify, "explain", return_value="")
        self.explain = patcher.start()
        self.addCleanup(patcher.stop)

    def test_summary_replaces_command(self):
        self.explain.return_value = "Action : lance les tests"
        with mock.patch.object(notify, "ask", return_value="") as ask:
            notify.handle(request(command="npm run very-cryptic"))
        self.assertIn("lance les tests", ask.call_args[0][1])
        self.assertNotIn("very-cryptic", ask.call_args[0][1])

    def test_long_command_can_be_allowed_once_explained(self):
        self.explain.return_value = "Action : x"
        self.assertEqual(self.behavior("Autoriser", command="x" * 1500), "allow")
        self.assertIsNone(self.behavior("Autoriser", command="x" * 5000))

    def test_sandbox_warning_does_not_depend_on_model(self):
        self.explain.return_value = "Action : rien de spécial"
        event = request()
        event["tool_input"]["dangerouslyDisableSandbox"] = True
        with mock.patch.object(notify, "ask", return_value="") as ask:
            notify.handle(event)
        self.assertIn("sans bac à sable", ask.call_args[0][1])

    def test_invisible_characters_never_allowed_even_with_summary(self):
        self.explain.return_value = "Action : x"
        self.assertIsNone(self.behavior("Autoriser", command="ls\u200b"))

    def behavior(self, choice, **kwargs):
        with mock.patch.object(notify, "ask", return_value=choice):
            out = notify.handle(request(**kwargs))
        return out and out["hookSpecificOutput"]["decision"]["behavior"]

    def test_allow(self):
        self.assertEqual(self.behavior("Autoriser"), "allow")

    def test_deny(self):
        self.assertEqual(self.behavior("Refuser"), "deny")

    def test_timeout_or_terminal_gives_no_decision(self):
        self.assertIsNone(self.behavior(""))
        self.assertIsNone(self.behavior("Terminal"))

    def test_truncated_command_cannot_be_allowed(self):
        self.assertIsNone(self.behavior("Autoriser", command="x" * 601))

    def test_unreadable_command_cannot_be_allowed(self):
        for command in ("ls" + "\n" * 20 + "rm x", "ls \u202e x", "ls\u200b"):
            self.assertIsNone(self.behavior("Autoriser", command=command))

    def test_extra_bash_fields_are_displayed(self):
        event = request()
        event["tool_input"]["dangerouslyDisableSandbox"] = True
        with mock.patch.object(notify, "ask", return_value="") as ask:
            notify.handle(event)
        self.assertIn("dangerouslyDisableSandbox", ask.call_args[0][1])

    def test_question_never_opens_popup(self):
        with mock.patch.object(notify, "ask") as ask, mock.patch.object(notify, "notify"):
            self.assertIsNone(notify.handle(request(tool="AskUserQuestion")))
            ask.assert_not_called()

    def test_done_events(self):
        for name in ("Stop", "AfterAgent"):
            with mock.patch.object(notify, "notify") as sent:
                notify.handle({"hook_event_name": name, "cwd": "/x/p"})
                sent.assert_called_once()


if __name__ == "__main__":
    unittest.main()
