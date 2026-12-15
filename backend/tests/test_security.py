import pytest

from app.core.ssrf import UnsafeTarget, validate_public_url
from app.core.config import Settings


@pytest.mark.asyncio
@pytest.mark.parametrize("url", [
    "http://127.0.0.1/admin",
    "http://[::1]/",
    "http://localhost/",
    "file:///etc/passwd",
    "https://user:pass@example.com/",
])
async def test_private_or_unsafe_targets_are_rejected(url):
    with pytest.raises(UnsafeTarget):
        await validate_public_url(url)


@pytest.mark.asyncio
async def test_hostname_with_any_private_dns_answer_is_rejected(monkeypatch):
    async def mixed_answers(_host, _port):
        return ["93.184.216.34", "10.0.0.8"]

    monkeypatch.setattr("app.core.ssrf._resolve", mixed_answers)
    with pytest.raises(UnsafeTarget):
        await validate_public_url("https://catalog.example/items")


def test_supabase_uri_uses_asyncpg_scheme_and_ssl_connect_option():
    config = Settings(supabase_database_url="postgresql://postgres.ref:secret@aws-0-eu-west-1.pooler.supabase.com:5432/postgres?sslmode=require")
    assert config.database_url.startswith("postgresql+asyncpg://")
    assert "sslmode" not in config.database_url
    assert config.database_ssl_required is True


def test_sqlite_database_url_is_preserved_for_tests():
    config = Settings(database_url="sqlite+aiosqlite:///:memory:", supabase_database_url="")
    assert config.database_url == "sqlite+aiosqlite:///:memory:"
