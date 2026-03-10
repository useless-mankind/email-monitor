"""IMAP 邮件实时监控模块 - 使用集合对比法确保不重复处理"""

import imaplib
import logging
import time
import threading
from typing import Callable, Optional

logger = logging.getLogger(__name__)


class EmailMonitor:
    def __init__(self, config: dict):
        self.host = config["host"]
        self.port = config["port"]
        self.username = config["username"]
        self.password = config["password"]
        self.use_ssl = config.get("use_ssl", True)
        self.folder = config.get("folder", "INBOX")
        self.check_interval = config.get("check_interval", 30)
        self._conn: Optional[imaplib.IMAP4_SSL | imaplib.IMAP4] = None
        self._stop_event = threading.Event()
        self._known_uids: set[int] = set()
        self._idle_supported: Optional[bool] = None

    def connect(self) -> None:
        if self.use_ssl:
            self._conn = imaplib.IMAP4_SSL(self.host, self.port)
        else:
            self._conn = imaplib.IMAP4(self.host, self.port)
        self._conn.login(self.username, self.password)
        self._conn.select(self.folder)
        self._idle_supported = self._check_idle_support()
        logger.info("已连接到 %s，IDLE: %s", self.host, self._idle_supported)

    def _check_idle_support(self) -> bool:
        try:
            return b"IDLE" in self._conn.capabilities
        except Exception:
            return False

    def _get_all_uids(self) -> set[int]:
        """获取收件箱所有邮件的 UID 集合"""
        status, data = self._conn.uid("search", None, "ALL")
        if status != "OK" or not data or not data[0]:
            return set()
        result = set()
        for token in data[0].split():
            try:
                result.add(int(token))
            except (ValueError, TypeError):
                logger.warning("无法解析 UID token: %r", token)
        return result

    def _fetch_email_raw(self, uid: int) -> Optional[bytes]:
        """根据 UID 获取邮件原始内容"""
        status, data = self._conn.uid("fetch", str(uid), "(RFC822)")
        if status != "OK" or not data or data[0] is None:
            return None
        if isinstance(data[0], tuple) and len(data[0]) >= 2:
            return data[0][1]
        return None

    def watch(self, callback: Callable[[bytes], None]) -> None:
        """开始监控邮件（集合对比法）"""
        self.connect()

        self._known_uids = self._get_all_uids()
        logger.info("初始化完成，已知 UID 数量: %d, 最大 UID: %s",
                     len(self._known_uids),
                     max(self._known_uids) if self._known_uids else "N/A")

        while not self._stop_event.is_set():
            try:
                self._stop_event.wait(timeout=self.check_interval)
                if self._stop_event.is_set():
                    break

                self._conn.noop()
                current_uids = self._get_all_uids()
                new_uids = current_uids - self._known_uids

                if new_uids:
                    logger.info("发现 %d 封新邮件, UIDs: %s", len(new_uids), sorted(new_uids))

                for uid in sorted(new_uids):
                    self._known_uids.add(uid)
                    raw = self._fetch_email_raw(uid)
                    if raw:
                        logger.info("处理邮件 UID: %d", uid)
                        try:
                            callback(raw)
                        except Exception as e:
                            logger.error("处理邮件 UID %d 出错: %s", uid, e)
                    else:
                        logger.warning("无法获取 UID %d 的内容", uid)

                self._known_uids = current_uids | self._known_uids

            except (imaplib.IMAP4.abort, imaplib.IMAP4.error, OSError) as e:
                logger.warning("连接断开: %s, 尝试重连...", e)
                self._reconnect()
            except Exception as e:
                logger.error("监控异常: %s", e, exc_info=True)
                if not self._stop_event.is_set():
                    time.sleep(5)

    def _reconnect(self) -> None:
        delay = 5
        max_delay = 120
        while not self._stop_event.is_set():
            try:
                logger.info("尝试重连 (%ds后)...", delay)
                self._stop_event.wait(timeout=delay)
                if self._stop_event.is_set():
                    return
                self.connect()
                logger.info("重连成功, 保留 %d 个已知 UID", len(self._known_uids))
                return
            except Exception as e:
                logger.error("重连失败: %s", e)
                delay = min(delay * 2, max_delay)

    def stop(self) -> None:
        self._stop_event.set()
        try:
            if self._conn:
                self._conn.logout()
        except Exception:
            pass
        logger.info("监控已停止")
