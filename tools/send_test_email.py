"""发送测试邮件"""
import smtplib, sys, io, yaml
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
with open("config.yaml", "r", encoding="utf-8") as f:
    config = yaml.safe_load(f)

ec = config["email"]
msg = MIMEMultipart()
msg["From"] = ec["username"]
msg["To"] = ec["username"]
msg["Subject"] = "[TEST-5] Final Clean Test"
msg.attach(MIMEText(
    "Hi Wei.Cheng,\n\nAll ghost processes killed. This should produce exactly 1 notification.\n\nBest regards",
    "plain", "utf-8"
))

server = smtplib.SMTP_SSL("mail.thundersoft.com", 465, timeout=10)
server.login(ec["username"], ec["password"])
server.send_message(msg)
server.quit()
print("[OK] 测试邮件已发送")
