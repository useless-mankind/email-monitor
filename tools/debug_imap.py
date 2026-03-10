"""诊断 IMAP UID 行为"""
import io, sys, yaml, imaplib

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

with open("config.yaml", "r", encoding="utf-8") as f:
    config = yaml.safe_load(f)["email"]

conn = imaplib.IMAP4_SSL(config["host"], config["port"])
conn.login(config["username"], config["password"])

print("=== CAPABILITIES ===")
print(conn.capabilities)

status, data = conn.select("INBOX")
print(f"\n=== SELECT INBOX ===")
print(f"status={status}, data={data}")

print(f"\n=== UID SEARCH ALL (raw) ===")
status, data = conn.uid("search", None, "ALL")
print(f"status={status}")
print(f"data type: {type(data)}, len: {len(data)}")
print(f"data[0] type: {type(data[0])}, len: {len(data[0])}")
if data[0]:
    uids = data[0].split()
    print(f"Total UIDs: {len(uids)}")
    print(f"First 5 UIDs: {uids[:5]}")
    print(f"Last 5 UIDs: {uids[-5:]}")
    last_uid = int(uids[-1])
    print(f"Last UID (int): {last_uid}")

    print(f"\n=== UID SEARCH UID {last_uid}:{last_uid} ===")
    s2, d2 = conn.uid("search", None, f"UID {last_uid}:{last_uid}")
    print(f"status={s2}, data={d2}")

    print(f"\n=== UID FETCH {last_uid} (ENVELOPE) ===")
    s3, d3 = conn.uid("fetch", str(last_uid), "(UID FLAGS ENVELOPE)")
    print(f"status={s3}")
    for item in d3:
        if item:
            print(f"  {item}")

    next_uid = last_uid + 1
    print(f"\n=== UID SEARCH UID {next_uid}:* ===")
    s4, d4 = conn.uid("search", None, f"UID {next_uid}:*")
    print(f"status={s4}, data={d4}")

conn.logout()
print("\nDone.")
