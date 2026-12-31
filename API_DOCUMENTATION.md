# Alis Backend REST API Documentation

This document provides a comprehensive specification of all HTTP endpoints in the **Alis API** codebase, detailing their functionality, authorization requirements, request headers, path/query parameters, request payloads, response schemas, and possible HTTP status codes.

---

## Table of Contents

- [General API Overview](#general-api-overview)
  - [Base URL & Prefix](#base-url--prefix)
  - [Interactive OpenAPI Documentation](#interactive-openapi-documentation)
  - [Authentication & Authorization Scheme](#authentication--authorization-scheme)
  - [Standard Error Responses](#standard-error-responses)
- [Endpoints Quick Reference](#endpoints-quick-reference)
- [1. Authentication Endpoints (`/api/v1/auth`)](#1-authentication-endpoints-apiv1auth)
  - [POST /api/v1/auth/register](#post-apiv1authregister)
  - [POST /api/v1/auth/login](#post-apiv1authlogin)
  - [POST /api/v1/auth/refresh](#post-apiv1authrefresh)
- [2. Role-Based Access Control Endpoints (`/api/v1/rbac`)](#2-role-based-access-control-endpoints-apiv1rbac)
  - [GET /api/v1/rbac/permissions](#get-apiv1rbacpermissions)
  - [POST /api/v1/rbac/permissions](#post-apiv1rbacpermissions)
  - [PATCH /api/v1/rbac/permissions/{permission_name}](#patch-apiv1rbacpermissionspermission_name)
  - [DELETE /api/v1/rbac/permissions/{permission_name}](#delete-apiv1rbacpermissionspermission_name)
  - [GET /api/v1/rbac/roles](#get-apiv1rbacroles)
  - [POST /api/v1/rbac/roles](#post-apiv1rbacroles)
  - [PATCH /api/v1/rbac/roles/{role_id}](#patch-apiv1rbacrolesrole_id)
  - [DELETE /api/v1/rbac/roles/{role_name}](#delete-apiv1rbacrolesrole_name)
  - [POST /api/v1/rbac/roles/{role_name}/permissions/{permission_name}](#post-apiv1rbacrolesrole_namepermissionspermission_name)
  - [DELETE /api/v1/rbac/roles/{role_name}/permissions/{permission_name}](#delete-apiv1rbacrolesrole_namepermissionspermission_name)
  - [POST /api/v1/rbac/role-permissions](#post-apiv1rbacrole-permissions)
  - [PUT /api/v1/rbac/roles/{role_name}/permissions](#put-apiv1rbacrolesrole_namepermissions)
  - [DELETE /api/v1/rbac/users/{user_id}/roles/{role_id}](#delete-apiv1rbacusersuser_idrolesrole_id)
- [3. Users Management Endpoints (`/api/v1/users`)](#3-users-management-endpoints-apiv1users)
  - [GET /api/v1/users/me](#get-apiv1usersme)
  - [GET /api/v1/users](#get-apiv1users)
  - [GET /api/v1/users/{user_id}](#get-apiv1usersuser_id)
  - [POST /api/v1/users/{user_id}/roles](#post-apiv1usersuser_idroles)
  - [PATCH /api/v1/users/{user_id}/superuser](#patch-apiv1usersuser_idsuperuser)
- [4. Workspace Endpoints (`/api/v1/workspaces`)](#4-workspace-endpoints-apiv1workspaces)
  - [Workspace permission setup](#workspace-permission-setup)
- [5. Additional Codebase Resources (Models & Schemas)](#5-additional-codebase-resources-models--schemas)
  - [Department & Unit Resources](#department--unit-resources)
  - [Todos Reference Module](#todos-reference-module)

---

## General API Overview

### Base URL & Prefix
- **Local Server Base**: `http://localhost:8000`
- **Global API Prefix**: `/api/v1` (configured via `API_PREFIX` in `.env`)
- **Default Content Type**: `application/json`

### Interactive OpenAPI Documentation
FastAPI automatically generates live Swagger and ReDoc documentation:
- **Swagger UI**: `http://localhost:8000/docs`
- **ReDoc**: `http://localhost:8000/redoc`
- **OpenAPI JSON Schema**: `http://localhost:8000/openapi.json`

### Authentication & Authorization Scheme
1. **JWT Bearer Token**:
   - Protected endpoints require an `Authorization` HTTP header:
     ```http
     Authorization: Bearer <access_token>
     ```
   - Tokens are issued upon successful authentication at `/api/v1/auth/login`.
   - Access tokens have an expiration period (default: 60 minutes).
   - Refresh tokens (default validity: 7 days) can obtain a new access token via `/api/v1/auth/refresh`.

2. **Role-Based Access Control (RBAC)**:
   - Users are assigned one or more **Roles** (e.g. `system_admin`, `staff`).
   - Roles group granular **Permissions** (format: `<resource>:<action>`, e.g., `user:manage`, `leave:create`).
   - A user who has `is_superuser = True` bypasses all permission and role guards automatically.

### Standard Error Responses

When a request fails, the API returns a standard JSON error structure:

```json
{
  "detail": "Error description message"
}
```

For Pydantic validation errors (`HTTP 422 Unprocessable Entity`), the response format is:

```json
{
  "detail": [
    {
      "loc": ["body", "field_name"],
      "msg": "Field required / Value error description",
      "type": "value_error.missing"
    }
  ]
}
```

Common status codes:
- `400 Bad Request`: Invalid input or malformed data.
- `401 Unauthorized`: Missing, expired, or invalid JWT token; invalid credentials.
- `403 Forbidden`: Account is inactive or caller lacks required role/permission.
- `404 Not Found`: The requested entity does not exist.
- `409 Conflict`: Unique constraint violation (e.g. duplicate username, permission, or role).
- `422 Unprocessable Entity`: Request body or query parameters failed Pydantic schema validation.

---

## Endpoints Quick Reference

| Method | Endpoint Path | Summary | Auth / Permissions Required |
| :--- | :--- | :--- | :--- |
| `POST` | `/api/v1/auth/register` | Register new user account | Role `system_admin` & Permission `user:manage` |
| `POST` | `/api/v1/auth/demo_user_register` | Register a demo user without creator attribution | Public (No Auth) |
| `POST` | `/api/v1/auth/login` | Authenticate user & issue tokens | Public (No Auth) |
| `POST` | `/api/v1/auth/refresh` | Issue new access token using refresh token | Public (No Auth) |
| `GET` | `/api/v1/rbac/permissions` | List all permissions | Role `system_admin` & Permission `user:manage` |
| `POST` | `/api/v1/rbac/permissions` | Create a new permission | Role `system_admin` & Permission `user:manage` |
| `PATCH` | `/api/v1/rbac/permissions/{permission_name}` | Update permission description | Role `system_admin` & Permission `user:manage` |
| `DELETE` | `/api/v1/rbac/permissions/{permission_name}` | Delete permission | Role `system_admin` & Permission `user:manage` |
| `GET` | `/api/v1/rbac/roles` | List all roles | Role `system_admin` & Permission `user:manage` |
| `POST` | `/api/v1/rbac/roles` | Create a new role | Role `system_admin` & Permission `user:manage` |
| `PATCH` | `/api/v1/rbac/roles/{role_id}` | Update role description by ID | Role `system_admin` & Permission `user:manage` |
| `DELETE` | `/api/v1/rbac/roles/{role_name}` | Delete role | Role `system_admin` & Permission `user:manage` |
| `POST` | `/api/v1/rbac/roles/{role_name}/permissions/{permission_name}` | Attach single permission to role (by name) | Role `system_admin` & Permission `user:manage` |
| `DELETE` | `/api/v1/rbac/roles/{role_name}/permissions/{permission_name}` | Remove single permission from role (by name) | Role `system_admin` & Permission `user:manage` |
| `POST` | `/api/v1/rbac/role-permissions` | Attach permissions to role (by IDs) | Role `system_admin` & Permission `user:manage` |
| `PUT` | `/api/v1/rbac/roles/{role_name}/permissions` | Replace entire permission set for role | Role `system_admin` & Permission `user:manage` |
| `DELETE` | `/api/v1/rbac/users/{user_id}/roles/{role_id}` | Revoke a role from a user | Role `system_admin` & Permission `user:manage` |
| `GET` | `/api/v1/users/me` | Fetch current user profile | Authenticated User (`access_token` cookie) |
| `GET` | `/api/v1/users` | List users (paginated, searchable) | Permission `user:manage` |
| `GET` | `/api/v1/users/{user_id}` | Fetch user by ID | Role `system_admin`, `super_admin` or `hr_admin` & Permission `user:manage` |
| `POST` | `/api/v1/users/{user_id}/roles` | Assign roles to a user | Permission `user:manage` |
| `PATCH` | `/api/v1/users/{user_id}/superuser` | Toggle user superuser status | Role `system_admin` & Permission `user:manage` |
| `GET` | `/api/v1/workspaces` | List workspace configuration | Role `system_admin` & Permission `user:manage` |
| `POST` | `/api/v1/workspaces` | Create a workspace | Role `system_admin` & Permission `user:manage` |
| `PATCH` | `/api/v1/workspaces/{slug}` | Update workspace configuration | Role `system_admin` & Permission `user:manage` |
| `DELETE` | `/api/v1/workspaces/{slug}` | Delete a workspace (except Staff) | Role `system_admin` & Permission `user:manage` |

---

## 1. Authentication Endpoints (`/api/v1/auth`)

### POST `/api/v1/auth/register`
Creates a new user record in the database. Returns the newly created user without password data. Automatically assigns the default role (`staff`) if it exists in the database.

- **HTTP Method**: `POST`
- **Requires Authentication**: Yes
- **Access Control Guard**: Requires Role `system_admin` AND Permission `user:manage` (or Superuser).
- **Request Headers**:
  - `Content-Type: application/json`
  - `Authorization: Bearer <access_token>`

#### Request Payload (`UserCreate`)
| Field | Type | Required | Constraints | Description |
| :--- | :--- | :--- | :--- | :--- |
| `sur_name` | string | **Yes** | 2 - 100 characters | User surname |
| `first_name` | string | **Yes** | 2 - 100 characters | User first name |
| `email` | string | **Yes** | Valid email format, unique | Email address |
| `password` | string | **Yes** | 8 - 128 characters | Raw password (will be hashed) |
| `ippis_number` | string | **Yes** | 3 - 50 characters, unique | Government IPPIS identifier. Also becomes the username, exactly as sent |
| `sex` | string \| null | No | 1 - 10 characters | Gender / sex |
| `file_number` | string \| null | No | 1 - 100 characters, unique | Employee file number |
| `designation` | string \| null | No | 1 - 100 characters | Job designation / position |
| `educational_qualification` | string \| null | No | 1 - 100 characters | Educational qualification |
| `salary_structure` | string \| null | No | 1 - 100 characters | Salary structure grade |
| `date_of_birth` | string \| null | No | ISO 8601 Date/Time | Date of birth |
| `date_of_first_appointment` | string \| null | No | ISO 8601 Date/Time | First appointment date |
| `date_of_confirmation` | string \| null | No | ISO 8601 Date/Time | Confirmation date |
| `date_of_last_promotion` | string \| null | No | ISO 8601 Date/Time | Last promotion date |

**Example Request Body**:
```json
{
  "sur_name": "Turing",
  "first_name": "Alan",
  "email": "alan.turing@example.com",
  "password": "SecurePassword123!",
  "ippis_number": "IPPIS-90210",
  "sex": "Male",
  "file_number": "FN-4482",
  "designation": "Principal Cryptanalyst",
  "educational_qualification": "Ph.D. Mathematics",
  "salary_structure": "CONPSS 14",
  "date_of_birth": "1912-06-23T00:00:00Z",
  "date_of_first_appointment": "1939-09-04T08:00:00Z",
  "date_of_confirmation": "1941-09-04T08:00:00Z",
  "date_of_last_promotion": "1943-01-01T08:00:00Z"
}
```

#### Responses
- **`201 Created`**: User successfully registered.
  ```json
  {
    "id": 12,
    "sur_name": "Turing",
    "first_name": "Alan",
    "other_name": null,
    "username": "IPPIS-90210",
    "email": "alan.turing@example.com",
    "is_active": true,
    "is_superuser": false,
    "created_at": "2026-11-17T09:40:00.123456Z",
    "roles": [
      {
        "id": 2,
        "name": "staff",
        "description": "Standard staff role",
        "permissions": []
      }
    ]
  }
  ```
- **`401 Unauthorized`**: Missing or invalid Bearer token.
- **`403 Forbidden`**: Caller lacks `system_admin` role or `user:manage` permission.
- **`409 Conflict`**: `"A user with this IPPIS number already exists."` or `"An account with this username (the IPPIS number) already exists."`
- **`422 Unprocessable Entity`**: Request validation error.

---

### POST `/api/v1/auth/demo_user_register`
Creates a demo user using the same `UserCreate` payload and onboarding behavior as `/auth/register`, but does not require an authenticated user and stores `created_by_id` as null. This public endpoint is intended for creating the system's default demo user.

- **HTTP Method**: `POST`
- **Requires Authentication**: No (Public)
- **Request Payload**: Same `UserCreate` schema as `/api/v1/auth/register`.
- **Response**: `201 Created` with the `UserOnboardRead` response, including a temporary password when no email is provided.
- **`409 Conflict`**: A user with one of the supplied unique values already exists.
- **`422 Unprocessable Entity`**: Request validation error.

---

### POST `/api/v1/auth/login`
Verifies user credentials and returns a JSON Web Token pair (access token and refresh token).

- **HTTP Method**: `POST`
- **Requires Authentication**: No (Public)
- **Request Headers**:
  - `Content-Type: application/json`

#### Request Payload (`UserLogin`)
| Field | Type | Required | Constraints | Description |
| :--- | :--- | :--- | :--- | :--- |
| `username` | string | **Yes** | 2 - 50 characters | Registered username |
| `password` | string | **Yes** | 8 - 128 characters | Account password |

**Example Request Body**:
```json
{
  "username": "IPPIS-90210",
  "password": "SecurePassword123!"
}
```

#### Responses
- **`200 OK`**: Login successful; returns JWT tokens.
  ```json
  {
    "access_token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...",
    "refresh_token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...",
    "token_type": "bearer"
  }
  ```
- **`401 Unauthorized`**: `"Incorrect username or password."`
- **`403 Forbidden`**: `"This account is inactive."`
- **`422 Unprocessable Entity`**: Validation failed.

---

### POST `/api/v1/auth/refresh`
Exchanges an unexpired refresh token for a brand new access token without requiring re-authentication.

- **HTTP Method**: `POST`
- **Requires Authentication**: No (Public; token provided in payload)
- **Request Headers**:
  - `Content-Type: application/json`

#### Request Payload (`RefreshRequest`)
| Field | Type | Required | Description |
| :--- | :--- | :--- | :--- |
| `refresh_token` | string | **Yes** | A valid refresh JWT token |

**Example Request Body**:
```json
{
  "refresh_token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9..."
}
```

#### Responses
- **`200 OK`**: Fresh access token issued.
  ```json
  {
    "access_token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...",
    "token_type": "bearer"
  }
  ```
- **`401 Unauthorized`**: `"Invalid or expired refresh token."`
- **`422 Unprocessable Entity`**: Missing `refresh_token` field.

---

## 2. Role-Based Access Control Endpoints (`/api/v1/rbac`)

All endpoints in this group manage system roles and permissions and are guarded by:
- **Authorization**: `Bearer <access_token>`
- **Access Guard**: Role `system_admin` AND Permission `user:manage` (or `is_superuser = True`).

---

### GET `/api/v1/rbac/permissions`
Lists all permissions in the system, sorted alphabetically by name.

- **HTTP Method**: `GET`
- **Request Headers**:
  - `Authorization: Bearer <access_token>`
- **Query / Path Parameters**: None
- **Request Body**: None

#### Responses
- **`200 OK`**: Array of permissions.
  ```json
  [
    {
      "id": 1,
      "name": "leave:create",
      "description": "Create leave applications"
    },
    {
      "id": 2,
      "name": "user:manage",
      "description": "Manage user accounts and role assignments"
    }
  ]
  ```
- **`401 Unauthorized`** / **`403 Forbidden`**

---

### POST `/api/v1/rbac/permissions`
Registers a new permission into the system.

- **HTTP Method**: `POST`
- **Request Headers**:
  - `Content-Type: application/json`
  - `Authorization: Bearer <access_token>`

#### Request Payload (`PermissionCreate`)
| Field | Type | Required | Constraints | Description |
| :--- | :--- | :--- | :--- | :--- |
| `name` | string | **Yes** | 1 - 100 chars, regex `^[a-z0-9_-]+:[a-z0-9_-]+$` | Unique permission name (e.g. `dept:read`) |
| `description` | string \| null | No | Max 255 chars | Optional description of what permission grants |

**Example Request Body**:
```json
{
  "name": "dept:manage",
  "description": "Ability to create, update, and delete departments"
}
```

#### Responses
- **`201 Created`**: Permission successfully created.
  ```json
  {
    "id": 3,
    "name": "dept:manage",
    "description": "Ability to create, update, and delete departments"
  }
  ```
- **`409 Conflict`**: `"Permission already exists"`
- **`422 Unprocessable Entity`**: Invalid pattern (must be `<resource>:<action>`).

---

### PATCH `/api/v1/rbac/permissions/{permission_name}`
Updates the description of an existing permission identified by its unique name.

- **HTTP Method**: `PATCH`
- **Request Headers**:
  - `Content-Type: application/json`
  - `Authorization: Bearer <access_token>`
- **Path Parameters**:
  - `permission_name` (string, required): The unique name of the permission (e.g., `dept:manage`).

#### Request Payload (`PermissionUpdate`)
| Field | Type | Required | Constraints | Description |
| :--- | :--- | :--- | :--- | :--- |
| `description` | string \| null | No | Max 255 chars | Updated description |

**Example Request Body**:
```json
{
  "description": "Updated description for department management"
}
```

#### Responses
- **`200 OK`**: Updated permission object.
  ```json
  {
    "id": 3,
    "name": "dept:manage",
    "description": "Updated description for department management"
  }
  ```
- **`404 Not Found`**: `"Permission '{permission_name}' not found"`
- **`422 Unprocessable Entity`**

---

### DELETE `/api/v1/rbac/permissions/{permission_name}`
Deletes a permission by its unique name. Cascades to remove the permission from associated roles.

- **HTTP Method**: `DELETE`
- **Request Headers**:
  - `Authorization: Bearer <access_token>`
- **Path Parameters**:
  - `permission_name` (string, required): Permission name identifier.
- **Request Body**: None

#### Responses
- **`204 No Content`**: Successfully deleted. Empty response body.
- **`404 Not Found`**: `"Permission '{permission_name}' not found"`

---

### GET `/api/v1/rbac/roles`
Retrieves all roles in the system ordered by name, including their currently associated permissions.

- **HTTP Method**: `GET`
- **Request Headers**:
  - `Authorization: Bearer <access_token>`
- **Request Parameters / Body**: None

#### Responses
- **`200 OK`**: Array of roles.
  ```json
  [
    {
      "id": 1,
      "name": "system_admin",
      "description": "Full administrative access",
      "permissions": [
        {
          "id": 2,
          "name": "user:manage",
          "description": "Manage user accounts"
        }
      ]
    },
    {
      "id": 2,
      "name": "staff",
      "description": "Standard staff member",
      "permissions": []
    }
  ]
  ```
- **`401 Unauthorized`** / **`403 Forbidden`**

---

### POST `/api/v1/rbac/roles`
Creates a new role and optionally attaches initial permissions by their names.

- **HTTP Method**: `POST`
- **Request Headers**:
  - `Content-Type: application/json`
  - `Authorization: Bearer <access_token>`

#### Request Payload (`RoleCreate`)
| Field | Type | Required | Constraints | Description |
| :--- | :--- | :--- | :--- | :--- |
| `name` | string | **Yes** | 1 - 50 chars, regex `^[a-z][a-z0-9_-]*$` | Unique role identifier name (e.g. `hr_officer`) |
| `description` | string \| null | No | Max 255 chars | Description of the role |
| `permissions` | array of strings | No | Default `[]` | List of permission names to assign initially |

**Example Request Body**:
```json
{
  "name": "hr_officer",
  "description": "Human Resources Officer with management rights",
  "permissions": [
    "user:manage"
  ]
}
```

#### Responses
- **`201 Created`**: Role successfully created.
  ```json
  {
    "id": 4,
    "name": "hr_officer",
    "description": "Human Resources Officer with management rights",
    "permissions": [
      {
        "id": 2,
        "name": "user:manage",
        "description": "Manage user accounts"
      }
    ]
  }
  ```
- **`404 Not Found`**: If any permission name listed in `permissions` does not exist.
- **`409 Conflict`**: `"Role already exists"` or `"Could not create role"`
- **`422 Unprocessable Entity`**: Role name format violation.

---

### PATCH `/api/v1/rbac/roles/{role_id}`
Updates the description of an existing role identified by its ID.

- **HTTP Method**: `PATCH`
- **Request Headers**:
  - `Content-Type: application/json`
  - `Authorization: Bearer <access_token>`
- **Path Parameters**:
  - `role_id` (integer, required): Role ID.

#### Request Payload (`RoleUpdate`)
| Field | Type | Required | Constraints | Description |
| :--- | :--- | :--- | :--- | :--- |
| `description` | string \| null | No | Max 255 chars | Updated description |

**Example Request Body**:
```json
{
  "description": "Senior HR Officer overseeing all department requests"
}
```

#### Responses
- **`200 OK`**: Updated role object.
- **`404 Not Found`**: `"Role with ID {role_id} not found"`
- **`422 Unprocessable Entity`**

---

### DELETE `/api/v1/rbac/roles/{role_name}`
Deletes a role from the system. Cascades to remove role assignments from users and permission mappings.

- **HTTP Method**: `DELETE`
- **Request Headers**:
  - `Authorization: Bearer <access_token>`
- **Path Parameters**:
  - `role_name` (string, required): Role name identifier.
- **Request Body**: None

#### Responses
- **`204 No Content`**: Role successfully deleted.
- **`404 Not Found`**: `"Role '{role_name}' not found"`

---

### POST `/api/v1/rbac/roles/{role_name}/permissions/{permission_name}`
Attaches a single existing permission to a role using string identifiers.

- **HTTP Method**: `POST`
- **Request Headers**:
  - `Authorization: Bearer <access_token>`
- **Path Parameters**:
  - `role_name` (string, required): Role name.
  - `permission_name` (string, required): Permission name to attach.
- **Request Body**: None

#### Responses
- **`200 OK`**: Updated `RoleRead` object with the attached permission.
- **`404 Not Found`**: Either role or permission does not exist.

---

### DELETE `/api/v1/rbac/roles/{role_name}/permissions/{permission_name}`
Detaches a single permission from a role using string identifiers.

- **HTTP Method**: `DELETE`
- **Request Headers**:
  - `Authorization: Bearer <access_token>`
- **Path Parameters**:
  - `role_name` (string, required): Role name.
  - `permission_name` (string, required): Permission name to detach.
- **Request Body**: None

#### Responses
- **`200 OK`**: Updated `RoleRead` object.
- **`404 Not Found`**: Role or permission not found, or `"Role does not have that permission"`.

---

### POST `/api/v1/rbac/role-permissions`
Bulk attaches permissions to a role using integer database IDs.

- **HTTP Method**: `POST`
- **Request Headers**:
  - `Content-Type: application/json`
  - `Authorization: Bearer <access_token>`

#### Request Payload (`RolePermissionAssignment`)
| Field | Type | Required | Constraints | Description |
| :--- | :--- | :--- | :--- | :--- |
| `role_id` | integer | **Yes** | Positive integer (> 0) | The ID of the role |
| `permission_ids` | array of integers | **Yes** | Min 1 positive integer | List of permission IDs to attach |

**Example Request Body**:
```json
{
  "role_id": 4,
  "permission_ids": [1, 2]
}
```

#### Responses
- **`200 OK`**: Updated `RoleRead` object.
- **`404 Not Found`**: `"Role with ID {id} not found"` or `"Permissions with IDs [...] not found"`.
- **`422 Unprocessable Entity`**: Empty list or non-positive IDs.

---

### PUT `/api/v1/rbac/roles/{role_name}/permissions`
Replaces the complete permission set for a role. Overwrites all existing permissions on the role with the provided list.

- **HTTP Method**: `PUT`
- **Request Headers**:
  - `Content-Type: application/json`
  - `Authorization: Bearer <access_token>`
- **Path Parameters**:
  - `role_name` (string, required): Target role name.

#### Request Payload
Array of strings representing permission names.

**Example Request Body**:
```json
[
  "user:manage",
  "dept:manage"
]
```

#### Responses
- **`200 OK`**: Updated `RoleRead` object with exactly the assigned permissions.
- **`404 Not Found`**: Role not found or any provided permission name not found.
- **`422 Unprocessable Entity`**

---

### DELETE `/api/v1/rbac/users/{user_id}/roles/{role_id}`
Revokes a role from a user. Both path parameters are integer IDs.

- **HTTP Method**: `DELETE`
- **Path Parameters**:
  - `user_id` (integer, required): Target user's ID.
  - `role_id` (integer, required): Role ID to revoke.
- **Authorization**: Role `system_admin` and permission `user:manage`.

#### Responses
- **`200 OK`**: Updated `UserRead` object with the role removed.
- **`404 Not Found`**: User or role not found, or the user does not have that role.

---

## 3. Users Management Endpoints (`/api/v1/users`)

### GET `/api/v1/users/me`
Retrieves the profile and role details of the currently authenticated active user.

- **HTTP Method**: `GET`
- **Requires Authentication**: Yes (Any active user with a valid access token)
- **Request Headers**:
  - `Cookie: access_token=<access_token>`
- **Request Body / Parameters**: None

#### Responses
- **`200 OK`**: Current user profile.
  ```json
  {
    "id": 1,
    "sur_name": "Admin",
    "first_name": "Root",
    "other_name": null,
    "username": "admin",
    "email": "admin@example.com",
    "is_active": true,
    "is_superuser": true,
    "created_at": "2026-11-16T12:00:00Z",
    "roles": [
      {
        "id": 1,
        "name": "system_admin",
        "description": "Full access",
        "permissions": []
      }
    ],
    "role_names": ["system_admin"],
    "permission_names": [],
    "workspaces": [
      {
        "slug": "staff",
        "name": "Staff",
        "description": "Staff profile and self-service",
        "icon_key": "person",
        "display_order": 1
      }
    ]
  }
  ```
- **`401 Unauthorized`**: Token missing, expired, or invalid.
- **`403 Forbidden`**: `"Inactive user."`

---

### GET `/api/v1/users`
Lists registered users one page at a time, ordered by `sur_name`, then `first_name`, then `id`. An optional `search` term narrows the page; `total` always counts every user matching that term, so the client can build a pager without fetching the whole staff list.

- **HTTP Method**: `GET`
- **Requires Authentication**: Yes
- **Access Guard**: Requires Permission `user:manage` (or Superuser).
- **Request Headers**:
  - `Authorization: Bearer <access_token>`
- **Query Parameters**:
  | Parameter | Type | Required | Default | Description |
  | :--- | :--- | :--- | :--- | :--- |
  | `search` | string | No | – | Partial, case-insensitive match on `sur_name`, `first_name`, `other_name`, `username`, `email`, `ippis_number` or `file_number`. Max 100 characters. Blank or whitespace means unfiltered. `%` and `_` are matched literally |
  | `skip` | integer | No | `0` | Records to skip before the page starts. Minimum `0` |
  | `limit` | integer | No | `5` | Records per page. Between `1` and `100` |

#### Responses
- **`200 OK`**: A `UserPage` object: `total` plus `items`, a list of `UserRead`.
  ```json
  {
    "total": 248,
    "items": [
      {
        "id": 1,
        "sur_name": "Admin",
        "first_name": "Root",
        "other_name": null,
        "username": "admin",
        "email": "admin@example.com",
        "is_active": true,
        "is_superuser": true,
        "must_change_password": false,
        "created_at": "2026-11-16T12:00:00Z",
        "created_by_id": null,
        "roles": []
      }
    ]
  }
  ```
- **`401 Unauthorized`** / **`403 Forbidden`**
- **`422 Unprocessable Entity`**: `limit` outside 1–100, negative `skip`, a `search` term over 100 characters, or a non-integer value.

> **Breaking change**: this response was previously a bare JSON array and the default `limit` was `100`. Clients must now read the array from `items`, and ask for a larger `limit` if they still want 100 rows.

---

### GET `/api/v1/users/{user_id}`
Retrieves a specific user's public profile and assigned roles by their user ID.

- **HTTP Method**: `GET`
- **Requires Authentication**: Yes
- **Access Guard**: role `system_admin`, `super_admin` or `hr_admin` with permission `user:manage` (or Superuser).
- **Request Headers**:
  - `Authorization: Bearer <access_token>`
- **Path Parameters**:
  - `user_id` (integer, required): Target user ID.
- **Request Body**: None

The response is `UserRead` plus every editable profile field, the same shape `PATCH` returns: `ippis_number`, `sex`, `file_number`, `designation`, `educational_qualification`, `salary_structure`, `date_of_birth`, `date_of_first_appointment`, `date_of_confirmation`, `date_of_last_promotion`, `department_id`, `unit_id`, `pfa` and `pfa_pin`.

#### Responses
- **`200 OK`**: `UserRead` object.
- **`404 Not Found`**: `"User not found."`
- **`401 Unauthorized`** / **`403 Forbidden`**

---

### POST `/api/v1/users/{user_id}/roles`
Assigns one or more roles to a target user.

- **HTTP Method**: `POST`
- **Requires Authentication**: Yes
- **Access Guard**: Requires Permission `user:manage` (or Superuser).
- **Request Headers**:
  - `Content-Type: application/json`
  - `Authorization: Bearer <access_token>`
- **Path Parameters**:
  - `user_id` (integer, required): Target user ID.

#### Request Payload (`UserRoleAssignment`)
| Field | Type | Required | Constraints | Description |
| :--- | :--- | :--- | :--- | :--- |
| `role_ids` | array of integers | **Yes** | Min 1 item, each > 0 | IDs of the roles to assign to the user |

**Example Request Body**:
```json
{
  "role_ids": [2, 5]
}
```

#### Responses
- **`200 OK`**: Updated `UserRead` object with all assigned roles.
- **`404 Not Found`**: Target user not found, or one or more role IDs do not exist (the message lists the missing IDs).
- **`422 Unprocessable Entity`**: Empty roles array or missing field.

---

### PATCH `/api/v1/users/{user_id}/superuser`
Toggles a user's `is_superuser` flag (`true` $\leftrightarrow$ `false`).

- **HTTP Method**: `PATCH`
- **Requires Authentication**: Yes
- **Access Guard**: Requires Role `system_admin` AND Permission `user:manage` (or Superuser).
- **Request Headers**:
  - `Authorization: Bearer <access_token>`
- **Path Parameters**:
  - `user_id` (integer, required): ID of the user whose superuser status is being toggled.
- **Request Body**: None

#### Responses
- **`200 OK`**: Updated `UserRead` object showing the inverted `is_superuser` status.
- **`404 Not Found`**: `"User not found."`
- **`401 Unauthorized`** / **`403 Forbidden`**

---

## 4. Workspace Endpoints (`/api/v1/workspaces`)

Workspace records configure labels, icons, ordering, and the permission that grants access. The migration seeds Staff, HR, Finance, Setup, and Reports & Analytics. Staff is always returned to every active user; it cannot be disabled or deleted.

The current user's available workspace summaries are included in `GET /api/v1/users/me` under `workspaces`. That response contains only enabled workspaces the caller may access. Workspace navigation is not an authorization boundary: protect each data endpoint with its own permission check.

Workspace administration endpoints require Role `system_admin` AND Permission `user:manage` (or a superuser), matching the existing RBAC administration guard.

### GET `/api/v1/workspaces`
Lists all workspace configurations, including disabled ones and their access permissions. Administrator access required.

### POST `/api/v1/workspaces`
Creates a workspace. A non-default workspace must reference an existing permission. `slug` is immutable after creation.

Example:
```json
{
  "slug": "audit",
  "name": "Audit",
  "description": "Audit and compliance tasks",
  "icon_key": "checklist",
  "display_order": 6,
  "is_enabled": true,
  "is_default": false,
  "access_permission": "workspace:audit"
}
```

### PATCH `/api/v1/workspaces/{slug}`
Updates only the supplied fields. Set `is_enabled` to `false` to hide a workspace without deleting it. Staff must remain enabled, default, and permission-free.

### DELETE `/api/v1/workspaces/{slug}`
Deletes a workspace configuration. Staff cannot be deleted. Deleting a permission referenced by a workspace clears the workspace's access permission, so configure a replacement permission before removing one.

### Workspace permission setup
The migration creates these permission records:

| Permission | Grants access to |
|---|---|
| `workspace:hr` | Human Resources |
| `workspace:finance` | Finance |
| `workspace:setup` | Setup |
| `workspace:reports_analytics` | Reports & Analytics |

Staff does not need a permission; it is available to every active user. Permissions above only control workspace visibility/access. Individual API actions still need their own endpoint permissions.

After applying migrations with `alembic upgrade head`:

1. Use a seeded workspace permission above, or create a custom permission using `POST /api/v1/rbac/permissions` with a name such as `workspace:audit`.
2. Create or use an appropriate role, for example `hr_officer`, using `POST /api/v1/rbac/roles`.
3. Grant the workspace permission to that role using `POST /api/v1/rbac/roles/{role_name}/permissions/{permission_name}`. For example, attach `workspace:hr` to `hr_officer`.
4. Assign the role to a user using `POST /api/v1/users/{user_id}/roles` with `{"role_ids": [<role_id>]}`.
5. Fetch `GET /api/v1/users/me`; the workspace appears in `workspaces` when it is enabled and one of the user's roles grants its access permission.

For example, the request to create a role is:
```json
{
  "name": "hr_officer",
  "description": "Human Resources workspace access"
}
```

Attach its workspace permission with:
```http
POST /api/v1/rbac/roles/hr_officer/permissions/workspace:hr
Cookie: access_token=<admin-session-cookie>
```

For example, attach the Finance permission to the `finance_officer` role:
```http
POST /api/v1/rbac/roles/finance_officer/permissions/workspace:finance
Cookie: access_token=<admin-session-cookie>
```

The frontend should build workspace navigation from the `workspaces` array and map each `slug` to a frontend route. Do not rely on hiding a menu item for security; the backend must check permissions on every protected endpoint.

---

## 5. Additional Codebase Resources (Models & Schemas)

The codebase includes database models, Pydantic schemas, and repositories for features that are partially scaffolded or tested in `api.http`:

### Department & Unit Resources

Located in:
- Models: `src/models/dept.py`, `src/models/unit.py`
- Schemas: `src/schemas/dept.py`, `src/schemas/unit.py`
- Repositories: `src/repositories/dept.py`
- Service: `src/services/dept`
- Sample Requests: `api.http`

#### Department Schemas & Endpoints (Planned/Scaffolded)
Expected routing prefix: `/api/v1/department`

- **`DepartmentCreate` / `DepartmentUpdate` Schema**:
  | Field | Type | Required | Constraints | Description |
  | :--- | :--- | :--- | :--- | :--- |
  | `name` | string | **Yes** | Max 100 chars, unique | Name of the department |
  | `description` | string \| null | No | Max 255 chars | Description of the department |

- **`DepartmentRead` Schema**:
  ```json
  {
    "id": 1,
    "name": "Audit",
    "description": "Handles all audit and compliance.",
    "created_at": "2026-11-17T08:00:00Z",
    "updated_at": "2026-11-17T08:00:00Z"
  }
  ```

- **Operations in `api.http`**:
  - `POST /api/v1/department`: Creates a department.
  - `GET /api/v1/department`: Lists departments.
  - `GET /api/v1/department/{id}`: Retrieves a single department by ID.
  - `PUT /api/v1/department/{id}`: Updates a department.

#### Unit Schemas
Expected routing prefix: `/api/v1/unit`

- **`UnitCreate` / `UnitUpdate` Schema**:
  | Field | Type | Required | Constraints | Description |
  | :--- | :--- | :--- | :--- | :--- |
  | `name` | string | **Yes** | Max 100 chars, unique | Name of the unit |
  | `description` | string \| null | No | Max 255 chars | Description of the unit |
  | `department_id` | integer \| null | No | Foreign key to `departments.id` | Department this unit belongs to |

- **`UnitRead` Schema**:
  ```json
  {
    "id": 1,
    "name": "Internal Audit",
    "description": "Sub-unit handling internal audits.",
    "department_id": 1,
    "created_at": "2026-11-17T08:00:00Z",
    "updated_at": "2026-11-17T08:00:00Z"
  }
  ```

---

### Todos Reference Module
Located in `src/routers/todos.py`, this file serves as a reference implementation for demonstrating object-level and fine-grained authorization (`todo:read`, `todo:create`, `todo:update`, `todo:delete`, `todo:manage`).

- `GET /todos` — List caller's own todos (`todo:read`).
- `GET /todos/all` — List all users' todos (`todo:manage`).
- `POST /todos` — Create a todo (`todo:create`).
- `GET /todos/{todo_id}` — Get single todo (`todo:read`).
- `PATCH /todos/{todo_id}` — Edit todo (`todo:update`).
- `DELETE /todos/{todo_id}` — Remove todo (`todo:delete`).

---

## Locations (`/api/v1/locations`)

### POST `/api/v1/locations/upload`
Creates states and their local governments from one `.xlsx`, `.xls` or `.csv` file (first sheet, max 2 MB) with the columns `state_name` and `lga_name`.

- **Access Guard**: role `system_admin`, `super_admin` or `hr_admin` with permission `user:manage` (or Superuser).
- **Request**: `multipart/form-data` with the file in the `file` field.
- Entries already stored are skipped, comparing names without regard to case, so the file can be uploaded again. One invalid row rejects the whole file.
- **`200 OK`**:
  ```json
  {"states_created": 37, "states_existing": 0, "local_govts_created": 774, "local_govts_existing": 0, "duplicate_rows": 0}
  ```
- **`400`** unreadable or unsupported file, **`409`** concurrent import, **`413`** too large, **`422`** missing columns, no data or invalid rows, **`401`** / **`403`**.

### GET `/api/v1/locations/states`
Lists every state, ordered by name. Any signed-in user.

- **`200 OK`**: `[{"id": 1, "name": "Abia"}]`
- **`401`** / **`403`**

### GET `/api/v1/locations/states/{state_id}/local-govts`
Lists one state's local governments, ordered by name. Any signed-in user.

- **`200 OK`**: `[{"id": 1, "name": "Aba North", "state_id": 1}]`
- **`404`**: `"State not found."`
- **`401`** / **`403`**

---

## State of origin and local government on users

- **`POST /api/v1/auth/register`** (and `demo_user_register`) accept optional `state_of_origin_id` and `local_govt_id`, taken from the `/api/v1/locations` endpoints. A state may be sent alone. **`400`** if a local government is sent without a state or is not in that state, or the state does not exist.
- **User responses** include `state_of_origin` (`{"id", "name"}` or `null`) and `local_govt` (`{"id", "name", "state_id"}` or `null`).
- **Bulk onboarding** uses each row's `ippis_number` (required, 3–50 characters) as the username. Staff log in with it exactly as written in the file. A `username` column, if present, is ignored.
- **Bulk onboarding** files accept optional `state_of_origin` and `local_govt` name columns, matched ignoring case and extra spaces. A row with an unknown state, or a local government missing a state or not in it, is reported as a row error.

---

### PATCH `/api/v1/users/{user_id}`
Edits a user's profile. Only the fields sent change; `null` clears an optional field (`sur_name` and `first_name` cannot be cleared).

- **Access Guard**: role `system_admin`, `super_admin` or `hr_admin` with permission `user:manage` (or Superuser). Only a superuser can edit a superuser.
- **Fields**: `sur_name`, `first_name`, `other_name`, `ippis_number`, `sex`, `file_number`, `designation`, `educational_qualification`, `salary_structure`, `date_of_birth`, `date_of_first_appointment`, `date_of_confirmation`, `date_of_last_promotion`, `department_id`, `unit_id`, `state_of_origin_id`, `local_govt_id`, `pfa`, `pfa_pin`. Any other key, including `email`, `username` or `is_superuser`, returns `422`.
- When changing the state of a user who has a local government, send `local_govt_id` too (a new one, or `null`).
- **`200 OK`**: `UserRead` plus the profile fields above.
- **`400`** unknown department, unit or state, or local government not in the state; **`403`**; **`404`** unknown user; **`409`** IPPIS number, file number or PFA PIN already used; **`422`** invalid field.
