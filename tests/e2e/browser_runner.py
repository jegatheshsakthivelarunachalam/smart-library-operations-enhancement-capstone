
import argparse
import json
import re
import sys
from pathlib import Path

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


def run_book_crud(page, args):
    assert args.author_id, "Missing --author-id"
    assert args.genre_id, "Missing --genre-id"
    assert args.language_id, "Missing --language-id"

    created_title = "E2E CRUD Book"
    updated_title = "E2E CRUD Book Updated"

    # 1. Open the create form.
    response = page.goto(args.base_url + args.target_path)
    assert response is not None and response.status == 200
    assert page.locator("#id_title").is_visible(), (
    "Book creation form did not load"
     )

    # Confirm the staff navigation exposes Create book.
    page.get_by_role("link", name="Create book").wait_for(
        state="visible"
    )

    # 2. Fill and submit the create form.
    page.locator("#id_title").fill(created_title)
    page.locator("#id_author").select_option(value=args.author_id)
    page.locator("#id_summary").fill("Created by Playwright E2E.")
    page.locator("#id_isbn").fill("9781234567892")
    page.locator("#id_genre").select_option(value=args.genre_id)
    page.locator("#id_language").select_option(value=args.language_id)

    page.locator('input[type="submit"]').click()

    # 3. Find the created book in the public book list.
    page.goto(args.base_url + "/catalog/books/")

    created_link = page.get_by_role(
        "link",
        name=created_title,
        exact=True,
    )
    created_link.wait_for(state="visible")

    detail_path = created_link.get_attribute("href")
    assert detail_path is not None

    match = re.search(r"/catalog/book/(\d+)", detail_path)
    assert match, f"Could not extract Book ID from {detail_path!r}"

    book_id = match.group(1)

    # 4. Update the created book.
    update_path = f"/catalog/book/{book_id}/update/"
    page.goto(args.base_url + update_path)

    page.locator("#id_title").fill(updated_title)
    page.locator("#id_author").select_option(value=args.author_id)
    page.locator("#id_summary").fill("Updated by Playwright E2E.")
    page.locator("#id_isbn").fill("9781234567893")
    page.locator("#id_genre").select_option(value=args.genre_id)
    page.locator("#id_language").select_option(value=args.language_id)

    page.locator('input[type="submit"]').click()

    page.goto(args.base_url + "/catalog/books/")

    page.get_by_role(
        "link",
        name=updated_title,
        exact=True,
    ).wait_for(state="visible")

    updated = True

    # 5. Open the delete confirmation and delete the book.
    delete_path = f"/catalog/book/{book_id}/delete/"
    page.goto(args.base_url + delete_path)

    assert page.locator("h1").inner_text() == "Delete Book"
    page.get_by_text(
        f"Are you sure you want to delete the book: {updated_title}?",
        exact=True,
    ).wait_for(state="visible")

    page.locator(
        'input[type="submit"][value="Yes, delete."]'
    ).click()

    # 6. Confirm the book no longer appears in the list.
    page.wait_for_url("**/catalog/books/")
    assert page.get_by_role(
        "link",
        name=updated_title,
        exact=True,
    ).count() == 0

    return {
        "scenario": "book_crud",
        "status": 200,
        "url": page.url,
        "title": page.title(),
        "h1": page.locator("h1").first.inner_text(),
        "book_id": book_id,
        "created": True,
        "updated": updated,
        "deleted": True,
    }


if __name__ == "__main__":
    main()
