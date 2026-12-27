"""Parse collected hiring JSON/CSV into talent-pool records. No PII is stored here."""

from __future__ import annotations

import csv
import io
import json

from .normalize import (
    first_text,
    infer_role_category,
    infer_source_channel,
    infer_status,
    infer_tags_from_text,
    join_texts,
    normalize_languages,
    parse_location,
    parse_optional_int,
)


CSV_FIELD_ALIASES = {
    "full_name": ("full_name", "name", "姓名", "full name"),
    "phone": ("phone", "phones", "电话", "手机", "mobile"),
    "email": ("email", "emails", "邮箱"),
    "location": ("location", "city", "地点", "城市"),
    "social_profile_url": ("social_profile_url", "linkedin", "profile", "url", "社交主页"),
    "source_channel": ("source_channel", "source", "来源"),
    "role_category": ("role_category", "role", "category", "岗位"),
    "status": ("status", "状态"),
    "languages": ("languages", "language", "语言"),
    "birth_year": ("birth_year", "出生年"),
    "age": ("age", "年龄"),
    "licenses": ("licenses", "licenses_certifications", "certifications", "执照", "证书"),
    "experience_summary": ("experience_summary", "summary", "experience", "经验"),
    "expected_compensation": ("expected_compensation", "compensation", "期望薪资"),
    "availability": ("availability", "start_date", "到岗"),
    "notes": ("notes", "备注"),
}


def detect_format(payload, filename=""):
    name = (filename or "").lower()
    if name.endswith(".csv"):
        return "csv"
    if isinstance(payload, list):
        return "candidates"
    if isinstance(payload, dict) and isinstance(payload.get("records"), list):
        return "field_workers"
    if isinstance(payload, dict) and isinstance(payload.get("candidates"), list):
        return "candidates"
    raise ValueError("无法识别导入文件。请上传 candidates.json、field_workers.json 或 CSV。")


def parse_upload(raw_bytes, filename=""):
    name = (filename or "").lower()
    text = raw_bytes.decode("utf-8-sig")
    if name.endswith(".csv") or (not name.endswith(".json") and _looks_like_csv(text)):
        return parse_csv(text)
    payload = json.loads(text)
    kind = detect_format(payload, filename)
    if kind == "field_workers":
        return [map_field_worker(item) for item in payload.get("records") or [] if isinstance(item, dict)]
    rows = payload if isinstance(payload, list) else payload.get("candidates") or []
    return [map_candidate(item) for item in rows if isinstance(item, dict)]


def parse_csv(text):
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise ValueError("CSV 缺少表头。")
    records = []
    for row in reader:
        mapped = {}
        lowered = {str(key or "").strip().lower(): value for key, value in row.items()}
        for field, aliases in CSV_FIELD_ALIASES.items():
            for alias in aliases:
                if alias.lower() in lowered and str(lowered[alias.lower()] or "").strip():
                    mapped[field] = lowered[alias.lower()]
                    break
        if mapped.get("full_name"):
            records.append(finalize_record(mapped))
    return records


def map_candidate(item):
    phones = item.get("phones") or []
    emails = item.get("emails") or []
    source = item.get("source") if isinstance(item.get("source"), dict) else {}
    source_text = source.get("channel") or source.get("mailbox") or item.get("source") or ""
    licenses = join_texts(
        item.get("licenses_certifications")
        or item.get("certifications")
        or item.get("tdlr_license")
        or ""
    )
    if item.get("tdlr_license"):
        licenses = "; ".join(part for part in (licenses, str(item.get("tdlr_license"))) if part)
    experience_parts = [
        item.get("summary") or "",
        join_texts(item.get("work_experience") or []),
        item.get("applicant_message") or "",
        join_texts(item.get("skills") or []),
        join_texts(item.get("education") or []),
    ]
    notes_parts = [
        item.get("reply_status") or "",
        item.get("status") or "",
        item.get("work_authorization") or "",
        item.get("applied_position") or "",
    ]
    languages, bilingual = normalize_languages(
        item.get("languages") or item.get("language") or _language_hints(item)
    )
    location = parse_location(item.get("location"))
    record = {
        "full_name": item.get("full_name") or item.get("name_as_in_resume") or item.get("name_as_in_email") or "",
        "phone": first_text(phones) or first_text(item.get("phone")),
        "email": first_text(emails) or first_text(item.get("email")),
        "location": location["location"],
        "city": location["city"],
        "state": location["state"],
        "zip": location["zip"],
        "social_profile_url": item.get("linkedin") or first_text(item.get("social_profiles")) or "",
        "source_channel": infer_source_channel(source_text) or "Email",
        "role_category": infer_role_category(item.get("applied_position"), item.get("summary"), licenses),
        "status": infer_status(item.get("status") or item.get("reply_status")),
        "languages": languages,
        "bilingual": bilingual,
        "birth_year": parse_optional_int(item.get("birth_year"), 1920, 2012),
        "age": parse_optional_int(item.get("age"), 14, 90),
        "licenses": licenses,
        "experience_summary": "\n".join(part for part in experience_parts if part).strip(),
        "expected_compensation": item.get("expected_compensation") or "",
        "availability": item.get("availability") or "",
        "notes": "\n".join(part for part in notes_parts if part).strip(),
        "source_external_id": str(item.get("id") or ""),
        "resume_path": item.get("resume_path") or item.get("resume_file") or "",
    }
    return finalize_record(record)


