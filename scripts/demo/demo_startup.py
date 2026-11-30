#!/usr/bin/env python3
"""
FairSplit Demo Launcher
=======================
Run this via start_demo.bat before your presentation.

What it does automatically:
  1. Starts Ops + App EC2 instances
  2. Waits until both are running and SSM is online
  3. Updates Ops Security Group with your current IP
  4. Syncs App .env (ALLOWED_HOSTS, CORS, CSRF, FRONTEND_URL) with the new
     dynamic App Public IP + localhost:8080 and reloads backend if needed
  5. Ensures Nagios + Apache are active on Ops node
  6. Ensures Docker Compose stack is healthy on App node
  7. Fetches the Nagios admin password from the server
  8. Checks app health endpoint
  9. Starts SSM Port-Forward tunnels:
       - App    : http://localhost:8080/
       - Nagios : http://localhost:8081/nagios4/
 10. Opens browser tabs (App + Nagios Services)
 11. Prints all URLs and credentials in terminal
 12. ON EXIT (Ctrl+C or window close) -> tunnels killed + EC2 instances stopped
"""

import atexit
import json
import os
import signal
import socket
import ssl
import subprocess
import sys
import time
import urllib.request

import boto3
from botocore.exceptions import ClientError, EndpointConnectionError, SSLError as BotoSSLError
import urllib3

# ─── CONFIG ───────────────────────────────────────────────────────────────────
REGION            = "ap-south-1"
OPS_INSTANCE      = "i-06af045a00bfcd0d7"
APP_INSTANCE      = "i-093ca6d689980d38d"
OPS_SG_ID         = "sg-0940c096a8404eb99"
LOCAL_APP_PORT    = 80         # localhost tunnel -> App (matches OAuth http://localhost/auth/callback)
LOCAL_NAGIOS_PORT = 8081       # localhost tunnel -> Nagios
# ──────────────────────────────────────────────────────────────────────────────

# Global state (populated during startup, used by cleanup)
_ec2_client      = None
_ssm_client      = None
_ssl_verify      = True
_app_tunnel      = None
_nagios_tunnel   = None
_cleaned_up      = False
_session_active  = False

# ─── COLORS ───────────────────────────────────────────────────────────────────
RST  = "\033[0m"
BOLD = "\033[1m"
GRN  = "\033[92m"
YLW  = "\033[93m"
RED  = "\033[91m"
CYN  = "\033[96m"
BLU  = "\033[94m"


def banner():
    print(f"""{CYN}{BOLD}
 ╔══════════════════════════════════════════════════════════════╗
 ║        ⚖️   FairSplit — Presentation Demo Launcher           ║
 ║   EC2 Startup • Env Sync • Nagios • Tunnels • Auto-Shutdown  ║
 ╚══════════════════════════════════════════════════════════════╝
{RST}""")


def step(n, msg):
    print(f"\n{BLU}{BOLD}[{n}]{RST} {BOLD}{msg}{RST}")


def ok(msg):
    print(f"     {GRN}✔  {msg}{RST}")


def warn(msg):
    print(f"     {YLW}⚠  {msg}{RST}")


def info(msg):
    print(f"     {msg}")


# ─── CLEANUP (runs on ANY exit — Ctrl+C, window close, error) ─────────────────

def _stop_proc(proc, label):
    if proc is not None and proc.poll() is None:
        print(f"  {YLW}• Stopping {label}...{RST}")
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()
        print(f"  {GRN}✔  {label} stopped{RST}")


