"""
User repository.

THE REPOSITORY LAYER is the only layer that talks to the database directly.
It knows how to SELECT/INSERT/UPDATE/DELETE, and nothing else — no HTTP, no
business rules, no password hashing. Everything it does is "fetch this" or
"save that".

Why bother? Because it isolates all your SQLAlchemy queries in one place. If
you later change how users are stored, only this file changes. Services and
routers keep calling `get_by_email(...)` and never see a single query.
"""
from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from starlette.exceptions import HTTPException

from src.models.role import Role
from src.models.user import User


class UserRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        
    # get user by username
    async def get_by_username(self, username: str) -> User | None:
        result = await self.db.execute(select(User).where(User.username == username))
        return result.scalar_one_or_none()

    async def username_exists(self, username: str) -> bool:
        """Usernames stay unique ignoring case, as in bulk onboarding."""
        statement = select(User.id).where(func.lower(User.username) == username.lower()).limit(1)
        result = await self.db.execute(statement)
        return result.scalar_one_or_none() is not None
    
    async def get_profile(self, user_id: int) -> User | HTTPException:
            
            statement = select(User).where(User.id == user_id)
            result = await self.db.execute(statement)
            user = result.scalar_one_or_none()
       
            return user
    
    async def update_profile(self, user_id: int, profile: User) -> User:
            return await self.db.execute(update(User).where(User.id == user_id).values(profile))
        
        # block or deactivate a user
    async def block_user(self, user_id: int) -> User:
            return await self.db.execute(update(User).where(User.id == user_id).values(is_active=False))
        
        # unblock or activate a user
    async def unblock_user(self, user_id: int) -> User:
            return await self.db.execute(update(User).where(User.id == user_id).values(is_active=True))

    async def get_by_id(self, user_id: int) -> User | None:
        # db.get is the fast path for a primary-key lookup.
        return await self.db.get(User, user_id)

    async def get_by_ippi_number(self, ippis_number: str) -> User | None:
        result = await self.db.execute(select(User).where(User.ippis_number == ippis_number))
        # scalar_one_or_none returns the single User, or None if not found.
        return result.scalar_one_or_none()

    async def get_by_ippis_with_roles(self, ippis_number: str) -> User | None:
        result = await self.db.execute(
            select(User)
            .options(selectinload(User.roles).selectinload(Role.permissions))
            .where(func.lower(User.ippis_number) == ippis_number.lower())
        )
        return result.scalar_one_or_none()

    async def get_by_email(self, email: str) -> User | None:
        result = await self.db.execute(select(User).where(User.email == email.lower()))
        return result.scalar_one_or_none()

    async def get_by_file_number(self, file_number: str) -> User | None:
        result = await self.db.execute(select(User).where(User.file_number == file_number))
        return result.scalar_one_or_none()

    async def get_by_pfa_pin(self, pfa_pin: str) -> User | None:
        result = await self.db.execute(select(User).where(User.pfa_pin == pfa_pin))
        return result.scalar_one_or_none()

    # The staff table grows to thousands of rows, so the list is never fetched
    # whole: the caller gets one page plus the total that matches the filter.
    SEARCHABLE_COLUMNS = (
        User.sur_name,
        User.first_name,
        User.other_name,
        User.username,
        User.email,
        User.ippis_number,
        User.file_number,
    )

    @staticmethod
    def _search_condition(search: str):
        """Case-insensitive partial match on the fields an admin would type.

        LIKE wildcards in the term are escaped, so a search for "50%" looks for
        that text instead of matching every row.
        """
        escaped = search.translate(str.maketrans({"\\": r"\\", "%": r"\%", "_": r"\_"}))
        pattern = f"%{escaped}%"
        return or_(
            *(column.ilike(pattern, escape="\\")
              for column in UserRepository.SEARCHABLE_COLUMNS)
        )

    async def list_page(
        self,
        *,
        search: str | None = None,
        skip: int = 0,
        limit: int = 5,
    ) -> tuple[int, list[User]]:
        """Return the total number of matching users and one page of them."""
        conditions = [self._search_condition(search)] if search else []

        total = await self.db.scalar(
            select(func.count()).select_from(User).where(*conditions)
        )
        result = await self.db.execute(
            select(User)
            .where(*conditions)
            # id breaks ties so a row never shifts between pages.
            .order_by(User.sur_name, User.first_name, User.id)
            .offset(skip)
            .limit(limit)
        )
        return total or 0, list(result.scalars().all())

    async def create(self, user: User) -> User:
        self.db.add(user)
        await self.db.commit()
        await self.db.refresh(user)  # reload DB-generated fields (id, created_at)
        return user

    async def create_demo_user(self, user: User) -> User:
        user.created_by_id = None
        return await self.create(user)

    async def save(self, user: User) -> User:
        await self.db.commit()
        await self.db.refresh(user)
        return user

    async def get_role_by_name(self, name: str) -> Role | None:
        result = await self.db.execute(select(Role).where(Role.name == name))
        return result.scalar_one_or_none()

    async def get_roles_by_ids(self, role_ids: list[int]) -> list[Role]:
        result = await self.db.execute(select(Role).where(Role.id.in_(role_ids)))
        return list(result.scalars().all())

    async def add_role(self, user: User, role: Role) -> User:
        user.roles.append(role)
        await self.db.commit()
        await self.db.refresh(user)
        return user

    async def add_roles(self, user: User, roles: list[Role]) -> User:
        user.roles.extend(roles)
        await self.db.commit()
        await self.db.refresh(user)
        return user

    async def remove_role(self, user: User, role: Role) -> User:
        user.roles.remove(role)
        await self.db.commit()
        await self.db.refresh(user)
        return user
