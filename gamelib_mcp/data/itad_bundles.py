"""Public bundle listings from IsThereAnyDeal's regional feed."""

import os

import httpx
from pydantic import BaseModel, Field

from .itad import _ITAD_BASE, _ITAD_TIMEOUT

_PAGE_SIZE = 50
_MAX_PAGES = 4


class BundlePrice(BaseModel):
    amount: float = Field(ge=0, allow_inf_nan=False)
    currency: str = Field(pattern=r"^[A-Z]{3}$")


class CatalogGame(BaseModel):
    id: str
    title: str
    type: str | None = None


class CatalogTier(BaseModel):
    price: BundlePrice | None = None
    addon: bool = False
    games: list[CatalogGame]


class CatalogRetailer(BaseModel):
    name: str


class CatalogBundle(BaseModel):
    id: int = Field(gt=0)
    title: str
    page: CatalogRetailer
    expiry: str | None = None
    tiers: list[CatalogTier]


async def fetch_active_bundles(country: str) -> tuple[list[CatalogBundle], bool]:
    """Fetch up to 200 nonexpired listings, preserving source and tier ordering."""
    api_key = os.environ["ITAD_API_KEY"]
    bundles: dict[int, CatalogBundle] = {}
    async with httpx.AsyncClient(
        base_url=_ITAD_BASE,
        timeout=_ITAD_TIMEOUT,
        headers={"ITAD-API-Key": api_key, "User-Agent": "gamelib-mcp/1.0"},
    ) as client:
        for page in range(_MAX_PAGES):
            response = await client.get(
                "/bundles/v1",
                params={
                    "country": country,
                    "limit": _PAGE_SIZE,
                    "offset": page * _PAGE_SIZE,
                    "expired": "false",
                },
            )
            response.raise_for_status()
            payload = response.json()
            if not isinstance(payload, list):
                raise ValueError("Invalid bundle listing")
            for row in payload:
                bundle = CatalogBundle.model_validate(row)
                bundles[bundle.id] = bundle
            if len(payload) < _PAGE_SIZE:
                return list(bundles.values()), False
    return list(bundles.values()), True
