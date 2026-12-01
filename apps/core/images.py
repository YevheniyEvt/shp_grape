"""
Cleanup of imagekit renditions (`ImageSpecField` cache files).

django-cleanup deletes original files of deleted or replaced images, but not the WebP renditions
imagekit generated from them. These signal handlers delete the renditions as well, after the
transaction commits (like django-cleanup), for every model that has `ImageSpecField`s.
"""

from functools import cache
from typing import Any

from django.db import models, transaction
from django.db.models.fields.files import FieldFile
from django.db.models.signals import post_delete, pre_save
from django.dispatch import receiver
from imagekit.cachefiles import ImageCacheFile
from imagekit.cachefiles.backends import CacheFileState
from imagekit.models.fields.utils import ImageSpecFileDescriptor


@cache
def spec_descriptors(model: type[models.Model]) -> tuple[ImageSpecFileDescriptor, ...]:
    """The `ImageSpecField`s of a model (including inherited ones)."""
    found: dict[str, ImageSpecFileDescriptor] = {}
    for klass in reversed(model.__mro__):
        for name, value in vars(klass).items():
            if isinstance(value, ImageSpecFileDescriptor):
                found[name] = value
    return tuple(found.values())


def rendition_files(
    model: type[models.Model], source_field: str, source: FieldFile
) -> list[ImageCacheFile]:
    """Cache files of every spec generated from `source` (an image of `source_field`)."""
    if not source or not source.name:
        return []
    return [
        ImageCacheFile(descriptor.field.get_spec(source=source))
        for descriptor in spec_descriptors(model)
        if descriptor.source_field_name == source_field
    ]


def delete_files(files: list[ImageCacheFile]) -> None:
    for file in files:
        file.storage.delete(file.name)
        # imagekit remembers which files exist: without this, a new photo with the same name
        # would never get its renditions.
        file.cachefile_backend.set_state(file, CacheFileState.DOES_NOT_EXIST)


def _schedule_delete(files: list[ImageCacheFile]) -> None:
    if files:
        transaction.on_commit(lambda: delete_files(files))


@receiver(post_delete, dispatch_uid="core_delete_renditions")
def delete_renditions_of_deleted(sender: type[models.Model], instance: Any, **kwargs: Any) -> None:
    sources = {descriptor.source_field_name for descriptor in spec_descriptors(sender)}
    files = [
        file
        for field in sources
        for file in rendition_files(sender, field, getattr(instance, field))
    ]
    _schedule_delete(files)


@receiver(pre_save, dispatch_uid="core_delete_replaced_renditions")
def delete_renditions_of_replaced(sender: type[models.Model], instance: Any, **kwargs: Any) -> None:
    if kwargs.get("raw") or instance.pk is None:
        return
    sources = {descriptor.source_field_name for descriptor in spec_descriptors(sender)}
    if not sources:
        return
    old = sender._default_manager.filter(pk=instance.pk).only(*sources).first()
    if old is None:
        return
    files = []
    for field in sources:
        previous = getattr(old, field)
        if previous and previous.name != getattr(instance, field).name:
            files += rendition_files(sender, field, previous)
    _schedule_delete(files)
