"""Public-safe branding response. Deliberately a NARROW, distinct model —
never the ORM `AppConfig` row serialized wholesale — so a field added to
AppConfig for internal/admin use doesn't silently become public just
because someone forgot to exclude it. (AppConfig itself has no credential
columns at all, per app/db/models/app_config.py, but this extra narrowing
is cheap insurance and documents intent.)"""

from __future__ import annotations

from pydantic import BaseModel


class BrandingOut(BaseModel):
    business_name: str
    tagline: str
    hero_text: str
    hero_image_url: str
    logo_url: str
    theme: str


class BrandingUpdate(BaseModel):
    business_name: str | None = None
    tagline: str | None = None
    hero_text: str | None = None
    hero_image_url: str | None = None
    logo_url: str | None = None
    theme: str | None = None
    system_prompt: str | None = None
