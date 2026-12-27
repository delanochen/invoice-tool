"""Normalization helpers for talent pool matching, languages, and age."""

from __future__ import annotations

import re
from datetime import date

LANGUAGE_ALIASES = {
    "english": "English",
    "en": "English",
    "英语": "English",
    "英文": "English",
    "spanish": "Spanish",
    "es": "Spanish",
    "español": "Spanish",
    "espanol": "Spanish",
    "西班牙语": "Spanish",
    "chinese": "Chinese",
    "mandarin": "Chinese",
    "zh": "Chinese",
    "中文": "Chinese",
    "汉语": "Chinese",
    "普通话": "Chinese",
}

BILINGUAL_HINTS = (
    "bilingual",
    "双语",
    "english+spanish",
    "english/spanish",
    "english and spanish",
    "spanish and english",
    "中英",
    "中西",
)

ROLE_LABELS = {
    "field_worker": "一线工人",
    "electrical_technician": "电气技术员",
    "commissioning_engineer": "调试工程师",
    "helper_apprentice": "帮手/学徒",
    "other": "其他",
}

STATUS_LABELS = {
    "new": "新建",
    "in_pool": "储备中",
    "contacted": "已联系",
    "interviewed": "已面试",
    "hired": "已录用",
    "archived": "已归档",
}

AGE_BRACKETS = {
    "18-25": (18, 25),
    "26-35": (26, 35),
    "36-45": (36, 45),
    "46+": (46, 120),
}

STARTER_TAGS = (
    ("双语", "#0f766e"),
    ("Bilingual", "#0f766e"),
    ("电工执照", "#1d4ed8"),
    ("OSHA", "#b45309"),
    ("休斯顿本地", "#7c3aed"),
    ("一线工人", "#334155"),
    ("调试工程师", "#0369a1"),
    ("可出差", "#047857"),
    ("学徒/帮手", "#9f1239"),
)

_NON_DIGIT = re.compile(r"\D+")
_YEAR = re.compile(r"(19|20)\d{2}")


def normalize_email(value):
    text = str(value or "").strip().lower()
    return text if "@" in text else ""


def normalize_phone(value):
    digits = _NON_DIGIT.sub("", str(value or ""))
    if len(digits) == 11 and digits.startswith("1"):
        digits = digits[1:]
    return digits


def split_multi(value):
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        items = value
    else:
        items = re.split(r"[,;/|，、]+", str(value))
    result = []
    seen = set()
    for item in items:
        text = str(item or "").strip()
        if not text:
            continue
        key = text.lower()
        if key in seen:
            continue
        seen.add(key)
        result.append(text)
    return result


def _alias_in_text(alias, text, lowered):
    if len(alias) <= 2 or alias.isascii():
        return re.search(rf"(?<!\w){re.escape(alias)}(?!\w)", lowered) is not None
    return alias in text or alias in lowered


def normalize_language_token(value):
    text = str(value or "").strip()
    if not text:
        return ""
    lowered = text.lower()
    for alias, canonical in LANGUAGE_ALIASES.items():
        if lowered == alias or text == alias or _alias_in_text(alias, text, lowered):
            # Free-text phrases such as "Seeking helper role, English" should
            # not keep the whole clause as a language name.
            if lowered == alias or text == alias or len(text) <= 24:
                return canonical
    if "bilingual" in lowered or "双语" in text:
        return ""
    if len(text) <= 20 and " " not in text:
        return text
    return ""


def normalize_languages(value):
    languages = []
    seen = set()
    bilingual = False
    raw_items = split_multi(value) if not isinstance(value, str) or "," in str(value) or "、" in str(value) else [value]
    if isinstance(value, str) and value.strip() and not raw_items:
        raw_items = [value]
    blob = " ".join(str(item) for item in (value if isinstance(value, (list, tuple)) else [value or ""]))
    blob_lower = blob.lower()
    if any(hint in blob_lower or hint in blob for hint in BILINGUAL_HINTS):
        bilingual = True
    for item in raw_items:
        token = normalize_language_token(item)
        if not token:
            if item and ("bilingual" in str(item).lower() or "双语" in str(item)):
                bilingual = True
            continue
        if token not in seen:
            seen.add(token)
            languages.append(token)
    for alias, canonical in LANGUAGE_ALIASES.items():
        if _alias_in_text(alias, blob, blob_lower) and canonical not in seen:
            seen.add(canonical)
            languages.append(canonical)
    if len(languages) >= 2:
        bilingual = True
    return languages, bilingual


def languages_to_text(languages):
    return ", ".join(languages or [])


def parse_optional_int(value, minimum=None, maximum=None):
    if value is None or str(value).strip() == "":
        return None
    try:
        number = int(str(value).strip())
    except (TypeError, ValueError):
        match = _YEAR.search(str(value))
        if not match:
            return None
        number = int(match.group(0))
    if minimum is not None and number < minimum:
        return None
    if maximum is not None and number > maximum:
        return None
    return number


def current_year(today=None):
    return (today or date.today()).year


