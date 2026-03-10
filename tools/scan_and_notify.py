"""一次性扫描邮件并输出匹配结果（优化版：先扫描头，再下载全文）"""
import json
import sys
import io
import yaml
from email.header import decode_header
from email_parser import parse_email, KeywordFilter
from translator import DeepSeekTranslator
import imaplib

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
sys.stdout.reconfigure(line_buffering=True)

with open("config.yaml", "r", encoding="utf-8") as f:
    config = yaml.safe_load(f)

email_cfg = config["email"]
filter_cfg = config["filter"]
trans_cfg = config.get("translation", {})

keywords = [kw.lower() for kw in filter_cfg["keywords"]]
translator = DeepSeekTranslator(trans_cfg)

# 连接邮箱
if email_cfg["use_ssl"]:
    conn = imaplib.IMAP4_SSL(email_cfg["host"], email_cfg["port"])
else:
    conn = imaplib.IMAP4(email_cfg["host"], email_cfg["port"])
conn.login(email_cfg["username"], email_cfg["password"])
conn.select(email_cfg["folder"])

SCAN_COUNT = 200

status, data = conn.search(None, "ALL")
all_uids = data[0].split()
recent_uids = all_uids[-SCAN_COUNT:] if len(all_uids) >= SCAN_COUNT else all_uids

print(f"扫描最近 {len(recent_uids)} 封邮件头，关键字: {keywords}")
print("=" * 60)


def decode_header_str(raw):
    if not raw:
        return ""
    parts = decode_header(raw)
    result = []
    for part, charset in parts:
        if isinstance(part, bytes):
            result.append(part.decode(charset or "utf-8", errors="replace"))
        else:
            result.append(str(part))
    return "".join(result)


# 第一遍：快速扫描邮件头
candidate_uids = []
for i, uid in enumerate(reversed(recent_uids)):
    if (i + 1) % 50 == 0:
        print(f"  进度: {i+1}/{len(recent_uids)}")
    status, msg_data = conn.fetch(uid, "(BODY[HEADER.FIELDS (SUBJECT FROM TO CC)])")
    if status != "OK":
        continue
    header_raw = msg_data[0][1].decode("utf-8", errors="replace")
    header_lower = header_raw.lower()

    subject = ""
    from_addr = ""
    for line in header_raw.splitlines():
        if line.lower().startswith("subject:"):
            subject = decode_header_str(line[8:].strip())
        elif line.lower().startswith("from:"):
            from_addr = decode_header_str(line[5:].strip())

    searchable = f"{subject} {from_addr} {header_lower}".lower()

    if any(kw in searchable for kw in keywords):
        candidate_uids.append((uid, subject, from_addr))
        print(f"  [HEADER MATCH] {subject[:80]} | {from_addr[:40]}")

print(f"\n头部扫描完成: 共 {len(recent_uids)} 封，候选 {len(candidate_uids)} 封")

# 第二遍：只下载匹配邮件的全文
matched = []
for uid, subj, sender in candidate_uids:
    print(f"\n下载全文: {subj[:60]}...")
    status, msg_data = conn.fetch(uid, "(RFC822)")
    if status != "OK":
        continue
    raw = msg_data[0][1]
    parsed = parse_email(raw)

    translated = None
    if translator.enabled:
        translated = translator.translate(parsed.body)

    entry = {
        "uid": uid.decode(),
        "subject": parsed.subject,
        "sender": f"{parsed.sender_name} <{parsed.sender}>",
        "to": parsed.to,
        "date": parsed.date.strftime("%Y-%m-%d %H:%M:%S") if parsed.date else "unknown",
        "body": parsed.body[:3000],
        "translated": translated,
        "summary": parsed.summary(),
        "attachments": parsed.attachments,
    }
    matched.append(entry)
    print(f"  Subject: {entry['subject']}")
    print(f"  From:    {entry['sender']}")
    print(f"  Date:    {entry['date']}")
    if translated:
        print(f"  [翻译完成]")

conn.logout()

print(f"\n{'=' * 60}")
print(f"最终匹配: {len(matched)} 封邮件")

output_path = "matched_emails.json"
with open(output_path, "w", encoding="utf-8") as f:
    json.dump(matched, f, ensure_ascii=False, indent=2)
print(f"结果已保存: {output_path}")
