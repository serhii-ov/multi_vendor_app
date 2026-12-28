import os
import tempfile
from datetime import timedelta
from io import BytesIO
from unittest import mock

from django.contrib import admin
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import RequestFactory, override_settings
from django.urls import reverse
from PIL import Image
from rest_framework.test import APITestCase

from users.services import (
    clean_old_photos, delete_account, delete_unused_photos, end_all_sessions, set_password,
)

User = get_user_model()
PASSWORD = "S3cure-pass-phrase"


def photo(size=(1200, 600), extra=b"", mode="RGB", fmt="JPEG"):
    exif = Image.Exif()
    exif[0x010F] = "PhoneMaker"
    exif[0x0112] = 6  # rotated by 90 degrees
    exif.get_ifd(0x8825)[1] = "N"
    out = BytesIO()
    Image.new(mode, size, "red").save(out, fmt, exif=exif)
    return SimpleUploadedFile("IMG_home.jpg", out.getvalue() + extra, "image/jpeg")


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class ProfileTests(APITestCase):
    def setUp(self):
        cache.clear()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        settings = override_settings(MEDIA_ROOT=folder.name)
        settings.enable()
        self.addCleanup(settings.disable)
        self.root = folder.name
        self.user = User.objects.create_user("a@example.com", PASSWORD, first_name="A", last_name="B")

    def patch(self, data, user=None, format="multipart"):
        self.client.force_authenticate(user or self.user)
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.patch(reverse("users:me"), data, format=format)

    def files(self):
        return [os.path.join(d, f) for d, _, names in os.walk(self.root) for f in names]

    # -- photos ---------------------------------------------------------------- #
    def test_photo_is_small_and_has_no_hidden_data(self):
        res = self.patch({"avatar": photo()})
        self.assertEqual(res.status_code, 200, res.data)
        [path] = self.files()
        self.assertNotIn("IMG_home", path)
        with Image.open(path) as image:
            self.assertEqual((image.format, image.size), ("WEBP", (256, 512)))  # turned upright
            self.assertEqual(dict(image.getexif()), {})
        with open(path, "rb") as file:
            self.assertNotIn(b"PhoneMaker", file.read())

    def test_transparent_photo(self):
        self.assertEqual(self.patch({"avatar": photo(mode="RGBA", fmt="PNG")}).status_code, 200)

    def test_old_file_is_deleted(self):
        for _ in range(3):
            self.patch({"avatar": photo()})
            self.assertEqual(len(self.files()), 1)
        self.patch({"first_name": "New"})
        self.assertEqual(len(self.files()), 1)
        self.patch({"avatar": None}, format="json")
        self.assertEqual(self.files(), [])
        self.patch({"avatar": photo()})
        with self.captureOnCommitCallbacks(execute=True):
            delete_account(self.user)
        self.assertEqual(self.files(), [])

    def test_bad_photos_are_rejected_and_the_old_one_stays(self):
        self.patch({"avatar": photo()})
        good = photo().read()
        for bad in (
            photo(extra=b"\0" * (10 * 1024 * 1024)),
            photo(size=(10_000, 5_001)),
            SimpleUploadedFile("cut.jpg", good[: len(good) // 2], "image/jpeg"),
        ):
            res = self.patch({"avatar": bad})
            self.assertEqual((res.status_code, list(res.data)), (400, ["avatar"]))
        self.assertEqual(len(self.files()), 1)

    def test_jpeg_png_and_webp_are_accepted(self):
        for fmt in ("JPEG", "PNG", "WEBP"):
            self.assertEqual(self.patch({"avatar": photo(fmt=fmt)}).status_code, 200, fmt)

    def test_jpeg_with_several_pictures_is_accepted(self):
        """Many phones save these. Pillow calls the format MPO."""
        out = BytesIO()
        Image.new("RGB", (60, 60)).save(
            out, "MPO", save_all=True, append_images=[Image.new("RGB", (60, 60))])
        file = SimpleUploadedFile("phone.jpg", out.getvalue(), "image/jpeg")
        self.assertEqual(self.patch({"avatar": file}).status_code, 200)

    def test_other_formats_are_rejected_before_decoding(self):
        for fmt in ("GIF", "BMP", "TIFF", "ICO", "TGA"):
            out = BytesIO()
            Image.new("RGB", (32, 32)).save(out, fmt)
            # The name and content type say JPEG
            file = SimpleUploadedFile("photo.jpg", out.getvalue(), "image/jpeg")
            with mock.patch("PIL.Image.open") as decode:
                res = self.patch({"avatar": file})
            decode.assert_not_called()
            self.assertEqual(res.status_code, 400, fmt)
            self.assertIn("JPEG, PNG or WebP", str(res.data["avatar"]))
        self.assertEqual(self.files(), [])

    def test_admin_site_has_the_same_check(self):
        request = RequestFactory().get("/")
        request.user = User.objects.create_superuser(
            "root@example.com", PASSWORD, first_name="R", last_name="T")
        form_class = admin.site.get_model_admin(User).get_form(request, self.user, change=True)

        def form(file):
            return form_class({}, {"avatar": file}, instance=self.user)

        out = BytesIO()
        Image.new("RGB", (32, 32)).save(out, "GIF")
        with mock.patch("PIL.Image.open") as decode:
            errors = form(SimpleUploadedFile("a.jpg", out.getvalue(), "image/jpeg")).errors
        decode.assert_not_called()
        self.assertIn("JPEG, PNG or WebP", str(errors["avatar"]))

        good = form(photo())
        self.assertNotIn("avatar", good.errors)
        self.assertTrue(good.cleaned_data["avatar"].name.endswith(".webp"))

    def test_unused_files_are_deleted_and_used_ones_kept(self):
        self.patch({"avatar": photo()})
        [used] = self.files()
        for name in ("avatars/2026/12/left.jpg", "other/keep.txt"):
            path = os.path.join(self.root, name)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            open(path, "w").close()
        self.assertEqual(delete_unused_photos(), 0)  # too new
        self.assertEqual(delete_unused_photos(timedelta(0)), 1)
        self.assertCountEqual(self.files(), [used, os.path.join(self.root, "other/keep.txt")])

    def test_photos_uploaded_earlier_can_be_cleaned(self):
        self.user.avatar.save("old.jpg", photo())
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(clean_old_photos(), 1)
        self.assertEqual(clean_old_photos(), 0)
        self.assertEqual([p.endswith(".webp") for p in self.files()], [True])

    # -- names ----------------------------------------------------------------- #
    def test_links_in_names_are_rejected(self):
        for field in ("first_name", "last_name"):
            res = self.patch({field: "https://evil.com"}, format="json")
            self.assertEqual((res.status_code, list(res.data)), (400, [field]))

    # -- saving a profile that was loaded before another change ------------------- #
    def test_profile_save_does_not_undo_security_changes(self):
        stale = User.objects.get(pk=self.user.pk)
        end_all_sessions(self.user)
        set_password(User.objects.get(pk=self.user.pk), "An0ther-pass-phrase")
        self.assertEqual(self.patch({"first_name": "New"}, stale, "json").status_code, 200)
        self.user.refresh_from_db()
        self.assertEqual((self.user.first_name, self.user.session_version), ("New", 1))
        self.assertTrue(self.user.check_password("An0ther-pass-phrase"))
