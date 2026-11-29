#!/usr/bin/env python3
"""
FairSplit Demo Launcher
=======================
Run this via start_demo.bat before your presentation.

What it does automatically:
  1. Starts Ops + App EC2 instances
  2. Waits until both are running and SSM is online
  3. Updates Security Group with your current IP
  4. Ensures Nagios + Apache are active on Ops node
  5. Ensures Docker Compose stack is healthy on App node
  6. Fetches the Nagios admin password from the server
  7. Checks app health endpoint
  8. Starts SSM Port-Forward tunnel → http://localhost:8081/nagios4/
  9. Opens browser tabs (App + Nagios)
 10. Prints all URLs and credentials in terminal
 11. ON EXIT (Ctrl+C or window close) → SSM tunnel killed + EC2 instances stopped
"""

import atexit
import json
import os
import signal
import subprocess
import sys
import time
import urllib.request

import boto3

# ─── CONFIG ───────────────────────────────────────────────────────────────────
REGION            = "ap-south-1"
OPS_INSTANCE      = "i-06af045a00bfcd0d7"
APP_INSTANCE      = "i-093ca6d689980d38d"
OPS_SG_ID         = "sg-0940c096a8404eb99"
LOCAL_NAGIOS_PORT = 8081       # localhost tunnel → Nagios
# ──────────────────────────────────────────────────────────────────────────────

# Global state (populated during startup, used by cleanup)
_ec2_client    = None
_tunnel_proc   = None
_instances_started_by_us = False   # only stop if WE started them

# ─── COLORS ───────────────────────────────────────────────────────────────────
RST  = "\033[0m"
BOLD = "\033[1m"
GRN  = "\033[92m"
YLW  = "\033[93m"
RED  = "\033[91m"
CYN  = "\033[96m"
BLU  = "\033[94m"
MAG  = "\033[95m"


