 
import argparse
import json
import re
import secrets
import sys
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--scenario", required=True)
    parser.add_argument("--login-path", required=True)
    parser.add_argument("--target-path", required=True)
    parser.add_argument("--username", default="")
    parser.add_argument("--password", default="")
    parser.add_argument("--author-id", default="")
    parser.add_argument("--genre-id", default="")
    parser.add_argument("--language-id", default="")
    parser.add_argument(
        "--screenshot-dir",
        default="artifacts/e2e/screenshots",
    )
    args = parser.parse_args()

    screenshot_dir = Path(args.screenshot_dir)
    page = None

    expectations = {
        "public_homepage": {"status": 200, "title": "Local Library"},
        "anonymous_my_borrowed": {"redirect": "/accounts/login/"},
        "member_my_borrowed": {"status": 200, "h1": "Borrowed books"},
        "member_all_borrowed": {"status": 403},
        "librarian_all_borrowed": {
            "status": 200,
            "h1": "All Borrowed Books",
        },
    }

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)

        try:
            page = browser.new_page()

            if args.username:
                page.goto(args.base_url + args.login_path)
                page.locator('input[name="username"]').fill(args.username)
                page.locator('input[name="password"]').fill(args.password)
                page.locator('input[type="submit"]').click()
                page.locator("#logout-form").wait_for(state="visible")

            if args.scenario == "book_crud":
                result = run_book_crud(page, args)
            else:
                response = page.goto(
                    args.base_url + args.target_path
                )

                result = {
                    "scenario": args.scenario,
                    "status": response.status if response else None,
                    "url": page.url,
                    "title": page.title(),
                    "h1": (
                        page.locator("h1").first.inner_text()
                        if page.locator("h1").count()
                        else None
                    ),
                }

                expected = expectations[args.scenario]

                if "status" in expected:
                    assert result["status"] == expected["status"], (
                        f"Expected status {expected['status']}, "
                        f"got {result['status']}"
                    )

                if "title" in expected:
                    assert result["title"] == expected["title"], (
                        f"Expected title {expected['title']!r}, "
                        f"got {result['title']!r}"
                    )

                if "h1" in expected:
                    assert result["h1"] == expected["h1"], (
                        f"Expected heading {expected['h1']!r}, "
                        f"got {result['h1']!r}"
                    )

                if "redirect" in expected:
                    assert expected["redirect"] in result["url"], (
                        f"Expected redirect containing "
                        f"{expected['redirect']!r}, "
                        f"got {result['url']!r}"
                    )

            screenshot_dir.mkdir(parents=True, exist_ok=True)
            screenshot_path = (
                screenshot_dir / f"{args.scenario}-passed.png"
            )

            page.screenshot(
                path=str(screenshot_path),
                full_page=True,
            )

            result["screenshot"] = str(screenshot_path)

            print(json.dumps(result))

        except Exception as exc:
            if page is not None:
                try:
                    screenshot_dir.mkdir(parents=True, exist_ok=True)
                    screenshot_path = (
                        screenshot_dir / f"{args.scenario}-failure.png"
                    )
                    page.screenshot(
                        path=str(screenshot_path),
                        full_page=True,
                    )
                    print(
                        f"Failure screenshot: {screenshot_path}",
                        file=sys.stderr,
                    )
                except Exception as screenshot_exc:
                    print(
                        f"Screenshot capture failed: {screenshot_exc}",
                        file=sys.stderr,
                    )

            print(
                f"Browser scenario '{args.scenario}' failed: {exc}",
                file=sys.stderr,
            )
            raise

        finally:
            browser.close()


def generate_isbn():
    """Return a 13-digit ISBN-shaped value with a random per-run suffix."""
    return f"978{secrets.randbelow(10**10):010d}"


def run_book_crud(page, args):
    assert args.author_id, "Missing --author-id"
    assert args.genre_id, "Missing --genre-id"
    assert args.language_id, "Missing --language-id"

    created_title = "E2E CRUD Book"
    updated_title = "E2E CRUD Book Updated"

    response = page.goto(args.base_url + args.target_path)
    assert response is not None and response.status == 200
    assert page.locator("#id_title").is_visible(), (
        "Book creation form did not load"
    )

    create_isbn = generate_isbn()
    update_isbn = generate_isbn()
    while update_isbn == create_isbn:
        update_isbn = generate_isbn()

    page.locator("#id_title").fill(created_title)
    page.locator("#id_author").select_option(value=args.author_id)
    page.locator("#id_summary").fill("Created by Playwright E2E.")
    page.locator("#id_isbn").fill(create_isbn)
    page.locator("#id_genre").select_option(value=args.genre_id)
    page.locator("#id_language").select_option(value=args.language_id)
    page.locator('input[type="submit"]').click()

    # Capture the new book ID from CreateView's detail-page redirect.
    page.wait_for_url(re.compile(r".*/catalog/book/\d+/?$"))
    detail_path = urlparse(page.url).path
    match = re.fullmatch(r"/catalog/book/(\d+)/?", detail_path)
    assert match, f"Could not extract Book ID from redirect URL {page.url!r}"
    book_id = match.group(1)

    detail_response = page.goto(args.base_url + detail_path)
    assert detail_response is not None and detail_response.status == 200

    update_path = f"/catalog/book/{book_id}/update/"
    update_response = page.goto(args.base_url + update_path)
    assert update_response is not None and update_response.status == 200

    page.locator("#id_title").fill(updated_title)
    page.locator("#id_author").select_option(value=args.author_id)
    page.locator("#id_summary").fill("Updated by Playwright E2E.")
    page.locator("#id_isbn").fill(update_isbn)
    page.locator("#id_genre").select_option(value=args.genre_id)
    page.locator("#id_language").select_option(value=args.language_id)
    page.locator('input[type="submit"]').click()

    page.wait_for_url(re.compile(r".*/catalog/book/\d+/?$"))
    assert urlparse(page.url).path == detail_path

    delete_path = f"/catalog/book/{book_id}/delete/"
    delete_response = page.goto(args.base_url + delete_path)
    assert delete_response is not None and delete_response.status == 200
    page.locator("form input[type='submit']").click()
    page.wait_for_url("**/catalog/books/")

    deleted_response = page.goto(args.base_url + detail_path)
    assert deleted_response is not None and deleted_response.status == 404, (
        f"Expected deleted book detail to return 404, got "
        f"{deleted_response.status if deleted_response else None}"
    )

    return {
        "scenario": "book_crud",
        "status": deleted_response.status,
        "url": page.url,
        "book_id": book_id,
        "created": True,
        "updated": True,
        "deleted": True,
    }


if __name__ == "__main__":
    main()
