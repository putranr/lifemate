import ast
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def read_source(name):
    path = ROOT / "src" / name
    return path.read_text(encoding="utf-8")


def get_function(source, function_name):
    tree = ast.parse(source)

    found = [
        node for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name == function_name
    ]

    if len(found) != 1:
        raise AssertionError(
            f"{function_name} harus ditemukan tepat satu kali."
        )

    return ast.get_source_segment(source, found[0]), found[0]


def parameter_names(node):
    return [arg.arg for arg in node.args.args]


class MainUserScopingTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.main = read_source("main.py")

    def test_default_user_constant_removed_from_main(self):
        self.assertNotIn("DEFAULT_USER_ID", self.main)

    def test_save_user_message_requires_user_id(self):
        source, node = get_function(
            self.main, "save_user_message"
        )

        self.assertIn("user_id", parameter_names(node))
        self.assertNotIn("DEFAULT_USER_ID", source)
        self.assertGreaterEqual(
            source.count("AND user_id = %s::uuid"), 3
        )

    def test_assistant_message_uses_owner_id(self):
        source, node = get_function(
            self.main, "save_assistant_message"
        )

        self.assertIn("user_id", parameter_names(node))
        self.assertNotIn("DEFAULT_USER_ID", source)

    def test_active_memories_are_user_scoped(self):
        source, node = get_function(
            self.main, "load_active_memories"
        )

        self.assertIn("user_id", parameter_names(node))
        self.assertIn("WHERE user_id = %s::uuid", source)

    def test_chat_requires_auth_dependency(self):
        source, node = get_function(self.main, "chat")

        self.assertIn("current_user", parameter_names(node))
        self.assertIn("Depends(get_current_user)", source)
        self.assertIn('user_id = current_user["sub"]', source)

    def test_chat_passes_user_id_to_internal_helpers(self):
        source, _ = get_function(self.main, "chat")

        for helper in (
            "save_user_message",
            "load_active_memories",
            "save_memory_suggestion",
            "save_assistant_message",
        ):
            self.assertIn(helper, source)

        self.assertIn("env,\n            user_id,", source)

    def test_conversation_list_requires_auth(self):
        source, node = get_function(
            self.main, "list_conversations"
        )

        self.assertIn("current_user", parameter_names(node))
        self.assertIn("Depends(get_current_user)", source)
        self.assertIn("WHERE user_id = %s::uuid", source)

    def test_conversation_messages_are_user_scoped(self):
        source, node = get_function(
            self.main, "get_conversation_messages"
        )

        self.assertIn("current_user", parameter_names(node))
        self.assertIn("Depends(get_current_user)", source)
        self.assertGreaterEqual(
            source.count("AND user_id = %s::uuid"), 2
        )


class MemorySuggestionWriterTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.memory = read_source("memory_api.py")

    def test_internal_writer_requires_user_id(self):
        source, node = get_function(
            self.memory, "save_memory_suggestion"
        )

        self.assertIn("user_id", parameter_names(node))
        self.assertNotIn("DEFAULT_USER_ID", source)

    def test_other_memory_routes_remain_out_of_scope(self):
        # Tahap 2A sengaja belum mengubah endpoint router.
        self.assertIn("DEFAULT_USER_ID", self.memory)


if __name__ == "__main__":
    unittest.main(verbosity=2)
