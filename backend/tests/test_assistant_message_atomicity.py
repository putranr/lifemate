import unittest
from pathlib import Path


class AssistantMessageAtomicityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = Path("src/main.py").read_text(encoding="utf-8")
        start = cls.source.index("async def save_assistant_message(")
        end = cls.source.index("\nasync def load_active_memories(", start)
        cls.function_source = cls.source[start:end]

    def test_owner_update_precedes_message_insert(self):
        source = self.function_source
        update_pos = source.index("UPDATE conversations")
        guard_pos = source.index("if cursor.rowcount != 1")
        insert_pos = source.index("INSERT INTO messages")

        self.assertLess(update_pos, guard_pos)
        self.assertLess(guard_pos, insert_pos)

    def test_owner_filter_and_active_conversation_check(self):
        source = self.function_source
        update = source[
            source.index("UPDATE conversations"):
            source.index("if cursor.rowcount != 1")
        ]

        self.assertIn("AND user_id = %s::uuid", update)
        self.assertIn("AND archived_at IS NULL", update)

    def test_failed_owner_check_returns_not_found(self):
        source = self.function_source
        guard = source[
            source.index("if cursor.rowcount != 1"):
            source.index("INSERT INTO messages")
        ]

        self.assertIn("raise HTTPException", guard)
        self.assertIn("status_code=404", guard)


if __name__ == "__main__":
    unittest.main()