def _cleanup():
    global _app_tunnel, _nagios_tunnel, _ec2_client, _cleaned_up, _session_active
    if _cleaned_up:
        return
    _cleaned_up = True

    print(f"\n\n{YLW}{BOLD}╔══════════════════════════════════════════╗")
    print(f"║  🛑  Shutting down FairSplit demo...     ║")
    print(f"╚══════════════════════════════════════════╝{RST}\n")

    # 1. Kill SSM tunnels
    _stop_proc(_app_tunnel,    f"App SSM tunnel (localhost:{LOCAL_APP_PORT})")
    _stop_proc(_nagios_tunnel, f"Nagios SSM tunnel (localhost:{LOCAL_NAGIOS_PORT})")

    # 2. Stop EC2 instances
    if _ec2_client is not None and _session_active:
        print(f"  {YLW}• Stopping EC2 instances (Ops + App)...{RST}")
        try:
            _aws_retry(lambda: ec2().stop_instances(InstanceIds=[OPS_INSTANCE, APP_INSTANCE]))
            print(f"  {GRN}✔  EC2 stop-instances command sent{RST}")
            print(f"  {CYN}    Ops Node : {OPS_INSTANCE}{RST}")
            print(f"  {CYN}    App Node : {APP_INSTANCE}{RST}")
        except Exception as e:
            print(f"  {YLW}⚠  Could not stop instances: {e}{RST}")

    print(f"\n  {GRN}{BOLD}Demo environment cleaned up. Goodbye! 👋{RST}\n")


atexit.register(_cleanup)


def _signal_handler(sig, frame):
    sys.exit(0)


signal.signal(signal.SIGINT, _signal_handler)
try:
    signal.signal(signal.SIGBREAK, _signal_handler)   # Windows console close
except AttributeError:
    pass


# ─── AWS HELPERS ──────────────────────────────────────────────────────────────

def _enable_ssl_fallback():
    global _ec2_client, _ssm_client, _ssl_verify
    if _ssl_verify:
        _ssl_verify = False
        _ec2_client = None
        _ssm_client = None
        urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
        warn("SSL proxy/self-signed cert detected — switching AWS requests to SSL fallback mode")


def ec2():
    global _ec2_client
    if _ec2_client is None:
        _ec2_client = boto3.client("ec2", region_name=REGION, verify=_ssl_verify)
    return _ec2_client


def ssm():
    global _ssm_client
    if _ssm_client is None:
        _ssm_client = boto3.client("ssm", region_name=REGION, verify=_ssl_verify)
    return _ssm_client


def _aws_retry(fn, attempts=3, delay=2):
    last_err = None
    for i in range(attempts):
        try:
            return fn()
        except BotoSSLError as e:
            last_err = e
            _enable_ssl_fallback()
        except (EndpointConnectionError, ClientError) as e:
            last_err = e
            if "SSL" in str(e) or "CERTIFICATE_VERIFY_FAILED" in str(e):
                _enable_ssl_fallback()
            elif i < attempts - 1:
                time.sleep(delay * (i + 1))
            else:
                raise
    raise last_err


def get_instance_info(instance_id):
    res = _aws_retry(lambda: ec2().describe_instances(InstanceIds=[instance_id]))
    inst = res["Reservations"][0]["Instances"][0]
    return inst["State"]["Name"], inst.get("PublicIpAddress"), inst.get("PrivateIpAddress")


def start_instances():
    global _session_active
    step(1, "Checking EC2 instance states...")
    for inst_id, label in [(OPS_INSTANCE, "fairsplit-ops (Nagios/Ansible)"),
                           (APP_INSTANCE, "fairsplit-app (Docker/App)")]:
        state, pub, priv = get_instance_info(inst_id)
        if state == "running":
            ok(f"{label} → already RUNNING")
        elif state == "pending":
            info(f"{label} → already starting (state=pending)...")
        else:
            if state == "stopping":
                info(f"{label} → currently stopping, waiting for it to finish stopping...")
                deadline = time.time() + 180
                while state == "stopping" and time.time() < deadline:
                    print(f"\r     [stopping] waiting for {label} to stop... ", end="", flush=True)
                    time.sleep(5)
                    state, pub, priv = get_instance_info(inst_id)
                print()
            info(f"{label} → state={state}. Sending start command...")
            _aws_retry(lambda: ec2().start_instances(InstanceIds=[inst_id]))
            ok(f"Start command sent to {label}")
    _session_active = True


def wait_running(instance_id, label):
    deadline = time.time() + 240
    while time.time() < deadline:
        state, pub, _ = get_instance_info(instance_id)
        if state == "running" and pub:
            ok(f"{label} RUNNING — Public IP: {CYN}{pub}{RST}")
            return pub
        print(f"\r     [{state}] waiting for {label}... ", end="", flush=True)
        time.sleep(5)
    print()
    print(f"  {RED}✘  Timed out waiting for {label}{RST}")
    sys.exit(1)


