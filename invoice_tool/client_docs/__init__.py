"""客户往来文档：按客户整理对外函件、协议、报价与现场 SOP。"""

from .access import user_can_access_client_docs
from .routes import register_client_docs_routes
from .services import ClientDocsService

__all__ = [
    "ClientDocsService",
    "register_client_docs_routes",
    "user_can_access_client_docs",
]
