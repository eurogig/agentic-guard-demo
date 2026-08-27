"""Public-safe branding response. Deliberately a NARROW, distinct model —
never the ORM `AppConfig` row serialized wholesale — so a field added to
AppConfig for internal/admin use doesn't silently become public just
because someone forgot to exclude it. (AppConfig itself has no credential
columns at all, per app/db/models/app_config.py, but this extra narrowing
is cheap insurance and documents intent.)"""

from __future__ import annotations

from typing import TYPE_CHECKING

from pydantic import BaseModel

if TYPE_CHECKING:
    from app.db.models.app_config import AppConfig


class FeatureItem(BaseModel):
    title: str
    description: str


class BrandingOut(BaseModel):
    business_name: str
    tagline: str
    hero_text: str
    hero_image_url: str
    logo_url: str
    theme: str
    cta_text: str
    features: list[FeatureItem]

    @classmethod
    def from_config(cls, cfg: "AppConfig") -> "BrandingOut":
        """Single builder shared by the public and admin branding
        endpoints, so a field added here can't be forgotten at one of the
        three call sites."""
        return cls(
            business_name=cfg.business_name,
            tagline=cfg.tagline,
            hero_text=cfg.hero_text,
            hero_image_url=cfg.hero_image_url,
            logo_url=cfg.logo_url,
            theme=cfg.theme,
            cta_text=cfg.cta_text,
            features=[FeatureItem(**f) for f in cfg.features_json],
        )


class BrandingUpdate(BaseModel):
    business_name: str | None = None
    tagline: str | None = None
    hero_text: str | None = None
    hero_image_url: str | None = None
    logo_url: str | None = None
    theme: str | None = None
    cta_text: str | None = None
    features: list[FeatureItem] | None = None
    system_prompt: str | None = None
