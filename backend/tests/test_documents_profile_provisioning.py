import ast
import unittest
from pathlib import Path


class DocumentsProfileProvisioningTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.path = Path("src/documents_api.py")
        cls.source = cls.path.read_text(encoding="utf-8")
        cls.tree = ast.parse(cls.source)

        cls.upload = next(
            node for node in cls.tree.body
            if isinstance(node, ast.AsyncFunctionDef)
            and node.name == "upload_document"
        )

        cls.block = ast.get_source_segment(
            cls.source,
            cls.upload
        )

    def test_upload_provisions_profile(self):
        self.assertIn(
            "INSERT INTO public.users (id)",
            self.block
        )

    def test_profile_is_created_before_document(self):
        profile = self.block.index(
            "INSERT INTO public.users"
        )

        document = self.block.index(
            "INSERT INTO public.documents"
        )

        self.assertLess(profile, document)

    def test_profile_creation_uses_authenticated_user_id(self):
        self.assertIn(
            'user_id = current_user["sub"]',
            self.block
        )

        self.assertIn(
            "(str(user_id),)",
            self.block
        )

    def test_profile_creation_is_idempotent(self):
        self.assertIn(
            "ON CONFLICT (id) DO NOTHING",
            self.block
        )


if __name__ == "__main__":
    unittest.main()