def banner():
    print(f"""{CYN}{BOLD}
 ╔══════════════════════════════════════════════════════════════╗
 ║        ⚖️   FairSplit — Presentation Demo Launcher           ║
 ║   EC2 Startup • Nagios • SSM Tunnel • Browser • Auto-Stop   ║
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


def hr():
    print(f"     {CYN}{'─' * 62}{RST}")


# ─── CLEANUP (runs on ANY exit — Ctrl+C, window close, error) ─────────────────

def _cleanup():
    global _tunnel_proc, _ec2_client, _instances_started_by_us
    print(f"\n\n{YLW}{BOLD}╔══════════════════════════════════════════╗")
    print(f"║  🛑  Shutting down FairSplit demo...     ║")
    print(f"╚══════════════════════════════════════════╝{RST}\n")

    # 1. Kill SSM tunnel
    if _tunnel_proc is not None and _tunnel_proc.poll() is None:
        print(f"  {YLW}• Stopping SSM port-forward tunnel...{RST}")
        _tunnel_proc.terminate()
        try:
            _tunnel_proc.wait(timeout=5)
        except Exception:
            _tunnel_proc.kill()
        print(f"  {GRN}✔  SSM tunnel stopped{RST}")

    # 2. Stop EC2 instances
    if _ec2_client is not None and _instances_started_by_us:
        print(f"  {YLW}• Stopping EC2 instances (Ops + App)...{RST}")
        try:
            _ec2_client.stop_instances(InstanceIds=[OPS_INSTANCE, APP_INSTANCE])
            print(f"  {GRN}✔  EC2 stop-instances command sent{RST}")
            print(f"  {CYN}    Ops Node : {OPS_INSTANCE}{RST}")
            print(f"  {CYN}    App Node : {APP_INSTANCE}{RST}")
        except Exception as e:
            print(f"  {YLW}⚠  Could not stop instances: {e}{RST}")
    elif _ec2_client is not None and not _instances_started_by_us:
        print(f"  {YLW}• Instances were already running before demo — NOT stopping them.{RST}")

    print(f"\n  {GRN}{BOLD}Demo environment cleaned up. Goodbye! 👋{RST}\n")


atexit.register(_cleanup)


def _signal_handler(sig, frame):
    # Triggers atexit automatically via sys.exit
    sys.exit(0)


signal.signal(signal.SIGINT, _signal_handler)
try:
    signal.signal(signal.SIGBREAK, _signal_handler)   # Windows: console window close
except AttributeError:
    pass


# ─── AWS HELPERS ──────────────────────────────────────────────────────────────

def ec2():
    global _ec2_client
    if _ec2_client is None:
        _ec2_client = boto3.client("ec2", region_name=REGION)
    return _ec2_client


def ssm():
    return boto3.client("ssm", region_name=REGION)


def get_instance_info(instance_id):
    res = ec2().describe_instances(InstanceIds=[instance_id])
    inst = res["Reservations"][0]["Instances"][0]
    return inst["State"]["Name"], inst.get("PublicIpAddress"), inst.get("PrivateIpAddress")


def start_instances():
    global _instances_started_by_us
    step(1, "Checking EC2 instance states...")
    all_already_running = True
    for inst_id, label in [(OPS_INSTANCE, "fairsplit-ops (Nagios/Ansible)"),
                           (APP_INSTANCE,  "fairsplit-app (Docker/App)")]:
        state, pub, priv = get_instance_info(inst_id)
        if state == "running":
            ok(f"{label} → already RUNNING")
        else:
            all_already_running = False
            info(f"{label} → state={state}. Sending start command...")
            ec2().start_instances(InstanceIds=[inst_id])
            ok(f"Start command sent to {label}")

    if not all_already_running:
        _instances_started_by_us = True
    else:
        # Still mark as started-by-us so we stop them on exit
        # (they were running but we are managing this session)
        _instances_started_by_us = True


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
    s = ssm()
    while time.time() < deadline:
        try:
            res = s.describe_instance_information(
                Filters=[{"Key": "InstanceIds", "Values": [instance_id]}]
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


def run_ssm_cmd(instance_id, command, timeout=90):
    s = ssm()
    resp = s.send_command(
        InstanceIds=[instance_id],
        DocumentName="AWS-RunShellScript",
        Parameters={"commands": [command]},
        TimeoutSeconds=timeout,
    )
    cmd_id = resp["Command"]["CommandId"]
    deadline = time.time() + timeout
    while time.time() < deadline:
        time.sleep(3)
        inv = s.get_command_invocation(CommandId=cmd_id, InstanceId=instance_id)
        if inv["Status"] in ("Success", "Failed", "TimedOut", "Cancelled"):
            stdout = inv.get("StandardOutputContent", "").strip()
            code   = inv.get("ResponseCode", -1)
            return stdout, code
        print(".", end="", flush=True)
    print()
    return "", -1


def update_sg(my_ip):
    """Add current IP to Ops SG port 80 & 22, remove stale ones."""
    new_cidr = f"{my_ip}/32"
    sg_info = ec2().describe_security_groups(GroupIds=[OPS_SG_ID])["SecurityGroups"][0]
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
                ec2().revoke_security_group_ingress(
                    GroupId=OPS_SG_ID,
                    IpPermissions=[{"IpProtocol": "tcp", "FromPort": port, "ToPort": port,
                                    "IpRanges": [{"CidrIp": c} for c in stale]}],
                )
            except Exception:
                pass
        try:
            ec2().authorize_security_group_ingress(
                GroupId=OPS_SG_ID,
                IpPermissions=[{"IpProtocol": "tcp", "FromPort": port, "ToPort": port,
                                "IpRanges": [{"CidrIp": new_cidr, "Description": "demo"}]}],
            )
            ok(f"Security Group: port {port} opened for {my_ip}")
        except Exception as e:
            if "Duplicate" in str(e) or "already exists" in str(e):
                ok(f"Port {port} already open for your IP")
            else:
                warn(f"Could not update SG port {port}: {e}")


def get_my_ip():
    try:
        with urllib.request.urlopen("https://checkip.amazonaws.com", timeout=5) as r:
            return r.read().decode().strip()
    except Exception:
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


def start_tunnel(ops_ip):
    global _tunnel_proc
    step(7, f"Starting SSM Port-Forward tunnel  →  localhost:{LOCAL_NAGIOS_PORT}/nagios4/")
    _tunnel_proc = subprocess.Popen(
        [
            "aws", "ssm", "start-session",
            "--target", OPS_INSTANCE,
            "--document-name", "AWS-StartPortForwardingSession",
            "--parameters", json.dumps({
                "portNumber":      ["80"],
                "localPortNumber": [str(LOCAL_NAGIOS_PORT)],
            }),
            "--region", REGION,
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    time.sleep(5)
    if _tunnel_proc.poll() is None:
        ok(f"SSM tunnel ACTIVE (PID {_tunnel_proc.pid})")
        ok(f"Nagios URL: {CYN}http://localhost:{LOCAL_NAGIOS_PORT}/nagios4/{RST}")
    else:
        warn("SSM tunnel process exited. Direct IP URL will be used instead.")
        _tunnel_proc = None


def open_browser(url):
    try:
        os.startfile(url)
    except Exception:
        pass


def print_summary(ops_ip, app_ip, nagios_pass):
    nagios_tunnel = f"http://localhost:{LOCAL_NAGIOS_PORT}/nagios4/"
    nagios_direct = f"http://{ops_ip}/nagios4/"
    app_url        = f"http://{app_ip}/"
    health_url     = f"http://{app_ip}/api/health/"

    print(f"""
{CYN}{BOLD}
╔═══════════════════════════════════════════════════════════════════╗
║                🚀  FAIRSPLIT DEMO — ALL SYSTEMS READY            ║
╚═══════════════════════════════════════════════════════════════════╝
{RST}
{BOLD}  INSTANCE IPs{RST}
  Ops Node (Nagios/Ansible)  :  {CYN}{ops_ip}{RST}
  App Node (Docker/App)      :  {CYN}{app_ip}{RST}

{BOLD}  APPLICATION{RST}
  🌐  Frontend SPA            :  {GRN}{app_url}{RST}
  🔗  API Health Check        :  {GRN}{health_url}{RST}

{BOLD}  NAGIOS MONITORING DASHBOARD{RST}
  📊  Tunnel URL (always works):  {GRN}{nagios_tunnel}{RST}
  📊  Direct URL               :  {GRN}{nagios_direct}{RST}
  👤  Username                 :  {YLW}nagiosadmin{RST}
  🔑  Password                 :  {YLW}{nagios_pass}{RST}

{BOLD}  USEFUL NAGIOS PAGES{RST}
  All Services     :  {nagios_tunnel}cgi-bin/status.cgi?host=all
  Tactical View    :  {nagios_tunnel}cgi-bin/tac.cgi
  Host Detail      :  {nagios_tunnel}cgi-bin/status.cgi?hostgroup=all&style=hostdetail

{BOLD}  SELF-HEALING DEMO — Simulate a production outage{RST}
  {YLW}aws ssm send-command --instance-ids {APP_INSTANCE} --document-name AWS-RunShellScript --parameters "commands=[\"docker stop fairsplit_frontend\"]" --region {REGION}{RST}
  → Watch Nagios detect CRITICAL → auto-remediate via Ansible → return to OK

{BOLD}  STOP DEMO{RST}
  Press  {RED}Ctrl+C{RST}  to stop the tunnel and shut down both EC2 instances.

{CYN}{'═' * 67}{RST}
""")


# ─── MAIN ─────────────────────────────────────────────────────────────────────

def main():
    banner()

    # 1. Start instances
    start_instances()

    # 2. Wait until running and get IPs
    step(2, "Waiting for instances to reach RUNNING state...")
    ops_ip = wait_running(OPS_INSTANCE, "Ops Node (fairsplit-ops)")
    app_ip = wait_running(APP_INSTANCE,  "App Node (fairsplit-app)")

    # 3. Wait for SSM agents
    step(3, "Waiting for SSM Agents to come online...")
    wait_ssm_online(OPS_INSTANCE, "Ops Node")
    wait_ssm_online(APP_INSTANCE,  "App Node")

    # 4. Update security group with current IP
    step(4, "Updating Security Group with your current IP...")
    my_ip = get_my_ip()
    if my_ip:
        ok(f"Your public IP: {CYN}{my_ip}{RST}")
        update_sg(my_ip)
    else:
        warn("Could not detect your public IP. Using SSM tunnel only.")

    # 5. Ensure Nagios is running on Ops
    step(5, "Ensuring Nagios Core and Apache are running on Ops node...")
    stdout, code = run_ssm_cmd(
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

    # 6. Ensure Docker stack is running on App
    step(6, "Checking Docker Compose containers on App node...")
    stdout, _ = run_ssm_cmd(
        APP_INSTANCE,
        "cd /opt/fairsplit/repo && docker compose ps --format '{{.Name}}\t{{.Status}}'"
    )
    print()
    if stdout:
        for line in stdout.splitlines():
            if line.strip():
                ok(line.strip())
    if "healthy" not in stdout and "Up" not in stdout:
        warn("Containers may still be initialising. Waiting 20s...")
        time.sleep(20)

    # 7. Get Nagios password
    step(7, "Fetching Nagios admin password from Ops node...")
    nagios_pass, _ = run_ssm_cmd(OPS_INSTANCE, "sudo cat /etc/nagios4/.nagiosadmin_credential")
    print()
    if nagios_pass:
        ok(f"Password retrieved: {YLW}{nagios_pass}{RST}")
    else:
        nagios_pass = "(check /etc/nagios4/.nagiosadmin_credential on Ops node)"
        warn("Could not read password automatically")

    # 8. Check app health
    step(8, f"Checking app health at http://{app_ip}/api/health/ ...")
    healthy, body = wait_http(f"http://{app_ip}/api/health/", "healthy", timeout=120)
    print()
    if healthy:
        ok(f"App health: {GRN}{body}{RST}")
    else:
        warn("App health endpoint not responding yet — containers may still be starting up")

    # 9. Start SSM tunnel
    step(9, f"Starting SSM Port-Forward tunnel → localhost:{LOCAL_NAGIOS_PORT}")
    _tunnel_proc_local = None
    try:
        start_tunnel(ops_ip)
        _tunnel_proc_local = _tunnel_proc
    except Exception as e:
        warn(f"SSM tunnel failed: {e}. Use direct IP instead.")

    # 10. Print full summary
    print_summary(ops_ip, app_ip, nagios_pass)

    # 11. Open browser tabs automatically
    step(10, "Opening browser tabs...")
    time.sleep(2)
    open_browser(f"http://{app_ip}/")
    time.sleep(1)
    if _tunnel_proc and _tunnel_proc.poll() is None:
        open_browser(f"http://localhost:{LOCAL_NAGIOS_PORT}/nagios4/")
    else:
        open_browser(f"http://{ops_ip}/nagios4/")

    ok("Browser tabs opened!")
    print(f"\n  {YLW}{BOLD}Demo is LIVE. Press Ctrl+C when done to stop tunnel and shut down instances.{RST}\n")

    # 12. Keep alive — monitor tunnel
    try:
        while True:
            time.sleep(10)
            if _tunnel_proc and _tunnel_proc.poll() is not None:
                warn("SSM tunnel process ended. Attempting to restart...")
                start_tunnel(ops_ip)
    except KeyboardInterrupt:
        pass   # atexit handles cleanup


if __name__ == "__main__":
    main()
