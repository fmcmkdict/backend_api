"""
Todos router — the demo resource that exercises the whole auth system.

Look at the `dependencies=[...]` and `Depends(require_permission(...))` parts:
that is authorization declared right on the endpoint. FastAPI runs the check
before your function body, so by the time the body runs you already know the
caller is authenticated AND holds the right permission.

Permission map used below (created by the seed script):
    todo:read    - view todos
    todo:create  - create a todo
    todo:update  - edit a todo
    todo:delete  - delete a todo
    todo:manage  - act on ANY user's todos (managers/admins)
"""
from typing import Annotated

from fastapi import APIRouter, Depends, status

from app.api.deps import (
    CurrentUser,
    get_todo_service,
    require_permission,
)
from app.schemas.todo import TodoCreate, TodoRead, TodoUpdate
from app.services.todo import TodoService

router = APIRouter(prefix="/todos", tags=["todos"])

TodoServiceDep = Annotated[TodoService, Depends(get_todo_service)]


@router.get("", response_model=list[TodoRead])
async def list_my_todos(
    service: TodoServiceDep,
    # require_permission returns the user, so we both check "todo:read" AND
    # get the current user in one line.
    current_user: Annotated[CurrentUser, Depends(require_permission("todo:read"))],
    skip: int = 0,
    limit: int = 100,
) -> list[TodoRead]:
    return await service.list_mine(current_user, skip=skip, limit=limit)


@router.get("/all", response_model=list[TodoRead])
async def list_all_todos(
    service: TodoServiceDep,
    # Only users who can manage any todo may list everyone's.
    _: Annotated[CurrentUser, Depends(require_permission("todo:manage"))],
    skip: int = 0,
    limit: int = 100,
) -> list[TodoRead]:
    return await service.list_all(skip=skip, limit=limit)


@router.post("", response_model=TodoRead, status_code=status.HTTP_201_CREATED)
async def create_todo(
    data: TodoCreate,
    service: TodoServiceDep,
    current_user: Annotated[CurrentUser, Depends(require_permission("todo:create"))],
) -> TodoRead:
    return await service.create(data, owner=current_user)


@router.get("/{todo_id}", response_model=TodoRead)
async def get_todo(
    todo_id: int,
    service: TodoServiceDep,
    current_user: Annotated[CurrentUser, Depends(require_permission("todo:read"))],
) -> TodoRead:
    # The service does the object-level check (owner or todo:manage).
    return await service.get_owned(todo_id, current_user)


@router.patch("/{todo_id}", response_model=TodoRead)
async def update_todo(
    todo_id: int,
    data: TodoUpdate,
    service: TodoServiceDep,
    current_user: Annotated[CurrentUser, Depends(require_permission("todo:update"))],
) -> TodoRead:
    return await service.update(todo_id, data, current_user)


@router.delete("/{todo_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_todo(
    todo_id: int,
    service: TodoServiceDep,
    current_user: Annotated[CurrentUser, Depends(require_permission("todo:delete"))],
) -> None:
    await service.delete(todo_id, current_user)