def map_field_worker(item):
    languages, bilingual = normalize_languages(item.get("languages") or [])
    location = parse_location(item.get("location"))
    licenses = join_texts(item.get("certifications") or [])
    skills = join_texts(item.get("trade_skills") or [])
    profile = _profile_url(item.get("social_profiles"))
    notes = "\n".join(
        part
        for part in (
            item.get("notes") or "",
            item.get("status") or "",
            item.get("company") or "",
            f"category: {item.get('category')}" if item.get("category") else "",
        )
        if part
    )
    record = {
        "full_name": item.get("name") or item.get("full_name") or "",
        "phone": first_text(item.get("phone")),
        "email": first_text(item.get("email")),
        "location": location["location"],
        "city": location["city"],
        "state": location["state"],
        "zip": location["zip"],
        "social_profile_url": profile,
        "source_channel": infer_source_channel(item.get("source")),
        "role_category": infer_role_category(item.get("category"), skills, licenses),
        "status": infer_status(item.get("status")),
        "languages": languages,
        "bilingual": bilingual,
        "birth_year": parse_optional_int(item.get("birth_year"), 1920, 2012),
        "age": parse_optional_int(item.get("age"), 14, 90),
        "licenses": licenses,
        "experience_summary": skills,
        "expected_compensation": item.get("expected_compensation") or "",
        "availability": item.get("availability") or item.get("date_added") or "",
        "notes": notes,
        "source_external_id": str(item.get("id") or ""),
    }
    if item.get("category") == "direct_contact" and record["status"] == "new":
        record["status"] = "contacted"
    return finalize_record(record)


def finalize_record(record):
    languages = record.get("languages") or []
    if isinstance(languages, str):
        languages, bilingual_from_text = normalize_languages(languages)
        record["bilingual"] = bool(record.get("bilingual") or bilingual_from_text)
    record["languages"] = languages
    record["full_name"] = str(record.get("full_name") or "").strip()
    record["age"] = parse_optional_int(record.get("age"), 14, 90)
    record["birth_year"] = parse_optional_int(record.get("birth_year"), 1920, 2012)
    location = parse_location(record.get("location") or record.get("city") or "")
    record.setdefault("city", location["city"])
    record.setdefault("state", location["state"])
    record.setdefault("zip", location["zip"])
    if not record.get("location"):
        record["location"] = location["location"]
    tags = list(record.get("tags") or [])
    tags.extend(
        infer_tags_from_text(
            record.get("experience_summary"),
            record.get("notes"),
            record.get("licenses"),
            record.get("role_category"),
            languages=languages,
            bilingual=bool(record.get("bilingual")),
            location=record.get("location") or "",
            licenses=record.get("licenses") or "",
        )
    )
    seen = set()
    record["tags"] = []
    for tag in tags:
        name = str(tag).strip()
        if name and name not in seen:
            seen.add(name)
            record["tags"].append(name)
    if not record.get("role_category"):
        record["role_category"] = infer_role_category(
            record.get("experience_summary"), record.get("licenses")
        )
    if record.get("role_category") not in {
        "field_worker",
        "electrical_technician",
        "commissioning_engineer",
        "helper_apprentice",
        "other",
    }:
        record["role_category"] = infer_role_category(record.get("role_category"))
    if record.get("status") not in {
        "new",
        "in_pool",
        "contacted",
        "interviewed",
        "hired",
        "archived",
    }:
        record["status"] = infer_status(record.get("status"))
    return record


def _profile_url(profiles):
    if not profiles:
        return ""
    if isinstance(profiles, str):
        return profiles.strip()
    for item in profiles:
        if isinstance(item, dict) and item.get("url"):
            return str(item.get("url")).strip()
        if isinstance(item, str) and item.strip():
            return item.strip()
    return ""


def _language_hints(item):
    blob = " ".join(
        str(part or "")
        for part in (
            item.get("summary"),
            item.get("applicant_message"),
            join_texts(item.get("skills") or []),
            item.get("notes"),
        )
    )
    return blob


def _looks_like_csv(text):
    first = (text or "").splitlines()[:1]
    if not first:
        return False
    header = first[0].lower()
    return "," in header and any(token in header for token in ("name", "email", "phone", "姓名"))
