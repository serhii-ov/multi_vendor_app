"""Checks that a fresh clone has everything it needs, and nothing that does not belong in Git."""

import subprocess
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase

ROOT = Path(settings.BASE_DIR)


def git(*args) -> list[str]:
    result = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True)
    return result.stdout.splitlines()


class RepositoryTests(SimpleTestCase):
    def setUp(self):
        if not (ROOT / ".git").exists():
            self.skipTest("Not a Git checkout")

    def test_every_template_is_in_git(self):
        templates = {
            path.relative_to(ROOT).as_posix()
            for app in ("users", "vendors", "bookings", "reviews", "complaints") for path in (ROOT / app / "templates").rglob("*")
            if path.is_file()
        }
        self.assertIn("users/templates/users/emails/confirm_email.txt", templates)
        self.assertEqual(templates - set(git("ls-files", "users", "vendors", "bookings", "reviews", "complaints")), set())

    def test_no_ignored_files_are_in_git(self):
        """Such as the virtual environment."""
        self.assertEqual(git("ls-files", "--cached", "--ignored", "--exclude-standard")[:5], [])

    def test_virtual_environment_is_ignored(self):
        self.assertEqual(git("check-ignore", ".multi_vendor_app/"), [".multi_vendor_app/"])


class RequirementsTests(SimpleTestCase):
    def test_postgresql_driver_is_listed(self):
        names = {line.split("==")[0].lower() for line in (ROOT / "requirements.txt").read_text().split()}
        self.assertIn("psycopg2-binary", names)
