"""Bulk import of variety photos from a ZIP archive, and the price list."""

import io
import zipfile
from decimal import Decimal

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from openpyxl import load_workbook
from PIL import Image

from apps.catalog import photo_import, pricelist
from apps.catalog.models import VarietyPhoto
from apps.catalog.tests.factories import VarietyFactory
from apps.content.models import SiteSettings
from apps.inventory.tests.factories import add_product

pytestmark = pytest.mark.django_db

PHOTOS = "admin:catalog_variety_photos"


def image(color: str, image_format: str = "JPEG") -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (20, 10), color).save(buffer, image_format)
    return buffer.getvalue()


def archive(files: dict[str, bytes]) -> io.BytesIO:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as target:
        for name, content in files.items():
            target.writestr(name, content)
    buffer.seek(0)
    return buffer


@pytest.fixture(autouse=True)
def _empty_storage(settings):
    """File names matter here, and the in-memory storage is shared by all tests of a process."""
    settings.STORAGES = {**settings.STORAGES}


@pytest.fixture
def variety():
    return VarietyFactory(name_uk="Рубін")


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("rubin.jpg", ("rubin", 0)),
        ("rubin_2.JPG", ("rubin", 2)),
        ("folder/rubin-2_10.webp", ("rubin-2", 10)),
        ("folder\\Rubin_1.png", ("rubin", 1)),
        ("rubin.gif", None),
        ("рубін.jpg", None),
        ("rubin_x.jpg", None),
        ("rubin", None),
    ],
)
def test_parse_name(name, expected):
    assert photo_import.parse_name(name) == expected


def test_photos_are_added_in_the_order_of_their_numbers(variety):
    other = VarietyFactory(name_uk="Агат")
    report = photo_import.import_photos(
        archive(
            {
                "photos/rubin_10.jpg": image("red"),
                "photos/rubin_2.jpg": image("green"),
                "ahat.png": image("blue", "PNG"),
                "photos/": b"",
                "__MACOSX/rubin_1.jpg": b"junk",
                ".DS_Store": b"junk",
            }
        )
    )
    assert not report.errors
    assert report.added == [
        ("ahat.png", "Агат"),
        ("photos/rubin_2.jpg", "Рубін"),
        ("photos/rubin_10.jpg", "Рубін"),
    ]
    photos = list(variety.photos.order_by("order"))
    assert [photo.image.name.split("/")[-1].split(".")[0] for photo in photos] == [
        "rubin_2",
        "rubin_10",
    ]
    assert [photo.is_main for photo in photos] == [True, False]
    assert other.photos.count() == 1


def test_the_same_archive_again_adds_nothing(variety):
    files = {"rubin_1.jpg": image("red"), "rubin_2.jpg": image("green")}
    photo_import.import_photos(archive(files))
    report = photo_import.import_photos(archive({**files, "rubin_3.jpg": image("blue")}))
    assert report.duplicates == ["rubin_1.jpg", "rubin_2.jpg"]
    assert [name for name, _variety in report.added] == ["rubin_3.jpg"]
    assert variety.photos.count() == 3


def test_copies_inside_one_archive_are_added_once(variety):
    report = photo_import.import_photos(
        archive({"rubin_1.jpg": image("red"), "rubin_2.jpg": image("red")})
    )
    assert report.duplicates == ["rubin_2.jpg"]
    assert variety.photos.count() == 1


def test_a_missing_file_of_an_old_photo_does_not_block_the_import(variety):
    VarietyPhoto.objects.bulk_create(
        [VarietyPhoto(variety=variety, image="varieties/gone.jpg", width=1, height=1)]
    )
    report = photo_import.import_photos(archive({"rubin_1.jpg": image("red")}))
    assert not report.errors
    assert variety.photos.count() == 2


def test_dry_run_saves_nothing(variety):
    report = photo_import.import_photos(archive({"rubin.jpg": image("red")}), dry_run=True)
    assert len(report.added) == 1
    assert variety.photos.count() == 0


@pytest.mark.parametrize(
    ("name", "content"),
    [
        ("nemaie_1.jpg", image("red")),
        ("rubin_2.jpg", b"<script>alert(1)</script>"),
        ("notes.txt", b"text"),
    ],
)
def test_any_error_cancels_the_whole_archive(variety, name, content):
    report = photo_import.import_photos(archive({"rubin_1.jpg": image("red"), name: content}))
    assert [file for file, _reason in report.errors] == [name]
    assert variety.photos.count() == 0


def test_large_files_are_not_unpacked(variety, monkeypatch):
    monkeypatch.setattr(photo_import, "MAX_FILE_SIZE", 1024)
    report = photo_import.import_photos(archive({"rubin.jpg": b"0" * 1025}))
    assert len(report.errors) == 1


def test_archive_limits(variety, monkeypatch):
    files = {"rubin_1.jpg": image("red"), "rubin_2.jpg": image("green")}
    monkeypatch.setattr(photo_import, "MAX_TOTAL_SIZE", len(image("red")) + 1)
    with pytest.raises(photo_import.ArchiveError):
        photo_import.import_photos(archive(files))
    monkeypatch.setattr(photo_import, "MAX_FILES", 1)
    with pytest.raises(photo_import.ArchiveError):
        photo_import.import_photos(archive(files))
    assert variety.photos.count() == 0