def wait_ssm_online(instance_id, label):
    deadline = time.time() + 240
    while time.time() < deadline:
        try:
            res = _aws_retry(
                lambda: ssm().describe_instance_information(
                    Filters=[{"Key": "InstanceIds", "Values": [instance_id]}]
                ),
                attempts=2,
            )
            infos = res.get("InstanceInformationList", [])
            if infos and infos[0].get("PingStatus") == "Online":
                ok(f"SSM Agent online on {label}")
                return True
        except Exception:
            pass
        print(f"\r     waiting for SSM agent on {label}... ", end="", flush=True)
        time.sleep(5)
    print()
    warn(f"SSM Agent on {label} not yet online — continuing anyway")
    return False


def run_ssm_cmd(instance_id, command, timeout=120):
    try:
        resp = _aws_retry(
            lambda: ssm().send_command(
                InstanceIds=[instance_id],
                DocumentName="AWS-RunShellScript",
                Parameters={"commands": [command]},
                TimeoutSeconds=timeout,
            )
        )
    except Exception as e:
        warn(f"SSM send_command failed: {e}")
        return "", str(e), -1

    cmd_id = resp["Command"]["CommandId"]
    deadline = time.time() + timeout
    while time.time() < deadline:
        time.sleep(3)
        try:
            inv = _aws_retry(
                lambda: ssm().get_command_invocation(CommandId=cmd_id, InstanceId=instance_id)
            )
        except Exception:
            print(".", end="", flush=True)
            continue
        if inv["Status"] in ("Success", "Failed", "TimedOut", "Cancelled"):
            stdout = inv.get("StandardOutputContent", "").strip()
            stderr = inv.get("StandardErrorContent", "").strip()
            code   = inv.get("ResponseCode", -1)
            return stdout, stderr, code
        print(".", end="", flush=True)
    print()
    return "", "timeout", -1


def update_sg(my_ip):
    """Add current IP to Ops SG port 80 & 22, remove stale ones."""
    new_cidr = f"{my_ip}/32"
    try:
        sg_info = _aws_retry(lambda: ec2().describe_security_groups(GroupIds=[OPS_SG_ID]))["SecurityGroups"][0]
    except Exception as e:
        warn(f"Could not inspect Security Group: {e}")
        return
    for port in [80, 22]:
        existing = set()
        for perm in sg_info["IpPermissions"]:
            if perm.get("FromPort") == port:
                for r in perm.get("IpRanges", []):
                    existing.add(r["CidrIp"])
        if new_cidr in existing:
            ok(f"Your IP already allowed on port {port}")
            continue
        stale = existing - {new_cidr}
        if stale:
            try:
                _aws_retry(lambda: ec2().revoke_security_group_ingress(
                    GroupId=OPS_SG_ID,
                    IpPermissions=[{"IpProtocol": "tcp", "FromPort": port, "ToPort": port,
                                    "IpRanges": [{"CidrIp": c} for c in stale]}],
                ))
            except Exception:
                pass
        try:
            _aws_retry(lambda: ec2().authorize_security_group_ingress(
                GroupId=OPS_SG_ID,
                IpPermissions=[{"IpProtocol": "tcp", "FromPort": port, "ToPort": port,
                                "IpRanges": [{"CidrIp": new_cidr, "Description": "demo"}]}],
            ))
            ok(f"Security Group: port {port} opened for {my_ip}")
        except Exception as e:
            if "Duplicate" in str(e) or "already exists" in str(e):
                ok(f"Port {port} already open for your IP")
            else:
                warn(f"Could not update SG port {port}: {e}")


