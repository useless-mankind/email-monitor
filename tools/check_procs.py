import subprocess, json

cmd = (
    "Get-CimInstance Win32_Process -Filter \"name='python.exe'\" "
    "| Where-Object { $_.CommandLine -match 'main.py' -and $_.CommandLine -match 'email-monitor' } "
    "| Select-Object ProcessId, ParentProcessId, WorkingSetSize, ThreadCount, HandleCount "
    "| ConvertTo-Json"
)
r = subprocess.run(["powershell", "-NoProfile", "-Command", cmd], capture_output=True, text=True)
data = json.loads(r.stdout) if r.stdout.strip() else []
if isinstance(data, dict):
    data = [data]
for p in data:
    pid = p["ProcessId"]
    ppid = p["ParentProcessId"]
    mem = p["WorkingSetSize"] / 1024 / 1024
    threads = p["ThreadCount"]
    handles = p["HandleCount"]
    print(f"PID={pid} PPID={ppid} MEM={mem:.1f}MB THREADS={threads} HANDLES={handles}")
