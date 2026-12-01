import hashlib
import secrets
import tempfile
from pathlib import Path
from datetime import date

from src.db.db_manager import get_connection, init_db
from src.services.user_roles import (
    register_user,
    create_user_by_admin,
    authenticate_user,
    get_user_account,
    set_user_active,
    change_user_role,
)


def expect_error(function, expected_error):
    """Check that a function raises the expected exception."""
    try:
        function()
    except expected_error:
        return

    raise AssertionError(
        f"Expected {expected_error.__name__}, but no error was raised."
    )


def create_initial_admin(db_path):
    """
    Create the first administrator directly in the temporary
    database, simulating the initial application setup.
    """
    salt = secrets.token_hex(16)

    password_hash = hashlib.pbkdf2_hmac(
        "sha256",
        b"AdminPass123",
        bytes.fromhex(salt),
        310_000,
    ).hex()

    conn = get_connection(db_path)

    try:
        conn.execute(
            """
            INSERT INTO users (
                user_id, username, password_hash, salt,
                role, is_active, created_at
            )
            VALUES (?, ?, ?, ?, ?, 1, ?)
            """,
            (
                "admin1",
                "admin",
                password_hash,
                salt,
                "admin",
                date.today().isoformat(),
            ),
        )
        conn.commit()
    finally:
        conn.close()


def run_tests():
    with tempfile.TemporaryDirectory() as temp_dir:
        db_path = Path(temp_dir) / "test_users.db"

        schema_path = (
            Path(__file__).resolve().parent.parent
            / "src" / "db" / "schema.sql"
        )

        init_db(db_path=db_path, schema_path=schema_path)
        create_initial_admin(db_path)

        print("\n--- USER ACCOUNT TESTS ---\n")

        # TEST 1: Register a student.
        print("TEST 1: Student registration")

        student = register_user(
            username="student1",
            password="StudentPass123",
            role="student",
            db_path=db_path,
        )

        assert student["role"] == "student"
        assert student["is_active"] is True

        print("PASS: Student account created.")

        # TEST 2: Register a faculty account.
        print("\nTEST 2: Faculty registration")

        faculty = register_user(
            username="faculty1",
            password="FacultyPass123",
            role="faculty",
            db_path=db_path,
        )

        assert faculty["role"] == "faculty"

        print("PASS: Faculty account created.")

        # TEST 3: Prevent duplicate usernames.
        print("\nTEST 3: Duplicate username rejection")

        expect_error(
            lambda: register_user(
                "student1",
                "AnotherPass123",
                db_path=db_path,
            ),
            ValueError,
        )

        print("PASS: Duplicate username rejected.")

        # TEST 4: Prevent public administrator registration.
        print("\nTEST 4: Administrator registration restriction")

        expect_error(
            lambda: register_user(
                "fakeadmin",
                "AdminPass123",
                role="admin",
                db_path=db_path,
            ),
            ValueError,
        )

        print("PASS: Public registration cannot create admins.")

        # TEST 5: Password requirements.
        print("\nTEST 5: Password validation")

        expect_error(
            lambda: register_user(
                "shortpass",
                "123",
                db_path=db_path,
            ),
            ValueError,
        )

        print("PASS: Short passwords rejected.")

        # TEST 6: Successful sign-in.
        print("\nTEST 6: Successful sign-in")

        login = authenticate_user(
            "student1",
            "StudentPass123",
            db_path=db_path,
        )

        assert login is not None
        assert login["user_id"] == student["user_id"]
        assert login["role"] == "student"

        print("PASS: Correct credentials accepted.")

        # TEST 7: Incorrect password.
        print("\nTEST 7: Incorrect password")

        login = authenticate_user(
            "student1",
            "WrongPassword123",
            db_path=db_path,
        )

        assert login is None

        print("PASS: Incorrect password rejected.")

        # TEST 8: Nonexistent username.
        print("\nTEST 8: Unknown account")

        login = authenticate_user(
            "unknownuser",
            "SomePassword123",
            db_path=db_path,
        )

        assert login is None

        print("PASS: Unknown account rejected.")

        # TEST 9: Retrieve account without password information.
        print("\nTEST 9: Safe account retrieval")

        account = get_user_account(
            student["user_id"],
            db_path=db_path,
        )

        assert account is not None
        assert account["username"] == "student1"
        assert "password_hash" not in account
        assert "salt" not in account

        print("PASS: Account information retrieved safely.")

        # TEST 10: Create another administrator.
        print("\nTEST 10: Administrator creates an account")

        admin2 = create_user_by_admin(
            admin_id="admin1",
            username="admin2",
            password="AnotherAdmin123",
            role="admin",
            db_path=db_path,
        )

        assert admin2["role"] == "admin"

        print("PASS: Administrator successfully created another admin.")

        # TEST 11: Non-admin cannot create accounts through admin function.
        print("\nTEST 11: Administrator permission check")

        expect_error(
            lambda: create_user_by_admin(
                admin_id=student["user_id"],
                username="unauthorized",
                password="Password123",
                role="student",
                db_path=db_path,
            ),
            PermissionError,
        )

        print("PASS: Non-admin account cannot create users through admin function.")

        # TEST 12: Deactivate an account.
        print("\nTEST 12: Account deactivation")

        set_user_active(
            admin_id="admin1",
            user_id=student["user_id"],
            is_active=False,
            db_path=db_path,
        )

        account = get_user_account(
            student["user_id"],
            db_path=db_path,
        )

        assert account["is_active"] is False

        print("PASS: Student account deactivated.")

        # TEST 13: Inactive account cannot sign in.
        print("\nTEST 13: Inactive account login")

        login = authenticate_user(
            "student1",
            "StudentPass123",
            db_path=db_path,
        )

        assert login is None

        print("PASS: Inactive account cannot sign in.")

        # TEST 14: Reactivate an account.
        print("\nTEST 14: Account reactivation")

        set_user_active(
            admin_id="admin1",
            user_id=student["user_id"],
            is_active=True,
            db_path=db_path,
        )

        login = authenticate_user(
            "student1",
            "StudentPass123",
            db_path=db_path,
        )

        assert login is not None

        print("PASS: Reactivated account can sign in.")

        # TEST 15: Change a user's role.
        print("\nTEST 15: Role change")

        changed = change_user_role(
            admin_id="admin1",
            user_id=student["user_id"],
            new_role="faculty",
            db_path=db_path,
        )

        assert changed["old_role"] == "student"
        assert changed["new_role"] == "faculty"

        account = get_user_account(
            student["user_id"],
            db_path=db_path,
        )

        assert account["role"] == "faculty"

        print("PASS: Student role changed to faculty.")

        # TEST 16: Prevent changing your own administrator role.
        print("\nTEST 16: Self-role change restriction")

        expect_error(
            lambda: change_user_role(
                admin_id="admin1",
                user_id="admin1",
                new_role="student",
                db_path=db_path,
            ),
            ValueError,
        )

        print("PASS: Administrator cannot change their own role.")

        # TEST 17: Deactivated admin cannot use admin functions.
        print("\nTEST 17: Deactivated administrator permissions")

        set_user_active(
            admin_id="admin1",
            user_id=admin2["user_id"],
            is_active=False,
            db_path=db_path,
        )

        expect_error(
            lambda: create_user_by_admin(
                admin_id=admin2["user_id"],
                username="unauthorized2",
                password="Password123",
                role="student",
                db_path=db_path,
            ),
            PermissionError,
        )

        print("PASS: Deactivated administrator cannot manage accounts.")

        print("\n--- ALL USER ACCOUNT TESTS PASSED ---")


if __name__ == "__main__":
    run_tests()