@pytest.mark.parametrize("content", [b"not a zip", archive({}).getvalue()])
def test_wrong_archives(content):
    with pytest.raises(photo_import.ArchiveError):
        photo_import.import_photos(io.BytesIO(content))


def test_damaged_member_is_an_error(variety):
    content = image("red")
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_STORED) as target:
        target.writestr("rubin.jpg", content)
    data = bytearray(buffer.getvalue())
    position = data.index(content) + 5
    data[position] ^= 0xFF
    report = photo_import.import_photos(io.BytesIO(bytes(data)))
    assert len(report.errors) == 1
    assert variety.photos.count() == 0


def upload(client, files, **data):
    file = SimpleUploadedFile("photos.zip", archive(files).getvalue())
    return client.post(reverse(PHOTOS), {"archive": file, **data})


def test_admin_page_checks_first_and_then_adds(admin_client, variety):
    assert admin_client.get(reverse("admin:catalog_variety_import_photos")).status_code == 200
    files = {"rubin_1.jpg": image("red")}

    html = upload(admin_client, files, check_only="on").content.decode()
    assert "Можна додати 1 фото" in html
    assert variety.photos.count() == 0

    assert "Додано 1 фото" in upload(admin_client, files).content.decode()
    assert variety.photos.count() == 1


def test_admin_page_shows_errors(admin_client, variety):
    html = upload(admin_client, {"nemaie.jpg": image("red")}).content.decode()
    assert "Немає сорту «nemaie»" in html
    assert "Нічого не додано" in html
    file = SimpleUploadedFile("photos.zip", b"broken")
    response = admin_client.post(reverse(PHOTOS), {"archive": file})
    assert "Це не ZIP-архів" in response.content.decode()
    response = admin_client.post(reverse(PHOTOS), {"archive": SimpleUploadedFile("a.exe", b"x")})
    assert response.context["form"].errors


# Price list


def _catalog():
    add_product(VarietyFactory(name_uk="Яблунька"), "cutting", 30, stock=5)
    agat = VarietyFactory(name_uk="Агат")
    add_product(agat, "cutting", 20)
    add_product(agat, "sapling", "1500.50", stock=1)
    add_product(agat, "grapes", 75, stock=10)
    add_product(VarietyFactory(name_uk="Прихований", is_published=False), "cutting", 1, stock=1)
    add_product(VarietyFactory(name_uk="Немає"), "cutting", 1)
    add_product(VarietyFactory(name_uk="Не продається"), "cutting", 1, stock=1, is_active=False)
    VarietyFactory(name_uk="Без товарів")


def test_price_list_has_only_what_can_be_ordered():
    _catalog()
    rows = [row[:1] + row[3:] for row in pricelist.price_list_rows()]
    assert rows == [
        ("Агат", None, Decimal("1500.50"), Decimal(75)),
        ("Яблунька", Decimal(30), None, None),
    ]


def test_price_list_xlsx(admin_client):
    _catalog()
    add_product(VarietyFactory(name_uk="=1+1"), "cutting", 1, stock=1)
    response = admin_client.get(reverse("admin:catalog_variety_price_list_xlsx"))
    sheet = load_workbook(io.BytesIO(response.content)).active
    assert sheet[1][0].value == "Сорт"
    names = {row[0].value for row in sheet.iter_rows(min_row=2)}
    assert names == {"Агат", "Яблунька", "'=1+1"}


def test_price_list_pdf(admin_client):
    _catalog()
    response = admin_client.get(reverse("admin:catalog_variety_price_list_pdf"))
    assert response.content.startswith(b"%PDF")
    assert "attachment" in response["Content-Disposition"]


def test_long_price_list_takes_several_pages():
    for variety in VarietyFactory.create_batch(80):
        add_product(variety, "cutting", 10, stock=1)
    assert pricelist.price_list_pdf().count(b"/Type /Page\n") >= 2


def test_empty_price_list():
    assert pricelist.price_list_pdf().startswith(b"%PDF")


def test_price_list_is_published_after_confirmation(admin_client):
    _catalog()
    url = reverse("admin:catalog_variety_publish_price_list")
    assert "Опублікувати прайс-лист" in admin_client.get(url).content.decode()
    assert not SiteSettings.get_solo().price_list

    response = admin_client.post(url, {"_form_submitted": "on"})

    assert response["HX-Redirect"] == reverse("admin:catalog_variety_changelist")
    site = SiteSettings.objects.get()
    assert site.price_list.name.endswith(".pdf")
    assert site.price_list.read().startswith(b"%PDF")


def test_photo_deleted_and_added_again_gets_its_renditions(
    variety, django_capture_on_commit_callbacks
):
    files = {"rubin_1.jpg": image("red")}
    photo_import.import_photos(archive(files))
    with django_capture_on_commit_callbacks(execute=True):
        variety.photos.get().delete()

    photo_import.import_photos(archive(files))

    photo = variety.photos.get()
    assert photo.image.name == "varieties/rubin/rubin_1.jpg"
    assert photo.thumb.storage.exists(photo.thumb.name)
