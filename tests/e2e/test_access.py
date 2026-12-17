
import json
import subprocess
import sys
from pathlib import Path

import pytest

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.urls import reverse

from catalog.models import Author, Genre, Language


User = get_user_model()

MEMBER_USERNAME = "e2e_member"
MEMBER_PASSWORD = "E2E-Test-Password-2026"

BROWSER_RUNNER = Path(__file__).with_name("browser_runner.py")


@pytest.fixture
def member(transactional_db):
    return User.objects.create_user(
        username=MEMBER_USERNAME,
        password=MEMBER_PASSWORD,
    )


@pytest.fixture
def librarian(transactional_db):
    user = User.objects.create_user(
        username="e2e_librarian",
        password=MEMBER_PASSWORD,
    )
    permission = Permission.objects.get(
        content_type__app_label="catalog",
        codename="can_mark_returned",
    )
    user.user_permissions.add(permission)
    return user


@pytest.fixture
def book_crud_user(transactional_db):
    user = User.objects.create_user(
        username="e2e_book_admin",
        password=MEMBER_PASSWORD,
        is_staff=True,
    )

    permissions = Permission.objects.filter(
        content_type__app_label="catalog",
        codename__in=[
            "add_book",
            "change_book",
            "delete_book",
        ],
    )

    assert permissions.count() == 3
    user.user_permissions.add(*permissions)

    author = Author.objects.create(
        first_name="E2E",
        last_name="Author",
    )
    genre = Genre.objects.create(
        name="E2E CRUD Genre",
    )
    language = Language.objects.create(
        name="E2E CRUD Language",
    )

    return {
        "username": "e2e_book_admin",
        "author_id": author.pk,
        "genre_id": genre.pk,
        "language_id": language.pk,
    }


def run_browser(
    live_server,
    scenario,
    target_path,
    username=None,
    extra_args=None,
):
    command = [
        sys.executable,
        str(BROWSER_RUNNER),
        "--base-url", live_server.url,
        "--scenario", scenario,
        "--login-path", reverse("login"),
        "--target-path", target_path,
        "--screenshot-dir", "artifacts/e2e/screenshots",
        "--username", username or "",
        "--password", MEMBER_PASSWORD if username else "",
    ]

    if extra_args:
        command.extend(extra_args)

    completed = subprocess.run(
        command,
        capture_output=True,
        text=True,
        timeout=120,
    )

    assert completed.returncode == 0, (
        f"Browser subprocess failed.\n"
        f"STDOUT:\n{completed.stdout}\n"
        f"STDERR:\n{completed.stderr}"
    )

    try:
        return json.loads(completed.stdout)
    except json.JSONDecodeError as exc:
        pytest.fail(
            f"Browser runner did not return valid JSON: {exc}\n"
            f"STDOUT:\n{completed.stdout}\n"
            f"STDERR:\n{completed.stderr}"
        )


@pytest.mark.django_db(transaction=True)
def test_public_catalog_homepage(live_server):
    result = run_browser(
        live_server,
        "public_homepage",
        "/catalog/",
    )

    assert result["status"] == 200
    assert result["title"] == "Local Library"


@pytest.mark.django_db(transaction=True)
def test_anonymous_member_is_redirected_to_login(live_server):
    result = run_browser(
        live_server,
        "anonymous_my_borrowed",
        reverse("my-borrowed"),
    )

    assert "/accounts/login/" in result["url"]


@pytest.mark.django_db(transaction=True)
def test_authenticated_member_can_open_my_borrowed_books(
    live_server, member
):
    result = run_browser(
        live_server,
        "member_my_borrowed",
        reverse("my-borrowed"),
        username=MEMBER_USERNAME,
    )

    assert result["status"] == 200
    assert result["h1"] == "Borrowed books"


@pytest.mark.django_db(transaction=True)
def test_member_without_permission_cannot_open_all_borrowed(
    live_server, member
):
    result = run_browser(
        live_server,
        "member_all_borrowed",
        reverse("all-borrowed"),
        username=MEMBER_USERNAME,
    )

    assert result["status"] == 403


@pytest.mark.django_db(transaction=True)
def test_librarian_with_permission_can_open_all_borrowed(
    live_server, librarian
):
    result = run_browser(
        live_server,
        "librarian_all_borrowed",
        reverse("all-borrowed"),
        username="e2e_librarian",
    )

    assert result["status"] == 200
    assert result["h1"] == "All Borrowed Books"


@pytest.mark.django_db(transaction=True)
def test_staff_user_can_complete_book_crud_workflow(
    live_server, book_crud_user
):
    result = run_browser(
        live_server,
        "book_crud",
        reverse("book-create"),
        username=book_crud_user["username"],
        extra_args=[
            "--author-id", str(book_crud_user["author_id"]),
            "--genre-id", str(book_crud_user["genre_id"]),
            "--language-id", str(book_crud_user["language_id"]),
        ],
    )

    assert result["created"] is True
    assert result["updated"] is True
    assert result["deleted"] is True