def sync_app_env_with_ip(app_ip):
    """
    Ensure App node .env allows the current dynamic Public IP and localhost:8080
    in ALLOWED_HOSTS, CSRF_TRUSTED_ORIGINS, CORS_ALLOWED_ORIGINS, and FRONTEND_URL.
    Recreates only the backend container if .env changed (DB stays untouched).
    """
    step(5, f"Syncing App .env with Public IP ({app_ip}) and localhost:{LOCAL_APP_PORT}...")
    py_sync = (
        "cd /opt/fairsplit/repo && python3 -c \""
        "p='.env'; raw=open(p).read(); lines=raw.splitlines(); out=[]; "
        f"ip='{app_ip}'; "
        "ah=f'{ip},172.31.14.13,localhost,127.0.0.1,backend'; "
        "orig=f'http://{ip},http://localhost,http://localhost:8080,http://127.0.0.1,http://127.0.0.1:8080,https://fair-split-5w3v.vercel.app,https://fairsplit-app-beta.vercel.app'; "
        "[out.append('ALLOWED_HOSTS='+ah) if l.startswith('ALLOWED_HOSTS=') else "
        "out.append('CSRF_TRUSTED_ORIGINS='+orig) if l.startswith('CSRF_TRUSTED_ORIGINS=') else "
        "out.append('CORS_ALLOWED_ORIGINS='+orig) if l.startswith('CORS_ALLOWED_ORIGINS=') else "
        "out.append('FRONTEND_URL=http://'+ip) if l.startswith('FRONTEND_URL=') else "
        "out.append(l) for l in lines]; "
        "new='\\n'.join(out)+'\\n'; "
        "changed=(new!=raw); "
        "open(p,'w').write(new) if changed else None; "
        "print('CHANGED' if changed else 'UNCHANGED')\""
    )
    stdout, stderr, code = run_ssm_cmd(APP_INSTANCE, py_sync, timeout=60)
    print()
    if "CHANGED" in stdout:
        info("IP changed — recreating backend container to apply updated .env...")
        _, _, rcode = run_ssm_cmd(
            APP_INSTANCE,
            "cd /opt/fairsplit/repo && docker compose up -d backend",
            timeout=120,
        )
        print()
        if rcode == 0:
            ok("Backend container updated with new Public IP & localhost origins")
        else:
            warn("Failed to recreate backend container")
    elif "UNCHANGED" in stdout:
        ok("App .env already up to date")
    else:
        warn(f"Could not verify .env sync: {stdout} {stderr}")


def get_my_ip():
    unverified_ctx = ssl._create_unverified_context()
    for url in ("https://checkip.amazonaws.com", "https://api.ipify.org"):
        for ctx in (None, unverified_ctx):
            try:
                with urllib.request.urlopen(url, timeout=5, context=ctx) as r:
                    ip = r.read().decode().strip()
                    if ip:
                        return ip
            except Exception:
                continue
    return None


def wait_http(url, keyword="healthy", timeout=120):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=5) as r:
                body = r.read().decode()
                if not keyword or keyword in body:
                    return True, body.strip()
        except Exception:
            pass
        print(".", end="", flush=True)
        time.sleep(5)
    print()
    return False, ""


def is_port_in_use(port):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        return s.connect_ex(("127.0.0.1", port)) == 0


def start_ssm_tunnel(instance_id, remote_port, local_port, label):
    if is_port_in_use(local_port):
        warn(f"Port {local_port} already in use on localhost — reusing existing listener for {label}")
        return None

    def _launch(no_verify_ssl=False):
        cmd = [
            "aws", "ssm", "start-session",
            "--target", instance_id,
            "--document-name", "AWS-StartPortForwardingSession",
            "--parameters", json.dumps({
                "portNumber":      [str(remote_port)],
                "localPortNumber": [str(local_port)],
            }),
            "--region", REGION,
        ]
        if no_verify_ssl:
            cmd.append("--no-verify-ssl")
        return subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    attempts = [not _ssl_verify] if not _ssl_verify else [False, True]
    for no_verify in attempts:
        proc = _launch(no_verify_ssl=no_verify)
        # Wait up to 8s for local port to begin listening
        for _ in range(16):
            time.sleep(0.5)
            if proc.poll() is not None:
                break
            if is_port_in_use(local_port):
                ok(f"{label} tunnel ACTIVE -> http://localhost:{local_port}/")
                return proc
        if proc.poll() is None:
            ok(f"{label} tunnel started (PID {proc.pid})")
            return proc
        warn(f"{label} SSM tunnel exited prematurely{' (retrying with SSL fallback)' if not no_verify else ''}.")
    return None


def open_browser(url):
    try:
        os.startfile(url)
    except Exception:
        pass


