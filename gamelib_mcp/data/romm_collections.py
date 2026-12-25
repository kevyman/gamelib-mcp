"""RomM collection operations using a dedicated, opt-in credential."""

import os
from typing import Annotated, Literal

import httpx
from fastmcp.exceptions import ToolError
from pydantic import BaseModel, Field, TypeAdapter, ValidationError

_MAX_PAGE = 100
_MAX_MEMBERS = 100
RomId = Annotated[int, Field(gt=0)]


class _Collection(BaseModel):
    id: RomId
    name: str
    rom_ids: list[RomId]
    is_public: bool


_COLLECTIONS = TypeAdapter(list[_Collection])


def _client(writing: bool = False) -> httpx.AsyncClient:
    token = os.environ.get("ROMM_COLLECTION_API_TOKEN", "").strip()
    if not token and not writing:
        token = os.environ.get("ROMM_API_TOKEN", "").strip()
    if not token:
        raise ToolError(
            "Set ROMM_COLLECTION_API_TOKEN to enable RomM collection tools."
        )
    try:
        base = httpx.URL(os.environ.get("ROMM_BASE_URL", "").strip())
    except httpx.InvalidURL:
        raise ToolError(
            "Set ROMM_BASE_URL to the HTTPS URL of your RomM instance."
        ) from None
    if (
        base.scheme != "https"
        or not base.host
        or base.userinfo
        or base.query
        or base.fragment
    ):
        raise ToolError("Set ROMM_BASE_URL to the HTTPS URL of your RomM instance.")
    return httpx.AsyncClient(
        base_url=base.copy_with(path=f"{base.path.rstrip('/')}/api/collections/"),
        headers={"Authorization": f"Bearer {token}"},
        follow_redirects=False,
        timeout=30,
    )


async def _request(
    client: httpx.AsyncClient,
    method: str,
    path: str = "",
    *,
    name: str | None = None,
    rom_ids: list[int] | None = None,
) -> object:
    try:
        if name is not None:
            response = await client.post(
                path, params={"is_public": "false"}, files={"name": (None, name)}
            )
        elif rom_ids is not None:
            response = await client.request(method, path, json={"rom_ids": rom_ids})
        else:
            response = await client.request(method, path)
        response.raise_for_status()
        return response.json()
    except httpx.HTTPStatusError as exc:
        status = exc.response.status_code
        if status in {401, 403}:
            raise ToolError(
                "RomM denied access. Check token scopes and collection ownership."
            ) from None
        if status == 409:
            raise ToolError(
                "That collection name already exists. List collections to find its ID."
            ) from None
        raise ToolError(
            f"RomM returned HTTP {status}. Check the collection and ROM IDs."
        ) from None
    except (httpx.RequestError, UnicodeError, ValueError):
        raise ToolError(
            "RomM did not return a usable response. Check its URL and connection."
        ) from None


def _collection(payload: object) -> _Collection:
    try:
        return _Collection.model_validate(payload)
    except ValidationError:
        raise ToolError(
            "RomM returned an invalid collection. Inspect it in RomM before retrying."
        ) from None


def _summary(collection: _Collection) -> dict:
    return {
        "id": collection.id,
        "name": collection.name[:400],
        "is_public": collection.is_public,
        "rom_count": len(collection.rom_ids),
    }


def _page(values: list, limit: int, offset: int) -> dict:
    return {
        "items": values[offset : offset + limit],
        "total": len(values),
        "offset": offset,
        "truncated": offset + limit < len(values),
    }


async def list_romm_collections(
    collection_id: int | None, limit: int, offset: int
) -> dict:
    if (
        not 1 <= limit <= _MAX_PAGE
        or offset < 0
        or (collection_id is not None and collection_id < 1)
    ):
        raise ToolError(
            "Use a positive collection ID, limit from 1 to 100, and offset of zero or more."
        )
    async with _client() as client:
        if collection_id is not None:
            collection = _collection(await _request(client, "GET", str(collection_id)))
            page = _page(collection.rom_ids, limit, offset)
            return {
                "collection": _summary(collection),
                "rom_ids": page.pop("items"),
                **page,
            }
        payload = await _request(client, "GET")
    try:
        collections = _COLLECTIONS.validate_python(payload)
    except ValidationError:
        raise ToolError(
            "RomM returned an invalid collection list. Check the RomM server version."
        ) from None
    return _page([_summary(item) for item in collections], limit, offset)


def _members(rom_ids: list[int]) -> list[int]:
    if not 1 <= len(rom_ids) <= _MAX_MEMBERS or any(
        type(rom_id) is not int or rom_id < 1 for rom_id in rom_ids
    ):
        raise ToolError("Supply 1 to 100 positive, exact RomM ROM IDs.")
    return list(dict.fromkeys(rom_ids))


async def _edit_members(
    client: httpx.AsyncClient,
    collection_id: int,
    action: Literal["add", "remove"],
    rom_ids: list[int],
) -> dict:
    method = "POST" if action == "add" else "DELETE"
    collection = _collection(
        await _request(client, method, f"{collection_id}/roms", rom_ids=rom_ids)
    )
    present = set(collection.rom_ids)
    unmatched = [rid for rid in rom_ids if (rid in present) != (action == "add")]
    if unmatched:
        raise ToolError(
            f"RomM collection {collection_id} did not reflect the requested {action} for IDs "
            f"{unmatched}. Inspect its membership before retrying."
        )
    return {"collection": _summary(collection), "action": action, "rom_ids": rom_ids}


async def create_romm_collection(name: str, rom_ids: list[int]) -> dict:
    name = name.strip()
    if not name or len(name) > 400:
        raise ToolError("Use a collection name between 1 and 400 characters.")
    rom_ids = _members(rom_ids)
    async with _client(writing=True) as client:
        created = _collection(await _request(client, "POST", name=name))
        try:
            return await _edit_members(client, created.id, "add", rom_ids)
        except ToolError as exc:
            raise ToolError(
                f"RomM created collection {created.id}, but membership could not be verified. "
                f"Inspect the collection and use edit_romm_collection for any missing IDs. {exc}"
            ) from None


async def edit_romm_collection(
    collection_id: int, action: Literal["add", "remove"], rom_ids: list[int]
) -> dict:
    if collection_id < 1 or action not in {"add", "remove"}:
        raise ToolError("Use a positive collection ID and action 'add' or 'remove'.")
    rom_ids = _members(rom_ids)
    async with _client(writing=True) as client:
        return await _edit_members(client, collection_id, action, rom_ids)
