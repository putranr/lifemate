import ast
import unittest
from pathlib import Path


class DocumentsAuthenticationTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.path = Path("src/documents_api.py")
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

    def test_all_six_document_routes_exist(self):
        for name in (
            "upload_document",
            "list_documents",
            "download_document",
            "get_document",
            "delete_document",
            "process_document",
        ):
            self.get_function(name)

    def test_all_document_routes_require_verified_authentication(self):
        names = (
            "upload_document",
            "list_documents",
            "download_document",
            "get_document",
            "delete_document",
            "process_document",
        )

        for name in names:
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
                None,
            )

            self.assertIsNotNone(current_user, name)

            index, _ = current_user
            default_index = index - offset

            self.assertGreaterEqual(default_index, 0, name)

            default = defaults[default_index]

            self.assertIsInstance(default, ast.Call, name)
            self.assertEqual(default.func.id, "Depends", name)
            self.assertEqual(
                default.args[0].id,
                "get_current_user",
                name,
            )

    def test_all_routes_extract_verified_user_subject(self):
        names = (
            "upload_document",
            "list_documents",
            "download_document",
            "get_document",
            "delete_document",
            "process_document",
        )

        for name in names:
            source = ast.get_source_segment(
                self.source,
                self.get_function(name),
            )

            self.assertIn(
                'user_id = current_user["sub"]',
                source,
                name,
            )

    def test_no_default_user_reference_remains(self):
        self.assertNotIn("DEFAULT_USER_ID", self.source)

    def test_document_row_helper_requires_user_id(self):
        node = self.get_function("get_document_row")
        arguments = [arg.arg for arg in node.args.args]

        self.assertEqual(
            arguments,
            ["env", "document_id", "user_id"],
        )

        sql = "\n".join(self.strings(node))
        self.assertIn("FROM public.documents", sql)
        self.assertIn("AND user_id = %s::uuid", sql)

    def test_all_document_row_calls_pass_user_id(self):
        found = []

        for node in ast.walk(self.tree):
            if not isinstance(node, ast.Call):
                continue

            if isinstance(node.func, ast.Name):
                if node.func.id == "get_document_row":
                    found.append(node)

        self.assertEqual(len(found), 4)

        for call in found:
            self.assertEqual(len(call.args), 3)

            self.assertIsInstance(call.args[2], ast.Name)
            self.assertEqual(call.args[2].id, "user_id")

    def test_upload_r2_key_uses_authenticated_user_id(self):
        node = self.get_function("upload_document")
        source = ast.get_source_segment(self.source, node)

        self.assertIn(
            'f"users/{user_id}/documents/"',
            source,
        )

    def test_upload_database_insert_uses_user_id(self):
        node = self.get_function("upload_document")
        sql = "\n".join(self.strings(node))

        self.assertIn("INSERT INTO public.documents", sql)
        self.assertIn("user_id", sql)

        source = ast.get_source_segment(self.source, node)
        self.assertIn("str(user_id)", source)

    def test_list_documents_is_user_scoped(self):
        node = self.get_function("list_documents")
        source = ast.get_source_segment(self.source, node)

        self.assertIn(
            'conditions = ["user_id = %s::uuid"]',
            source,
        )
        self.assertIn("params = [str(user_id)]", source)

    def test_download_checks_owner_before_storage_access(self):
        node = self.get_function("download_document")
        source = ast.get_source_segment(self.source, node)

        self.assertIn(
            "get_document_row(env, document_id, user_id)",
            source,
        )
        self.assertIn("await bucket.get(storage_key)", source)

        self.assertLess(
            source.index("get_document_row("),
            source.index("await bucket.get("),
        )

    def test_document_tasks_are_user_scoped(self):
        node = self.get_function("get_document")
        sql = "\n".join(self.strings(node))
        source = ast.get_source_segment(self.source, node)

        self.assertIn("FROM public.document_tasks", sql)
        self.assertIn("AND user_id = %s::uuid", sql)
        self.assertIn("str(user_id)", source)

    def test_delete_is_user_scoped(self):
        node = self.get_function("delete_document")
        sql = "\n".join(self.strings(node))

        self.assertIn("DELETE FROM public.documents", sql)
        self.assertIn("AND user_id = %s::uuid", sql)

    def test_process_document_uses_user_id_everywhere(self):
        node = self.get_function("process_document")
        source = ast.get_source_segment(self.source, node)
        sql = "\n".join(self.strings(node))

        self.assertIn("get_document_row(env, document_id, user_id)", source)
        self.assertIn("UPDATE public.documents", sql)
        self.assertGreaterEqual(
            sql.count("AND user_id = %s::uuid"),
            3,
        )

        persist_calls = [
            item
            for item in ast.walk(node)
            if isinstance(item, ast.Call)
            and isinstance(item.func, ast.Name)
            and item.func.id == "persist_document_analysis"
        ]

        self.assertEqual(len(persist_calls), 1)

        user_id_keywords = [
            keyword
            for keyword in persist_calls[0].keywords
            if keyword.arg == "user_id"
        ]

        self.assertEqual(len(user_id_keywords), 1)
        self.assertIsInstance(user_id_keywords[0].value, ast.Name)
        self.assertEqual(user_id_keywords[0].value.id, "user_id")

    def test_analysis_storage_keeps_owner_scoping(self):
        path = Path("src/document_intelligence_store.py")
        source = path.read_text(encoding="utf-8")
        tree = ast.parse(source)

        function = next(
            node
            for node in tree.body
            if isinstance(node, ast.FunctionDef)
            and node.name == "persist_document_analysis"
        )

        arguments = [arg.arg for arg in function.args.args]
        self.assertIn("user_id", arguments)

        sql = "\n".join(self.strings(function))

        self.assertIn("FROM public.document_tasks", sql)
        self.assertIn("UPDATE public.document_tasks", sql)
        self.assertIn("UPDATE public.documents", sql)

        self.assertGreaterEqual(
            sql.count("AND user_id = %s::uuid"),
            3,
        )


if __name__ == "__main__":
    unittest.main()
