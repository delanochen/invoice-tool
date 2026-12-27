"""人才储备库：收集、标记、筛选并联系求职者与一线工人。"""

from .routes import register_talent_pool_routes
from .services import TalentPoolService

__all__ = ["TalentPoolService", "register_talent_pool_routes"]
