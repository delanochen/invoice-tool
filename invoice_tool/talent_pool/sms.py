"""Pluggable SMS provider for talent-pool outreach.

The invoice-tool repository has no SMS vendor configured today. Bulk SMS stays
disabled until credentials are supplied; enabling it later only needs env vars.
"""

from __future__ import annotations

import base64
import json
import os
import urllib.error
import urllib.parse
import urllib.request


class SmsNotConfigured(RuntimeError):
    """Raised when bulk SMS is requested without provider credentials."""


class SmsProvider:
    name = "none"

    def configured(self):
        return False

    def configuration_help(self):
        return (
            "尚未配置短信服务。设置环境变量 TALENT_SMS_PROVIDER=twilio，以及 "
            "TWILIO_ACCOUNT_SID、TWILIO_AUTH_TOKEN、TWILIO_FROM_NUMBER 后即可启用批量发短信。"
            "无需改表结构或页面。"
        )

    def send(self, to, body):
        raise SmsNotConfigured(self.configuration_help())


class TwilioSmsProvider(SmsProvider):
    name = "twilio"

    def __init__(self, account_sid, auth_token, from_number, opener=None):
        self.account_sid = (account_sid or "").strip()
        self.auth_token = (auth_token or "").strip()
        self.from_number = (from_number or "").strip()
        self._opener = opener or urllib.request.urlopen

    def configured(self):
        return bool(self.account_sid and self.auth_token and self.from_number)

    def send(self, to, body):
        if not self.configured():
            raise SmsNotConfigured(self.configuration_help())
        url = (
            "https://api.twilio.com/2010-04-01/Accounts/"
            f"{urllib.parse.quote(self.account_sid)}/Messages.json"
        )
        payload = urllib.parse.urlencode(
            {"To": to, "From": self.from_number, "Body": body}
        ).encode("utf-8")
        request = urllib.request.Request(url, data=payload, method="POST")
        token = base64.b64encode(f"{self.account_sid}:{self.auth_token}".encode("utf-8")).decode("ascii")
        request.add_header("Authorization", f"Basic {token}")
        request.add_header("Content-Type", "application/x-www-form-urlencoded")
        try:
            with self._opener(request, timeout=30) as response:
                raw = response.read().decode("utf-8")
        except urllib.error.HTTPError as error:
            detail = error.read().decode("utf-8", errors="replace")[:300]
            raise RuntimeError(f"短信发送失败：HTTP {error.code} {detail}") from error
        except urllib.error.URLError as error:
            raise RuntimeError(f"短信发送失败：{error.reason}") from error
        try:
            data = json.loads(raw) if raw else {}
        except json.JSONDecodeError:
            data = {}
        return data.get("sid") or "sent"


def load_sms_provider(environ=None):
    env = environ if environ is not None else os.environ
    provider_name = (env.get("TALENT_SMS_PROVIDER") or "").strip().lower()
    sid = env.get("TWILIO_ACCOUNT_SID") or ""
    token = env.get("TWILIO_AUTH_TOKEN") or ""
    from_number = env.get("TWILIO_FROM_NUMBER") or env.get("TALENT_SMS_FROM") or ""
    if provider_name in {"", "twilio"} and sid and token and from_number:
        return TwilioSmsProvider(sid, token, from_number)
    if provider_name == "twilio":
        return TwilioSmsProvider(sid, token, from_number)
    return SmsProvider()
