import io

from PIL import Image

from conftest import submit


def _jpeg_with_gps() -> bytes:
    img = Image.new("RGB", (32, 32), (10, 120, 80))
    exif = Image.Exif()
    exif[0x010F] = "FabricanteFicticio"  # Make
    exif[0x8825] = {1: "N", 2: (19.0, 26.0, 0.0), 3: "W", 4: (99.0, 8.0, 0.0)}  # GPS ficticio
    out = io.BytesIO()
    img.save(out, format="JPEG", exif=exif)
    return out.getvalue()


def test_image_metadata_is_stripped_and_file_encrypted(client, moderator, settings):
    original = _jpeg_with_gps()
    assert b"FabricanteFicticio" in original
    r = submit(client, files=[("files", ("foto.jpg", original, "image/jpeg"))])
    assert r.status_code == 201, r.text
    stored = list(settings.storage_dir.iterdir())
    assert len(stored) == 1
    assert stored[0].read_bytes().startswith(b"gAAAA")  # cifrado
    assert "foto" not in stored[0].name  # nombre original descartado

    rid = client.get("/api/staff/reports", headers=moderator).json()["items"][0]["id"]
    ev = client.get(f"/api/staff/reports/{rid}", headers=moderator).json()["evidence"][0]
    assert ev["metadata_stripped"] is True
    dl = client.get(f"/api/staff/reports/{rid}/evidence/{ev['id']}", headers=moderator)
    assert dl.status_code == 200
    assert "attachment" in dl.headers["content-disposition"]
    assert b"FabricanteFicticio" not in dl.content
    with Image.open(io.BytesIO(dl.content)) as img:
        assert not img.getexif()


def test_executable_disguised_as_image_is_rejected(client, settings):
    r = submit(client, files=[("files", ("foto.jpg", b"MZ\x90\x00 programa", "image/jpeg"))])
    assert r.status_code == 422
    assert not settings.storage_dir.exists() or not any(settings.storage_dir.iterdir())


def test_html_file_rejected(client):
    r = submit(client, files=[("files", ("x.pdf", b"<html><script>alert(1)</script>", "application/pdf"))])
    assert r.status_code == 422


def test_size_limit(client):
    big = b"\xff\xd8\xff" + b"0" * (3 * 1024 * 1024)
    assert submit(client, files=[("files", ("big.jpg", big, "image/jpeg"))]).status_code == 422


def test_too_many_files(client):
    files = [("files", (f"f{i}.jpg", _jpeg_with_gps(), "image/jpeg")) for i in range(6)]
    assert submit(client, files=files).status_code == 422


def test_failed_upload_leaves_no_orphans(client, settings):
    files = [("files", ("ok.jpg", _jpeg_with_gps(), "image/jpeg")), ("files", ("bad.jpg", b"MZ", "image/jpeg"))]
    assert submit(client, files=files).status_code == 422
    assert not any(settings.storage_dir.iterdir())


def test_video_accepted_but_flagged(client):
    mp4 = b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 100
    body = submit(client, files=[("files", ("v.mp4", mp4, "video/mp4"))]).json()
    assert any("videos" in w for w in body["warnings"])
