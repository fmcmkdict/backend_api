from types import SimpleNamespace

import pytest

from src.models.user import User
from src.repositories.user import UserRepository
from src.schemas.user import UserCreate
from src.services.auth import AuthService


class DemoUserRepositoryStub:
    def __init__(self) -> None:
        self.db = SimpleNamespace(get=self._get, rollback=self._rollback)
        self.created_user: User | None = None

    async def _get(self, _model: type, _object_id: int) -> None:
        return None

    async def _rollback(self) -> None:
        return None

    async def username_exists(self, _username: str) -> bool:
        return False

    async def get_by_email(self, _email: str) -> None:
        return None

    async def get_by_ippi_number(self, _ippis_number: str) -> None:
        return None

    async def get_by_file_number(self, _file_number: str) -> None:
        return None

    async def get_by_pfa_pin(self, _pfa_pin: str) -> None:
        return None

    async def get_role_by_name(self, _name: str) -> None:
        return None

    async def create_demo_user(self, user: User) -> User:
        self.created_user = user
        return user


class AsyncSessionStub:
    def add(self, instance: User) -> None:
        self.instance = instance

    async def commit(self) -> None:
        return None

    async def refresh(self, _instance: User) -> None:
        return None


@pytest.mark.asyncio
async def test_register_demo_user_creates_unattributed_user(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("src.services.auth.hash_password", lambda _password: "hashed")
    users = DemoUserRepositoryStub()
    service = AuthService(users)
    data = UserCreate(
        sur_name="Demo",
        first_name="User",
        ippis_number="123456",
    )

    result = await service.register_demo_user(data)

    assert result.user is users.created_user
    assert result.user.created_by_id is None
    assert result.user.username == "123456"
    assert result.user.must_change_password is True
    assert result.temporary_password is not None


@pytest.mark.asyncio
async def test_create_demo_user_clears_creator_id() -> None:
    session = AsyncSessionStub()
    repository = UserRepository(session)
    user = User(
        sur_name="Demo",
        first_name="User",
        username="demo-user",
        hashed_password="hashed",
        created_by_id=42,
    )

    created = await repository.create_demo_user(user)

    assert created is session.instance
    assert created.created_by_id is None
