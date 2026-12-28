"""Profile photos: made small and free of hidden data, and deleted when no longer used."""

import logging
import uuid
from datetime import timedelta
from io import BytesIO

from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _
from PIL import Image, ImageOps

from users.models import CustomUser

logger = logging.getLogger(__name__)

MAX_BYTES = 10 * 1024 * 1024  # also in frontend/src/api.ts
MAX_PIXELS = 50_000_000  # a small file can unpack into a huge image
FORMATS = ("JPEG", "PNG", "WEBP")  # also in ProfilePage.tsx and users/forms.py
SIZE = 512  # the longest side of the saved photo
FOLDER = "avatars"  # as in CustomUser.avatar


def _has_allowed_signature(file) -> bool:
    """Looks only at the first bytes. The name and content type are chosen by the sender."""
    file.seek(0)
    head = file.read(12)
    file.seek(0)
    return (
        head.startswith((b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n"))
        or (head[:4] == b"RIFF" and head[8:12] == b"WEBP")
    )


def process_avatar(file) -> ContentFile:
    """
    A new, small WebP image with only the pixels of the photo: no GPS position, phone
    model or original file name. Raises ValidationError.
    """
    if file.size > MAX_BYTES:
        raise ValidationError(_("The photo is too large. The limit is 10 MB."))
    try:
        if not _has_allowed_signature(file):
            raise ValidationError(_("The photo must be a JPEG, PNG or WebP file."))
        # Without `formats`, Pillow tries its other decoders on a file these three reject.
        with Image.open(file, formats=FORMATS) as image:
            if image.width * image.height > MAX_PIXELS:
                raise ValidationError(_("The photo has too many pixels. The limit is 50 megapixels."))
            image.draft("RGB", (SIZE * 2, SIZE * 2))  # reads large JPEG files faster
            image = ImageOps.exif_transpose(image)  # the rotation is in the hidden data too
            image = image.convert("RGBA" if image.has_transparency_data else "RGB")
            image.thumbnail((SIZE, SIZE))
            clean = Image.new(image.mode, image.size)
            clean.paste(image)
            output = BytesIO()
            clean.save(output, "WEBP", quality=85)
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        raise ValidationError(_("This photo is damaged or has an unknown format."))
    return ContentFile(output.getvalue(), name=f"{uuid.uuid4().hex}.webp")


def delete_photo_later(storage, name: str | None) -> None:
    """After the commit, because files cannot be rolled back. A failure is only logged."""
    if name:
        transaction.on_commit(lambda: storage.delete(name), robust=True)


def unused_photos(min_age: timedelta = timedelta(days=1)) -> list[str]:
    """
    Files no account uses, e.g. after a crash or a change in the admin site. New files are
    left out: they may belong to an upload that is being saved right now.
    """
    storage = CustomUser._meta.get_field("avatar").storage
    files = [name for name in _walk(storage, FOLDER)
             if storage.get_modified_time(name) <= timezone.now() - min_age]
    used = set(CustomUser.objects.exclude(avatar=None).values_list("avatar", flat=True))
    return [name for name in files if name not in used]


def delete_unused_photos(min_age: timedelta = timedelta(days=1)) -> int:
    storage = CustomUser._meta.get_field("avatar").storage
    names = unused_photos(min_age)
    for name in names:
        storage.delete(name)
    return len(names)


def clean_old_photos() -> int:
    """Process photos uploaded before process_avatar() existed."""
    count = 0
    for user in CustomUser.objects.exclude(avatar=None).exclude(avatar="").exclude(avatar__endswith=".webp"):
        storage, name = user.avatar.storage, user.avatar.name
        try:
            with storage.open(name) as file:
                photo = process_avatar(file)
        except (OSError, ValidationError) as exc:
            logger.warning("Photo of user %s was not processed: %s", user.pk, exc)
            continue
        with transaction.atomic():
            user.avatar = photo
            user.save(update_fields=["avatar"])
            delete_photo_later(storage, name)
        count += 1
    return count


def _walk(storage, folder: str):
    try:
        folders, files = storage.listdir(folder)
    except FileNotFoundError:
        return
    for name in files:
        yield f"{folder}/{name}"
    for name in folders:
        yield from _walk(storage, f"{folder}/{name}")
