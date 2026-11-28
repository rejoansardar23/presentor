import asyncio
import io
import uuid
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from httpx import ASGITransport, AsyncClient
from PIL import Image
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from api.v1.auth.context import reset_current_owner_id, set_current_owner_id
from api.v1.ppt.endpoints.images import IMAGES_ROUTER
from models.sql.image_asset import ImageAsset
from models.sql.user import User
from services.database import get_async_session


def _build_client(fake_async_session):
    app = FastAPI()
    app.include_router(IMAGES_ROUTER)
    app.dependency_overrides[get_async_session] = lambda: fake_async_session
    return TestClient(app)


def _png_bytes() -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (1, 1), color=(255, 0, 0)).save(buffer, format="PNG")
    return buffer.getvalue()


def test_search_images_with_provider_alias_returns_list(fake_async_session):
    client = _build_client(fake_async_session)

    with patch(
        "api.v1.ppt.endpoints.images.get_images_directory", return_value="/tmp"
    ), patch("api.v1.ppt.endpoints.images.ImageGenerationService") as mock_service_cls:
        service = Mock()
        service.get_image_from_pexels = AsyncMock(
            return_value=["https://img.example.com/a.jpg", "https://img.example.com/b.jpg"]
        )
        mock_service_cls.return_value = service

        response = client.get("/images/search?query=ai&provider=pexel&limit=2")

    assert response.status_code == 200
    body = response.json()
    assert isinstance(body, list)
    assert len(body) == 2
    assert all(item.startswith("https://") for item in body)


def test_search_images_strict_mode_requires_api_key(fake_async_session):
    client = _build_client(fake_async_session)

    with patch("api.v1.ppt.endpoints.images.get_images_directory", return_value="/tmp"):
        response = client.get(
            "/images/search?query=ai&provider=pexels&strict_api_key=true"
        )

    assert response.status_code == 401
    assert response.json()["detail"] == "Pexels API key is required"


def test_search_images_uses_configured_key_for_redacted_runtime_secret(
    fake_async_session,
):
    client = _build_client(fake_async_session)

    with patch(
        "api.v1.ppt.endpoints.images.get_images_directory", return_value="/tmp"
    ), patch(
        "api.v1.ppt.endpoints.images.get_pexels_api_key_env",
        return_value="server-pexels-key",
    ), patch(
        "api.v1.ppt.endpoints.images.ImageGenerationService"
    ) as mock_service_cls:
        service = Mock()
        service.get_image_from_pexels = AsyncMock(
            side_effect=[
                "https://img.example.com/validation.jpg",
                ["https://img.example.com/a.jpg"],
            ]
        )
        mock_service_cls.return_value = service

        response = client.get(
            "/images/search?query=business&provider=pexels&strict_api_key=true",
            headers={"X-Provider-Api-Key": "__configured__"},
        )

    assert response.status_code == 200
    assert response.json() == ["https://img.example.com/a.jpg"]
    assert service.get_image_from_pexels.await_count == 2
    assert all(
        call.kwargs["api_key"] == "server-pexels-key"
        for call in service.get_image_from_pexels.await_args_list
    )


def test_generate_image_returns_image_path_and_persists_image_asset(fake_async_session):
    client = _build_client(fake_async_session)
    generated_asset = ImageAsset(path="/tmp/generated/a.png", is_uploaded=False)

    with patch(
        "api.v1.ppt.endpoints.images.get_images_directory", return_value="/tmp"
    ), patch("api.v1.ppt.endpoints.images.ImageGenerationService") as mock_service_cls:
        service = Mock()
        service.generate_image = AsyncMock(return_value=generated_asset)
        mock_service_cls.return_value = service

        response = client.get("/images/generate?prompt=business-dashboard")

    assert response.status_code == 200
    assert response.json() == "/tmp/generated/a.png"
    assert fake_async_session.added[-1] == generated_asset
    assert fake_async_session.commit_count == 1


def test_generate_image_passes_optional_target_dimensions(fake_async_session):
    client = _build_client(fake_async_session)
    with patch(
        "api.v1.ppt.endpoints.images.get_images_directory", return_value="/tmp"
    ), patch("api.v1.ppt.endpoints.images.ImageGenerationService") as mock_service_cls:
        service = Mock()
        service.generate_image = AsyncMock(return_value="https://example.com/image.png")
        mock_service_cls.return_value = service

        response = client.get("/images/generate?prompt=landscape&width=400&height=200")

    assert response.status_code == 200
    request = service.generate_image.await_args.args[0]
    assert request.target_size == (400, 200)


