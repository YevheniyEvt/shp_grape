import io

import pytest
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from PIL import Image

from apps.catalog.models import VarietyPhoto
from apps.catalog.tests.factories import VarietyPhotoFactory
from apps.content.models import SiteSettings
from apps.core.images import rendition_files, spec_descriptors

pytestmark = pytest.mark.django_db


def jpeg(color: str) -> ContentFile:
    buffer = io.BytesIO()
    Image.new("RGB", (40, 30), color).save(buffer, "JPEG")
    return ContentFile(buffer.getvalue(), name=f"{color}.jpg")


def rendition_names(photo: VarietyPhoto) -> list[str]:
    return [file.name for file in rendition_files(VarietyPhoto, "image", photo.image)]


def test_spec_descriptors_are_found_per_model():
    assert {d.attname for d in spec_descriptors(VarietyPhoto)} == {"thumb", "medium", "large"}
    assert {d.source_field_name for d in spec_descriptors(SiteSettings)} == {
        "hero_image",
        "background_image",
    }


def test_renditions_are_deleted_with_the_photo(django_capture_on_commit_callbacks):
    photo = VarietyPhotoFactory()
    names = rendition_names(photo)
    assert len(names) == 3
    assert all(default_storage.exists(name) for name in names)

    with django_capture_on_commit_callbacks(execute=True):
        photo.delete()

    assert not any(default_storage.exists(name) for name in names)


def test_renditions_of_a_replaced_image_are_deleted(django_capture_on_commit_callbacks):
    photo = VarietyPhotoFactory()
    old = rendition_names(photo)

    with django_capture_on_commit_callbacks(execute=True):
        photo.image = jpeg("green")
        photo.save()

    assert not any(default_storage.exists(name) for name in old)
    assert all(default_storage.exists(name) for name in rendition_names(photo))


def test_other_saves_keep_renditions(django_capture_on_commit_callbacks):
    photo = VarietyPhotoFactory()
    names = rendition_names(photo)
    with django_capture_on_commit_callbacks() as callbacks:
        photo.alt = "New alt"
        photo.save()
        VarietyPhoto(pk=999_999, variety=photo.variety, image=photo.image.name).save()
    assert callbacks == []
    assert all(default_storage.exists(name) for name in names)


def test_models_without_images_or_empty_images_are_ignored(django_capture_on_commit_callbacks):
    settings = SiteSettings.get_solo()
    with django_capture_on_commit_callbacks() as callbacks:
        settings.tagline = "x"
        settings.save()
        settings.delete()
    assert callbacks == []
