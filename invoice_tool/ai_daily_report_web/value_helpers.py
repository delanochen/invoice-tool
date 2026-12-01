"""Legacy-compatible residual_ai_values helpers; explicit runtime dependencies."""

from zoneinfo import ZoneInfo

from invoice_tool.app_settings.timezone import app_today


def ai_search_like(value):
    return f"%{str(value or '').strip()}%"


def _ai_daily_report_business_date(*, app_timezone, datetime) -> str:
    """Get current business date in app timezone."""
    return app_today(
        app_timezone=app_timezone,
        datetime=datetime,
        ZoneInfo=ZoneInfo,
        DEFAULT_TIMEZONE="America/Chicago",
    ).isoformat()
