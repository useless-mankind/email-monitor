"""飞书消息发送模块 - 支持应用 API 和队列文件双模式"""

import json
import logging
import os
import time
from datetime import datetime
from pathlib import Path
from typing import Optional

import httpx

logger = logging.getLogger(__name__)

FEISHU_BASE = "https://open.feishu.cn/open-apis"
QUEUE_FILE = Path(__file__).parent / "pending_emails.json"


class FeishuSender:
    def __init__(self, config: dict):
        self.app_id = config.get("app_id", "")
        self.app_secret = config.get("app_secret", "")
        self.receive_id = config.get("receive_id", "")
        self.receive_id_type = config.get("receive_id_type", "email")
        self._token: Optional[str] = None
        self._token_expires: float = 0
        self.api_mode = bool(self.app_id and self.app_secret)

        if self.api_mode:
            logger.info("飞书发送模式: API 直接发送")
        else:
            logger.info("飞书发送模式: 队列文件 (pending_emails.json)")

    def _get_tenant_token(self) -> str:
        if self._token and time.time() < self._token_expires:
            return self._token

        with httpx.Client(timeout=10) as client:
            resp = client.post(
                f"{FEISHU_BASE}/auth/v3/tenant_access_token/internal",
                json={"app_id": self.app_id, "app_secret": self.app_secret},
            )
            resp.raise_for_status()
            data = resp.json()

        if data.get("code") != 0:
            raise RuntimeError(f"获取飞书 Token 失败: {data.get('msg')}")

        self._token = data["tenant_access_token"]
        self._token_expires = time.time() + data.get("expire", 7200) - 300
        logger.info("飞书 tenant_access_token 已刷新")
        return self._token

    def _send_via_api(self, msg_type: str, content: dict) -> bool:
        token = self._get_tenant_token()
        with httpx.Client(timeout=15) as client:
            resp = client.post(
                f"{FEISHU_BASE}/im/v1/messages",
                params={"receive_id_type": self.receive_id_type},
                headers={
                    "Authorization": f"Bearer {token}",
                    "Content-Type": "application/json; charset=utf-8",
                },
                json={
                    "receive_id": self.receive_id,
                    "msg_type": msg_type,
                    "content": json.dumps(content, ensure_ascii=False),
                },
            )
            data = resp.json()

        if data.get("code") != 0:
            logger.error("飞书发送失败: code=%s msg=%s", data.get("code"), data.get("msg"))
            return False

        logger.info("飞书消息发送成功 (API)")
        return True

    def _save_to_queue(self, email_data: dict) -> bool:
        """保存到队列文件，供后续 MCP 发送"""
        queue = []
        if QUEUE_FILE.exists():
            with open(QUEUE_FILE, "r", encoding="utf-8") as f:
                queue = json.load(f)

        email_data["queued_at"] = datetime.now().isoformat()
        email_data["sent"] = False
        queue.append(email_data)

        with open(QUEUE_FILE, "w", encoding="utf-8") as f:
            json.dump(queue, f, ensure_ascii=False, indent=2)

        logger.info("邮件已加入发送队列 (共 %d 条待发送)", sum(1 for e in queue if not e["sent"]))
        return True

    def send_email_notification(self, email_summary: str, body: str,
                                translated: Optional[str] = None,
                                subject: str = "",
                                raw_data: Optional[dict] = None) -> bool:
        """发送邮件通知"""
        if self.api_mode:
            return self._send_rich_text_api(email_summary, body, translated, subject)
        else:
            data = raw_data or {}
            data.update({
                "summary": email_summary,
                "body": body[:3000],
                "translated": translated,
                "subject": subject,
            })
            return self._save_to_queue(data)

    def _send_rich_text_api(self, email_summary: str, body: str,
                            translated: Optional[str], subject: str) -> bool:
        paragraphs = []
        for line in email_summary.split("\n"):
            paragraphs.append([{"tag": "text", "text": line + "\n"}])

        paragraphs.append([{"tag": "text", "text": "\n━━━ 邮件正文 ━━━\n"}])
        for chunk in _split_text(body[:3000], 500):
            paragraphs.append([{"tag": "text", "text": chunk}])

        if translated:
            paragraphs.append([{"tag": "text", "text": "\n\n━━━ 中文翻译 ━━━\n"}])
            for chunk in _split_text(translated[:3000], 500):
                paragraphs.append([{"tag": "text", "text": chunk}])

        title = f"📮 {subject[:50]}" if subject else "📮 邮件提醒"
        content = {"zh_cn": {"title": title, "content": paragraphs}}
        return self._send_via_api("post", content)

    def test_connection(self) -> bool:
        if not self.api_mode:
            logger.info("非 API 模式，跳过连接测试（邮件将保存到队列文件）")
            return True
        try:
            self._get_tenant_token()
            logger.info("飞书连接测试成功")
            return True
        except Exception as e:
            logger.error("飞书连接测试失败: %s", e)
            return False


def _split_text(text: str, max_len: int) -> list[str]:
    chunks = []
    while text:
        if len(text) <= max_len:
            chunks.append(text)
            break
        split_pos = text.rfind("\n", 0, max_len)
        if split_pos == -1:
            split_pos = max_len
        chunks.append(text[:split_pos])
        text = text[split_pos:].lstrip("\n")
    return chunks