def print_summary(ops_ip, app_ip, nagios_pass):
    app_local    = "http://localhost/" if LOCAL_APP_PORT == 80 else f"http://localhost:{LOCAL_APP_PORT}/"
    app_direct   = f"http://{app_ip}/"
    nagios_local = f"http://localhost:{LOCAL_NAGIOS_PORT}/nagios4/"
    nagios_svc   = f"http://localhost:{LOCAL_NAGIOS_PORT}/nagios4/cgi-bin/status.cgi?host=all"
    nagios_dir   = f"http://{ops_ip}/nagios4/"

    print(f"""
{CYN}{BOLD}
╔═══════════════════════════════════════════════════════════════════╗
║                🚀  FAIRSPLIT DEMO — ALL SYSTEMS READY            ║
╚═══════════════════════════════════════════════════════════════════╝
{RST}
{BOLD}  INSTANCE IPs{RST}
  Ops Node (Nagios/Ansible)  :  {CYN}{ops_ip}{RST}
  App Node (Docker/App)      :  {CYN}{app_ip}{RST}

{BOLD}  APPLICATION URLs (Account Create & Sign-In Ready!){RST}
  🌐  Localhost URL (1-click) :  {GRN}{app_local}{RST}
  🌐  Public IP URL           :  {GRN}{app_direct}{RST}
  🔗  API Health Check        :  {GRN}{app_local}api/health/{RST}
  👤  Manager Username        :  {YLW}prakhar12{RST} (or any registered manager)
  💾  Data Persistence        :  {GRN}PostgreSQL volume persistent (data never erased){RST}

{BOLD}  NAGIOS MONITORING DASHBOARD{RST}
  📊  Main Dashboard (Sidebar):  {GRN}{nagios_local}{RST}
  📊  All 23 Services View    :  {GRN}{nagios_svc}{RST}
  📊  Direct Ops IP URL       :  {GRN}{nagios_dir}{RST}
  👤  Username                :  {YLW}nagiosadmin{RST}
  🔑  Password                :  {YLW}{nagios_pass}{RST}

{BOLD}  SELF-HEALING DEMO — Simulate a production outage{RST}
  {YLW}aws ssm send-command --instance-ids {APP_INSTANCE} --document-name AWS-RunShellScript --parameters "commands=[\\\"docker stop fairsplit_frontend\\\"]" --region {REGION}{RST}
  -> Nagios detects CRITICAL -> auto-remediates via Ansible -> returns to OK

{BOLD}  STOP DEMO{RST}
  Press  {RED}Ctrl+C{RST}  (or close this window) to stop tunnels & shut down EC2s.

{CYN}{'═' * 67}{RST}
""")


# ─── MAIN ─────────────────────────────────────────────────────────────────────

