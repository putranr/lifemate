import ast
import unittest
from pathlib import Path


CRUD_NAMES = (
    "list_memories",
    "create_memory",
    "update_memory",
    "delete_memory",
)


class MemoryCrudAuthenticationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = Path("src/memory_api.py").read_text(encoding="utf-8")
        cls.tree = ast.parse(cls.source)
        cls.functions = {
            node.name: node
            for node in cls.tree.body
            if isinstance(node, ast.AsyncFunctionDef)
        }

    def test_all_crud_functions_exist(self):
        for name in CRUD_NAMES:
            with self.subTest(function=name):
                self.assertIn(name, self.functions)

    def test_all_crud_functions_require_auth_dependency(self):
        for name in CRUD_NAMES:
            with self.subTest(function=name):
                node = self.functions[name]
                defaults = list(node.args.defaults)
                defaults.extend(
                    value for value in node.args.kw_defaults
                    if value is not None
                )

                found = any(
                    isinstance(value, ast.Call)
                    and isinstance(value.func, ast.Name)
                    and value.func.id == "Depends"
                    and value.args
                    and isinstance(value.args[0], ast.Name)
                    and value.args[0].id == "get_current_user"
                    for value in defaults
                )

                self.assertTrue(found)

    def test_crud_functions_use_verified_jwt_subject(self):
        for name in CRUD_NAMES:
            with self.subTest(function=name):
                node = self.functions[name]
                source = ast.get_source_segment(self.source, node)

                self.assertIn(
                    'user_id = current_user["sub"]',
                    source
                )
                self.assertNotIn("DEFAULT_USER_ID", source)

    def test_auth_imports_exist(self):
        self.assertIn(
            "from auth import get_current_user",
            self.source
        )
        self.assertIn(
            "from fastapi import APIRouter, Depends",
            self.source
        )

    def test_legacy_constant_remains_for_unmigrated_suggestions(self):
        # Suggestion routes are deliberately out of scope in Stage 2B.1.
        self.assertIn("DEFAULT_USER_ID =", self.source)
        self.assertIn(
            "async def save_memory_suggestion(",
            self.source
        )


if __name__ == "__main__":
    unittest.main()
