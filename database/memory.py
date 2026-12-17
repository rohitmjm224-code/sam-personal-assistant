
"""
Sam - Permanent Memory

Stores and retrieves information using SQLite.
"""

import sqlite3
from pathlib import Path
from datetime import datetime


# Locate the main project directory.
PROJECT_ROOT = Path(__file__).resolve().parent.parent

# Database file location.
DATABASE_PATH = PROJECT_ROOT / "database" / "sam_memory.db"


class Memory:

    def __init__(self):
        """Initialize Sam's memory database."""

        self.initialize_database()

    def initialize_database(self):
        """Create the memories table if it does not exist."""

        with sqlite3.connect(DATABASE_PATH) as connection:

            connection.execute("""
                CREATE TABLE IF NOT EXISTS memories (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    memory TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
            """)

    def save_memory(self, memory):
        """Save a new memory."""

        if not memory or not memory.strip():
            return

        with sqlite3.connect(DATABASE_PATH) as connection:

            connection.execute(
                """
                INSERT INTO memories (memory, created_at)
                VALUES (?, ?)
                """,
                (
                    memory.strip(),
                    datetime.now().isoformat(timespec="seconds")
                )
            )

        print("Memory saved successfully!")

    def get_all_memories(self):
        """Retrieve all saved memories."""

        with sqlite3.connect(DATABASE_PATH) as connection:

            cursor = connection.execute(
                """
                SELECT id, memory, created_at
                FROM memories
                ORDER BY id
                """
            )

            return cursor.fetchall()

    def delete_memory(self, memory_id):
        with sqlite3.connect(DATABASE_PATH) as connection:
            cursor = connection.execute(
                "DELETE FROM memories WHERE id = ?",
                (memory_id,)
            )

        if cursor.rowcount > 0:
            print("Memory deleted successfully!")
        else:
            print("Memory not found.")

if __name__ == "__main__":

    memory = Memory()

    print("\nTesting permanent memory...")

    print("\nMemories retrieved from the database:")

    for item in memory.get_all_memories():

        print(f"ID: {item[0]}")
        print(f"Memory: {item[1]}")
        print(f"Saved at: {item[2]}")
        print("-" * 40)
