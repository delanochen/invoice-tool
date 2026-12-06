"""Base catalog domain registration."""

from .name_display import build_master_name, master_name_value, page_master_data_names
from .routes import register_catalog_routes
from .services import (
    MRO_CANONICAL_PROJECT_NAME,
    build_catalog_services,
    is_mro_alias_project_name,
    is_mro_project_name,
    normalized_project_name,
    project_name_key,
)

__all__ = [
    "MRO_CANONICAL_PROJECT_NAME",
    "build_master_name",
    "master_name_value",
    "page_master_data_names",
    "build_catalog_services",
    "is_mro_alias_project_name",
    "is_mro_project_name",
    "normalized_project_name",
    "project_name_key",
    "register_catalog_routes",
]