def test_generate_image_rejects_incomplete_target_dimensions(fake_async_session):
    response = _build_client(fake_async_session).get(
        "/images/generate?prompt=landscape&width=400"
    )
    assert response.status_code == 422


def test_generate_image_returns_placeholder_without_db_write(fake_async_session):
    client = _build_client(fake_async_session)

    with patch(
        "api.v1.ppt.endpoints.images.get_images_directory", return_value="/tmp"
    ), patch("api.v1.ppt.endpoints.images.ImageGenerationService") as mock_service_cls:
        service = Mock()
        service.generate_image = AsyncMock(return_value="/static/images/placeholder.jpg")
        mock_service_cls.return_value = service

        response = client.get("/images/generate?prompt=business-dashboard")

    assert response.status_code == 200
    assert response.json() == "/static/images/placeholder.jpg"
    assert fake_async_session.added == []


def test_generate_image_returns_provider_error_status(fake_async_session):
    client = _build_client(fake_async_session)

    with patch(
        "api.v1.ppt.endpoints.images.get_images_directory", return_value="/tmp"
    ), patch("api.v1.ppt.endpoints.images.ImageGenerationService") as mock_service_cls:
        service = Mock()
        service.generate_image = AsyncMock(
            side_effect=HTTPException(
                status_code=429,
                detail="OpenAI image generation failed because API quota is unavailable.",
            )
        )
        mock_service_cls.return_value = service

        response = client.get("/images/generate?prompt=business-dashboard")

    assert response.status_code == 429
    assert "API quota is unavailable" in response.json()["detail"]
    assert fake_async_session.added == []


def test_upload_image_accepts_valid_image_and_persists_asset(
    tmp_path, fake_async_session
):
    client = _build_client(fake_async_session)

    with patch(
        "api.v1.ppt.endpoints.images.get_images_directory", return_value=str(tmp_path)
    ):
        response = client.post(
            "/images/upload",
            files={"file": ("slide.png", _png_bytes(), "image/png")},
        )

    assert response.status_code == 200
    body = response.json()
    assert body["is_uploaded"] is True
    assert body["path"].endswith(".png")
    assert body["file_url"]
    assert fake_async_session.commit_count == 1
    assert len(fake_async_session.added) == 1
    assert fake_async_session.added[0].path == body["path"]
    assert (tmp_path / body["path"].split("/")[-1]).is_file()


def test_upload_image_rejects_non_image_bytes(tmp_path, fake_async_session):
    client = _build_client(fake_async_session)

    with patch(
        "api.v1.ppt.endpoints.images.get_images_directory", return_value=str(tmp_path)
    ):
        response = client.post(
            "/images/upload",
            files={"file": ("slide.png", b"not an image", "image/png")},
        )

    assert response.status_code == 400
    assert response.json()["detail"] == "Uploaded file is not a valid image"
    assert fake_async_session.added == []
    assert fake_async_session.commit_count == 0
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("filename", ["slide.png", "../../private.png", r"..\..\private.png", "folder/slide.png"])
def test_upload_storage_name_is_server_owned(tmp_path, fake_async_session, filename):
    client = _build_client(fake_async_session)
    with patch("api.v1.ppt.endpoints.images.get_images_directory", return_value=str(tmp_path)):
        response = client.post("/images/upload", files={"file": (filename, _png_bytes(), "image/png")})
    assert response.status_code == 200
    stored = Path(response.json()["path"])
    assert stored.parent == tmp_path
    assert str(uuid.UUID(stored.stem)) == stored.stem
    assert stored.read_bytes() == _png_bytes()


def test_upload_never_overwrites_an_existing_destination(tmp_path, fake_async_session):
    identifier = uuid.UUID("00000000-0000-4000-8000-000000000001")
    destination = tmp_path / f"{identifier}.png"
    destination.write_bytes(b"existing control")
    client = _build_client(fake_async_session)
    with patch("api.v1.ppt.endpoints.images.get_images_directory", return_value=str(tmp_path)), patch(
        "api.v1.ppt.endpoints.images.uuid.uuid4", return_value=identifier
    ):
        response = client.post("/images/upload", files={"file": ("slide.png", _png_bytes(), "image/png")})
    assert response.status_code == 500
    assert destination.read_bytes() == b"existing control"
    assert fake_async_session.added == []