def main():
    global _app_tunnel, _nagios_tunnel
    banner()

    # 1. Start instances
    start_instances()

    # 2. Wait until running and get IPs
    step(2, "Waiting for instances to reach RUNNING state...")
    ops_ip = wait_running(OPS_INSTANCE, "Ops Node (fairsplit-ops)")
    app_ip = wait_running(APP_INSTANCE, "App Node (fairsplit-app)")

    # 3. Wait for SSM agents
    step(3, "Waiting for SSM Agents to come online...")
    wait_ssm_online(OPS_INSTANCE, "Ops Node")
    wait_ssm_online(APP_INSTANCE, "App Node")

    # 4. Update security group with current IP
    step(4, "Updating Ops Security Group with your current IP...")
    my_ip = get_my_ip()
    if my_ip:
        ok(f"Your public IP: {CYN}{my_ip}{RST}")
        update_sg(my_ip)
    else:
        warn("Could not detect your public IP. Tunnels will still work.")

    # 5. Sync App .env with new dynamic IP & localhost:8080
    sync_app_env_with_ip(app_ip)

    # 6. Ensure Nagios is running on Ops
    step(6, "Ensuring Nagios Core and Apache are running on Ops node...")
    stdout, _, _ = run_ssm_cmd(
        OPS_INSTANCE,
        "sudo systemctl is-active nagios4 && sudo systemctl is-active apache2 "
        "|| (sudo systemctl start nagios4 apache2 && echo restarted)"
    )
    print()
    if "inactive" not in stdout:
        ok("Nagios Core: active")
        ok("Apache2:     active")
    else:
        warn(f"Service status: {stdout}")

    # 7. Ensure Docker stack is running on App
    step(7, "Checking Docker Compose containers on App node...")
    stdout, _, _ = run_ssm_cmd(
        APP_INSTANCE,
        "cd /opt/fairsplit/repo && docker compose ps --format '{{.Name}}\t{{.Status}}'"
    )
    print()
    if stdout:
        for line in stdout.splitlines():
            if line.strip():
                ok(line.strip())

    # 7b. Ensure demo projects/tasks are present (idempotent — never erases existing data)
    step(8, "Verifying demo projects and tasks (preserves existing data)...")
    seed_out, seed_err, seed_code = run_ssm_cmd(
        APP_INSTANCE,
        "docker exec fairsplit_backend python manage.py seed_demo_data",
        timeout=60,
    )
    print()
    if seed_code == 0 and seed_out:
        ok(seed_out.splitlines()[-1])
    elif seed_err:
        warn(f"Seed check note: {seed_err}")

    # 8. Get Nagios password
    step(9, "Fetching Nagios admin password from Ops node...")
    nagios_pass, _, _ = run_ssm_cmd(OPS_INSTANCE, "sudo cat /etc/nagios4/.nagiosadmin_credential")
    print()
    if nagios_pass:
        ok(f"Password retrieved: {YLW}{nagios_pass}{RST}")
    else:
        nagios_pass = "(check /etc/nagios4/.nagiosadmin_credential on Ops node)"
        warn("Could not read password automatically")

    # 9. Check app health
    step(10, f"Checking app health at http://{app_ip}/api/health/ ...")
    healthy, body = wait_http(f"http://{app_ip}/api/health/", "healthy", timeout=30)
    print()
    if healthy:
        ok(f"App health: {GRN}{body}{RST}")
    else:
        warn("App health endpoint not responding yet — containers may still be starting up")

    # 10. Start BOTH SSM tunnels (App localhost:8080 & Nagios localhost:8081)
    step(11, "Starting SSM Port-Forward tunnels...")
    _app_tunnel    = start_ssm_tunnel(APP_INSTANCE, 80, LOCAL_APP_PORT,    "App")
    _nagios_tunnel = start_ssm_tunnel(OPS_INSTANCE, 80, LOCAL_NAGIOS_PORT, "Nagios")

    # 11. Print full summary
    print_summary(ops_ip, app_ip, nagios_pass)

    # 12. Open browser tabs automatically
    step(12, "Opening browser tabs...")
    time.sleep(1)
    if is_port_in_use(LOCAL_APP_PORT):
        open_browser("http://localhost/" if LOCAL_APP_PORT == 80 else f"http://localhost:{LOCAL_APP_PORT}/")
    else:
        open_browser(f"http://{app_ip}/")

    time.sleep(1)
    if is_port_in_use(LOCAL_NAGIOS_PORT):
        open_browser(f"http://localhost:{LOCAL_NAGIOS_PORT}/nagios4/cgi-bin/status.cgi?host=all")
    else:
        open_browser(f"http://{ops_ip}/nagios4/cgi-bin/status.cgi?host=all")

    ok("Browser tabs opened!")
    print(f"\n  {YLW}{BOLD}Demo is LIVE. Press Ctrl+C when done to stop tunnels and shut down instances.{RST}\n")

    # 13. Keep alive — monitor both tunnels
    try:
        while True:
            time.sleep(10)
            if _app_tunnel is not None and _app_tunnel.poll() is not None:
                warn("App SSM tunnel dropped. Restarting...")
                _app_tunnel = start_ssm_tunnel(APP_INSTANCE, 80, LOCAL_APP_PORT, "App")
            if _nagios_tunnel is not None and _nagios_tunnel.poll() is not None:
                warn("Nagios SSM tunnel dropped. Restarting...")
                _nagios_tunnel = start_ssm_tunnel(OPS_INSTANCE, 80, LOCAL_NAGIOS_PORT, "Nagios")
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