def computed_age(birth_year=None, age=None, today=None):
    year = parse_optional_int(birth_year, 1920, current_year(today))
    if year:
        return current_year(today) - year
    stored = parse_optional_int(age, 14, 90)
    return stored


def parse_location(value):
    text = str(value or "").strip()
    city = ""
    state = ""
    zip_code = ""
    if not text or text in {"未显示", "None"}:
        return {"location": text, "city": "", "state": "", "zip": ""}
    zip_match = re.search(r"\b(\d{5})(?:-\d{4})?\b", text)
    if zip_match:
        zip_code = zip_match.group(1)
    state_match = re.search(r"\b([A-Z]{2})\b", text)
    if state_match:
        state = state_match.group(1)
    elif re.search(r"\bTexas\b", text, re.I):
        state = "TX"
    city_part = text.split(",")[0].strip()
    city_part = re.sub(r"[（(].*$", "", city_part).strip()
    if city_part and city_part not in {"未写明", "未显示"}:
        city = city_part
    return {"location": text, "city": city, "state": state, "zip": zip_code}


def infer_source_channel(value):
    text = str(value or "").strip()
    lowered = text.lower()
    mapping = (
        ("nextdoor", "Nextdoor"),
        ("website", "Website Form"),
        ("job application form", "Website Form"),
        ("linkedin", "LinkedIn"),
        ("facebook", "Facebook"),
        ("tiktok", "TikTok"),
        ("reddit", "Reddit"),
        ("postjobfree", "PostJobFree"),
        ("chineseinhouston", "ChineseInHouston"),
        ("社区招聘", "Nextdoor"),
    )
    for needle, label in mapping:
        if needle in lowered or needle in text:
            return label
    return text[:120] if text else ""


def infer_role_category(*parts):
    blob = " ".join(str(part or "") for part in parts).lower()
    if any(token in blob for token in ("commission", "调试", "startup engineer")):
        return "commissioning_engineer"
    if any(token in blob for token in ("apprentice", "helper", "学徒", "帮手", "帮工")):
        return "helper_apprentice"
    if any(token in blob for token in ("electric", "电气", "电工", "journeyman")):
        return "electrical_technician"
    if any(token in blob for token in ("field", "一线", "现场", "technician")):
        return "field_worker"
    return "other"


def infer_status(value):
    text = str(value or "").strip().lower()
    if not text:
        return "new"
    if any(token in text for token in ("hired", "录用", "入职")):
        return "hired"
    if any(token in text for token in ("interview", "面试")):
        return "interviewed"
    if any(token in text for token in ("contact", "已联系", "已回复", "dm", "好友邀请", "pending")):
        return "contacted"
    if any(token in text for token in ("archiv", "归档")):
        return "archived"
    if any(token in text for token in ("pool", "储备")):
        return "in_pool"
    return "new"


def infer_tags_from_text(*parts, languages=None, bilingual=False, location="", licenses=""):
    blob = " ".join(str(part or "") for part in parts)
    lowered = blob.lower()
    tags = []
    langs = languages or []
    if bilingual or len(langs) >= 2 or any(hint in lowered or hint in blob for hint in BILINGUAL_HINTS):
        tags.extend(["双语", "Bilingual"])
    license_blob = f"{licenses} {blob}".lower()
    if any(token in license_blob for token in ("tdlr", "journeyman", "electrician license", "电工执照", "apprentice license")):
        tags.append("电工执照")
    if "osha" in license_blob:
        tags.append("OSHA")
    location_blob = f"{location} {blob}".lower()
    if any(token in location_blob for token in ("houston", "休斯顿", "humble", "katy", "pasadena", "spring, tx")):
        tags.append("休斯顿本地")
    if any(token in lowered or token in blob for token in ("field worker", "一线", "现场工人")):
        tags.append("一线工人")
    if any(token in lowered or token in blob for token in ("commission", "调试")):
        tags.append("调试工程师")
    if any(token in lowered or token in blob for token in ("travel", "出差", "willing to travel")):
        tags.append("可出差")
    if any(token in lowered or token in blob for token in ("apprentice", "helper", "学徒", "帮手", "帮工")):
        tags.append("学徒/帮手")
    # unique preserve order
    seen = set()
    result = []
    for tag in tags:
        if tag not in seen:
            seen.add(tag)
            result.append(tag)
    return result


def first_text(value):
    if value is None:
        return ""
    if isinstance(value, list):
        for item in value:
            text = first_text(item)
            if text:
                return text
        return ""
    if isinstance(value, dict):
        for key in ("normalized", "number", "address", "url", "value", "name"):
            if value.get(key):
                return str(value.get(key)).strip()
        return ""
    return str(value).strip()


def join_texts(value, limit=4000):
    if value is None:
        return ""
    if isinstance(value, list):
        parts = [join_texts(item, limit=limit) for item in value]
        text = "; ".join(part for part in parts if part)
    elif isinstance(value, dict):
        parts = []
        for key in ("title", "company", "dates", "details", "credential", "school", "platform", "handle", "url", "summary"):
            if value.get(key):
                parts.append(str(value.get(key)).strip())
        text = " / ".join(parts) if parts else first_text(value)
    else:
        text = str(value).strip()
    return text[:limit]
