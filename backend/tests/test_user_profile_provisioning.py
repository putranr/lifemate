import ast
import unittest
from pathlib import Path


class UserProfileProvisioningTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source = Path("src/main.py").read_text(encoding="utf-8")
        tree = ast.parse(source)

        node = next(
            item for item in tree.body
            if isinstance(item, ast.AsyncFunctionDef)
            and item.name == "save_user_message"
        )

        cls.function_source = ast.get_source_segment(source, node)

    def test_profile_insert_exists(self):
        self.assertIn(
            "INSERT INTO public.users (id)",
            self.function_source
        )

    def test_profile_insert_precedes_conversation_insert(self):
        profile_position = self.function_source.index(
            "INSERT INTO public.users (id)"
        )
        conversation_position = self.function_source.index(
            "INSERT INTO conversations"
        )
        self.assertLess(profile_position, conversation_position)

    def test_profile_insert_is_idempotent(self):
        self.assertIn(
            "ON CONFLICT (id) DO NOTHING",
            self.function_source
        )
        self.assertIn("(user_id,)", self.function_source)


if __name__ == "__main__":
    unittest.main()
