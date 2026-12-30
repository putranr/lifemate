import ast
import unittest
from pathlib import Path


class MemorySuggestionsAuthenticationTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.path = Path("src/memory_api.py")
        cls.source = cls.path.read_text(encoding="utf-8")
        cls.tree = ast.parse(cls.source)
        cls.functions = {
            node.name: node
            for node in cls.tree.body
            if isinstance(node, ast.AsyncFunctionDef)
        }

    def get_function(self, name):
        self.assertIn(name, self.functions)
        return self.functions[name]

    def strings(self, node):
        return [
            item.value
            for item in ast.walk(node)
            if isinstance(item, ast.Constant)
            and isinstance(item.value, str)
        ]

    def test_all_suggestion_routes_exist(self):
        for name in (
            "list_memory_suggestions",
            "approve_memory_suggestion",
            "reject_memory_suggestion",
        ):
            self.get_function(name)

    def test_all_suggestion_routes_require_auth_dependency(self):
        for name in (
            "list_memory_suggestions",
            "approve_memory_suggestion",
            "reject_memory_suggestion",
        ):
            node = self.get_function(name)
            args = node.args.args
            defaults = node.args.defaults

            offset = len(args) - len(defaults)
            current_user = next(
                (
                    (index, arg)
                    for index, arg in enumerate(args)
                    if arg.arg == "current_user"
                ),
                None
            )

            self.assertIsNotNone(current_user, name)

            index, _ = current_user
            default_index = index - offset
            self.assertGreaterEqual(default_index, 0)

            default = defaults[default_index]

            self.assertIsInstance(default, ast.Call)
            self.assertIsInstance(default.func, ast.Name)
            self.assertEqual(default.func.id, "Depends")
            self.assertIsInstance(default.args[0], ast.Name)
            self.assertEqual(
                default.args[0].id,
                "get_current_user"
            )

    def test_routes_extract_verified_jwt_subject(self):
        for name in (
            "list_memory_suggestions",
            "approve_memory_suggestion",
            "reject_memory_suggestion",
        ):
            node = self.get_function(name)
            source = ast.get_source_segment(self.source, node)

            self.assertIn(
                'user_id = current_user["sub"]',
                source,
                name
            )

    def test_routes_do_not_use_default_user_id(self):
        for name in (
            "list_memory_suggestions",
            "approve_memory_suggestion",
            "reject_memory_suggestion",
        ):
            node = self.get_function(name)
            source = ast.get_source_segment(self.source, node)

            self.assertNotIn("DEFAULT_USER_ID", source, name)

    def test_list_suggestions_is_user_scoped(self):
        node = self.get_function("list_memory_suggestions")
        sql = "\n".join(self.strings(node))

        self.assertIn("FROM memory_suggestions", sql)
        self.assertIn("WHERE user_id = %s::uuid", sql)

    def test_approve_checks_suggestion_and_target_ownership(self):
        node = self.get_function("approve_memory_suggestion")
        sql = "\n".join(self.strings(node))

        self.assertIn("FROM memory_suggestions", sql)
        self.assertIn("FROM memories", sql)
        self.assertIn("UPDATE memories", sql)
        self.assertIn("UPDATE memory_suggestions", sql)

        self.assertGreaterEqual(
            sql.count("AND user_id = %s::uuid"),
            4
        )

    def test_reject_checks_suggestion_ownership(self):
        node = self.get_function("reject_memory_suggestion")
        sql = "\n".join(self.strings(node))

        self.assertIn("FROM memory_suggestions", sql)
        self.assertIn("UPDATE memory_suggestions", sql)

        self.assertGreaterEqual(
            sql.count("AND user_id = %s::uuid"),
            2
        )

    def test_suggestion_writer_still_receives_user_id(self):
        node = self.get_function("save_memory_suggestion")

        arguments = [arg.arg for arg in node.args.args]
        self.assertIn("user_id", arguments)

        sql = "\n".join(self.strings(node))
        self.assertIn("INSERT INTO memory_suggestions", sql)
        self.assertIn("user_id", sql)

    def test_auth_imports_exist(self):
        self.assertIn("from auth import get_current_user", self.source)
        self.assertIn("Depends", self.source)

    def test_legacy_constant_definition_is_preserved(self):
        self.assertIn(
            'DEFAULT_USER_ID = "00000000-0000-4000-8000-000000000001"',
            self.source
        )


if __name__ == "__main__":
    unittest.main()
