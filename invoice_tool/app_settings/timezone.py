"""Legacy-compatible timezone helpers; explicit runtime dependencies."""


def get_timezone_name(*, DEFAULT_TIMEZONE, get_setting):
    return get_setting("app_timezone", DEFAULT_TIMEZONE) or DEFAULT_TIMEZONE


def app_timezone(*, DEFAULT_TIMEZONE, ZoneInfo, ZoneInfoNotFoundError, get_timezone_name):
    try:
        return ZoneInfo(get_timezone_name())
    except ZoneInfoNotFoundError:
        return ZoneInfo(DEFAULT_TIMEZONE)


def _clock_from_current_app():
    """Settings-aware clock stored on the active Flask app, if a request is open."""
    try:
        from flask import current_app, has_app_context
        if not has_app_context():
            return None
        clock = current_app.config.get("APP_TODAY")
    except Exception:
        return None
    return clock if callable(clock) else None


def app_today(*, app_timezone=None, datetime=None, ZoneInfo=None, DEFAULT_TIMEZONE="America/Chicago"):
    """Calendar date in the application timezone.

    Pass ``app_timezone`` (the settings-backed zone). With no arguments, use
    the clock registered on the current Flask app. If that zone cannot be
    resolved, fall back to America/Chicago so a UTC container clock cannot
    move business dates onto the next day after 18:00 Central Time.
    """
    if app_timezone is None and datetime is None:
        clock = _clock_from_current_app()
        if clock is not None:
            try:
                return clock()
            except Exception:
                pass
    from datetime import datetime as _datetime
    from zoneinfo import ZoneInfo as _ZoneInfo

    datetime = datetime or _datetime
    ZoneInfo = ZoneInfo or _ZoneInfo
    zone = None
    if app_timezone is not None:
        try:
            zone = app_timezone()
        except Exception:
            zone = None
    if zone is None:
        zone = ZoneInfo(DEFAULT_TIMEZONE)
    return datetime.now(zone).date()
