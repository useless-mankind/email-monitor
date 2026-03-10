"""邮件解析模块 - 解析 MIME 邮件为结构化数据"""

import email
import logging
import re
from dataclasses import dataclass, field
from email.header import decode_header
from email.utils import parseaddr, parsedate_to_datetime
from datetime import datetime
from typing import Optional
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)


@dataclass
class ParsedEmail:
    message_id: str = ""
    subject: str = ""
    sender: str = ""
    sender_name: str = ""
    to: str = ""
    cc: str = ""
    date: Optional[datetime] = None
    body_text: str = ""
    body_html: str = ""
    attachments: list[str] = field(default_factory=list)

    @property
    def body(self) -> str:
        return self.body_text or self._html_to_text(self.body_html)

    @staticmethod
    def _html_to_text(html: str) -> str:
        if not html:
            return ""
        soup = BeautifulSoup(html, "html.parser")
        for br in soup.find_all("br"):
            br.replace_with("\n")
        for p in soup.find_all("p"):
            p.insert_after("\n")
        return soup.get_text(separator="", strip=False).strip()

    @property
    def all_recipients(self) -> str:
        return f"{self.to} {self.cc}".lower()

    def summary(self) -> str:
        lines = [
            f"📧 主题: {self.subject}",
            f"👤 发件人: {self.sender_name} <{self.sender}>",
            f"📬 收件人: {self.to}",
            f"🕐 时间: {self.date.strftime('%Y-%m-%d %H:%M:%S') if self.date else '未知'}",
        ]
        if self.attachments:
            lines.append(f"📎 附件: {', '.join(self.attachments)}")
        return "\n".join(lines)


def _decode_str(raw) -> str:
    if raw is None:
        return ""
    decoded_parts = decode_header(str(raw))
    result = []
    for part, charset in decoded_parts:
        if isinstance(part, bytes):
            result.append(part.decode(charset or "utf-8", errors="replace"))
        else:
            result.append(str(part))
    return "".join(result)


def parse_email(raw_bytes: bytes) -> ParsedEmail:
    msg = email.message_from_bytes(raw_bytes)
    parsed = ParsedEmail()

    parsed.message_id = msg.get("Message-ID", "").strip()
    parsed.subject = _decode_str(msg.get("Subject", ""))
    name, addr = parseaddr(msg.get("From", ""))
    parsed.sender_name = _decode_str(name)
    parsed.sender = addr
    parsed.to = _decode_str(msg.get("To", ""))
    parsed.cc = _decode_str(msg.get("Cc", ""))

    try:
        parsed.date = parsedate_to_datetime(msg.get("Date", ""))
    except Exception:
        parsed.date = None

    if msg.is_multipart():
        for part in msg.walk():
            content_type = part.get_content_type()
            disposition = str(part.get("Content-Disposition", ""))

            if "attachment" in disposition:
                filename = part.get_filename()
                if filename:
                    parsed.attachments.append(_decode_str(filename))
                continue

            if content_type == "text/plain" and not parsed.body_text:
                payload = part.get_payload(decode=True)
                charset = part.get_content_charset() or "utf-8"
                parsed.body_text = payload.decode(charset, errors="replace")
            elif content_type == "text/html" and not parsed.body_html:
                payload = part.get_payload(decode=True)
                charset = part.get_content_charset() or "utf-8"
                parsed.body_html = payload.decode(charset, errors="replace")
    else:
        content_type = msg.get_content_type()
        payload = msg.get_payload(decode=True)
        charset = msg.get_content_charset() or "utf-8"
        text = payload.decode(charset, errors="replace") if payload else ""
        if content_type == "text/html":
            parsed.body_html = text
        else:
            parsed.body_text = text

    logger.debug("解析邮件: %s (from: %s)", parsed.subject, parsed.sender)
    return parsed


class EmailFilter:
    """邮件过滤器 - 先过滤垃圾/群发，再用关键字匹配"""

    def __init__(self, config: dict, my_email: str = ""):
        filter_cfg = config.get("filter", {})
        self.keywords = list(dict.fromkeys(kw.lower() for kw in filter_cfg.get("keywords", [])))
        self.match_mode = filter_cfg.get("match_mode", "any")
        self.search_fields = filter_cfg.get("search_fields", ["subject", "body", "sender"])
        self.my_email = my_email.lower()
        self.body_scan_lines = filter_cfg.get("body_scan_lines", 0)

        self.direct_only = filter_cfg.get("direct_only", False)
        self.sender_blacklist = [s.lower() for s in filter_cfg.get("sender_blacklist", [])]
        self.subject_blacklist = [s.lower() for s in filter_cfg.get("subject_blacklist", [])]
        self.max_recipients = filter_cfg.get("max_recipients", 0)

    def _get_body_text(self, email_data: ParsedEmail) -> str:
        """获取用于关键字搜索的正文文本"""
        body = email_data.body
        if self.body_scan_lines > 0:
            lines = body.splitlines()
            body = "\n".join(lines[:self.body_scan_lines])
        return body

    def matches(self, email_data: ParsedEmail) -> tuple[bool, str]:
        """两阶段过滤：1.排除垃圾/群发 → 2.关键字匹配"""

        # === 阶段1：排除规则（不匹配的直接跳过）===

        sender_lower = email_data.sender.lower()
        for bl in self.sender_blacklist:
            if bl in sender_lower:
                return False, f"发件人黑名单: {bl}"

        subject_lower = email_data.subject.lower()
        for bl in self.subject_blacklist:
            if bl in subject_lower:
                return False, f"主题黑名单: {bl}"

        if self.direct_only and self.my_email:
            if self.my_email not in email_data.to.lower():
                return False, "非直发邮件"

        if self.max_recipients > 0:
            count = email_data.all_recipients.count("@")
            if count > self.max_recipients:
                return False, f"群发({count}人)"

        # === 阶段2：关键字匹配（通过阶段1后才检查）===

        if not self.keywords:
            return True, "无关键字，直接通过"

        searchable = ""
        if "subject" in self.search_fields:
            searchable += " " + email_data.subject
        if "body" in self.search_fields:
            searchable += " " + self._get_body_text(email_data)
        if "sender" in self.search_fields:
            searchable += " " + email_data.sender + " " + email_data.sender_name
        searchable = searchable.lower()

        if self.match_mode == "all":
            if all(kw in searchable for kw in self.keywords):
                return True, "匹配所有关键字"
            return False, "未匹配所有关键字"
        else:
            matched = [kw for kw in self.keywords if kw in searchable]
            if matched:
                return True, f"匹配关键字: {matched}"
            return False, "未匹配任何关键字"

    def update_keywords(self, keywords: list[str]) -> None:
        self.keywords = list(dict.fromkeys(kw.lower() for kw in keywords))
        logger.info("关键字已更新: %s", self.keywords)