def test_upload_image_rejects_unsupported_extension(tmp_path, fake_async_session):
    client = _build_client(fake_async_session)

    with patch(
        "api.v1.ppt.endpoints.images.get_images_directory", return_value=str(tmp_path)
    ):
        response = client.post(
            "/images/upload",
            files={"file": ("slide.txt", _png_bytes(), "image/png")},
        )

    assert response.status_code == 400
    assert "Invalid image file type" in response.json()["detail"]
    assert fake_async_session.added == []
    assert fake_async_session.commit_count == 0
    assert list(tmp_path.iterdir()) == []


def test_delete_missing_image_returns_not_found_without_writes(fake_async_session):
    response = _build_client(fake_async_session).delete(f"/images/{uuid.uuid4()}")

    assert response.status_code == 404
    assert response.json() == {"detail": "Image not found"}
    assert fake_async_session.deleted == []
    assert fake_async_session.commit_count == 0


def test_delete_image_removes_file_and_record(tmp_path, fake_async_session):
    image_path = tmp_path / "slide.png"
    image_path.write_bytes(_png_bytes())
    image = ImageAsset(path=str(image_path), is_uploaded=True)
    fake_async_session.get = AsyncMock(return_value=image)

    response = _build_client(fake_async_session).delete(f"/images/{image.id}")

    assert response.status_code == 204
    assert response.content == b""
    assert not image_path.exists()
    assert fake_async_session.deleted == [image]
    assert fake_async_session.commit_count == 1


def test_delete_image_keeps_record_when_file_removal_fails(
    tmp_path, fake_async_session, monkeypatch
):
    image_path = tmp_path / "slide.png"
    image_path.write_bytes(_png_bytes())
    image = ImageAsset(path=str(image_path), is_uploaded=True)
    fake_async_session.get = AsyncMock(return_value=image)

    def fail_remove(_path):
        raise PermissionError("Image cannot be removed")

    monkeypatch.setattr("api.v1.ppt.endpoints.images.os.remove", fail_remove)
    response = _build_client(fake_async_session).delete(f"/images/{image.id}")

    assert response.status_code == 500
    assert image_path.read_bytes() == _png_bytes()
    assert fake_async_session.deleted == []
    assert fake_async_session.commit_count == 0


def test_image_delete_respects_owner_scope_and_preserves_other_users_asset(tmp_path):
    async def run():
        engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'images.db'}")
        session_maker = async_sessionmaker(engine, expire_on_commit=False)
        owner_id, other_id = uuid.uuid4(), uuid.uuid4()
        image_path = tmp_path / "private.png"
        image_path.write_bytes(_png_bytes())
        image = ImageAsset(owner_id=owner_id, path=str(image_path), is_uploaded=True)
        requester = {"id": other_id}

        async def scoped_session():
            token = set_current_owner_id(requester["id"])
            try:
                async with session_maker() as session:
                    yield session
            finally:
                reset_current_owner_id(token)

        app = FastAPI()
        app.include_router(IMAGES_ROUTER)
        app.dependency_overrides[get_async_session] = scoped_session

        try:
            async with engine.begin() as connection:
                await connection.run_sync(User.__table__.create)
                await connection.run_sync(ImageAsset.__table__.create)
            async with session_maker() as session:
                session.add_all([
                    User(id=owner_id, username="image-owner", hashed_password="unused"),
                    User(id=other_id, username="other-user", hashed_password="unused"),
                    image,
                ])
                await session.commit()

            async with AsyncClient(
                transport=ASGITransport(app=app), base_url="http://testserver"
            ) as client:
                denied = await client.delete(f"/images/{image.id}")
                assert denied.status_code == 404
                assert denied.json() == {"detail": "Image not found"}
                assert image_path.read_bytes() == _png_bytes()
                async with session_maker() as session:
                    assert await session.get(ImageAsset, image.id) is not None

                requester["id"] = owner_id
                deleted = await client.delete(f"/images/{image.id}")
                assert deleted.status_code == 204
                assert not image_path.exists()
                async with session_maker() as session:
                    assert await session.get(ImageAsset, image.id) is None
        finally:
            await engine.dispose()

    asyncio.run(run())
