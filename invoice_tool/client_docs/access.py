"""客户往来文档 is limited to Noby and Ethan.

OA stores people in ``users`` with ``name``, ``english_name`` and ``email``.
Role defaults must not grant this module: other admins, managers, finance and
employees are denied even if a permission override is enabled.
"""

from __future__ import annotations


# Confirmed production mailbox for the founder. Other addresses are matched
# only when they belong to the same allowlisted people below.
ALLOWED_EMAILS = frozenset(
    {
        "nobychen@prasinospower.com",
    }
)

# Exact name / english_name values used in OA. Matching is case-insensitive
# and never a substring, so unrelated staff cannot inherit access.
NOBY_NAMES = frozenset(
    {
        "陈永明",
        "noby chen",
        "noby",
    }
)
ETHAN_NAMES = frozenset(
    {
        "陈亦珹",
        "陈永",
        "yong chen",
        "ethan chen",
        "ethan",
    }
)
ALLOWED_NAMES = NOBY_NAMES | ETHAN_NAMES


def _field(user, key):
    if user is None:
        return ""
    try:
        value = user[key]
    except Exception:
        value = getattr(user, key, "")
    return str(value or "").strip()


def _normalized(value):
    return " ".join((value or "").casefold().split())


def user_can_access_client_docs(user):
    """Return True only for Noby or Ethan, using email and stored names."""
    if not user:
        return False
    email = _normalized(_field(user, "email"))
    if email in ALLOWED_EMAILS:
        return True
    names = {
        _normalized(_field(user, "name")),
        _normalized(_field(user, "english_name")),
    }
    names.discard("")
    return bool(names & ALLOWED_NAMES)
