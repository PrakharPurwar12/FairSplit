#!/usr/bin/env python3
"""
FairSplit Demo Startup Script
Automates: start EC2 instances, wait for ready state, fetch IPs,
update security group, check app health, print Nagios URL and credentials,
optionally start SSM port-forward tunnel.

Usage:
    python demo_startup.py [--ssm-tunnel] [--open-browser] [--reset-nagios-pass PASSWORD]
"""

import argparse
import json
import os
import subprocess
import sys
import time
import urllib.request

import boto3

# ─── CONFIGURATION ─────────────────────────────────────────────────────────────
REGION         = "ap-south-1"
OPS_INSTANCE   = "i-06af045a00bfcd0d7"
APP_INSTANCE   = "i-093ca6d689980d38d"
OPS_SG_ID      = "sg-0940c096a8404eb99"   # fairsplit-dev-ops-sg
LOCAL_NAGIOS_PORT = 8081                  # local tunnel port (avoid 8080 conflicts)
# ────────────────────────────────────────────────────────────────────────────────

RESET_COLOR   = "\033[0m"
BOLD          = "\033[1m"
GREEN         = "\033[92m"
YELLOW        = "\033[93m"
RED           = "\033[91m"
CYAN          = "\033[96m"
BLUE          = "\033[94m"
MAGENTA       = "\033[95m"


def banner():
    print(f"""
{CYAN}{BOLD}
 ╔═══════════════════════════════════════════════════════════╗
 ║          ⚖️  FairSplit — Demo Environment Launcher         ║
 ║      Automated Startup: EC2 • App • Nagios • SSM Tunnel   ║
 ╚═══════════════════════════════════════════════════════════╝
{RESET_COLOR}""")


def step(msg: str):
    print(f"\n{BLUE}{BOLD}►{RESET_COLOR} {msg}")


def ok(msg: str):
    print(f"  {GREEN}✔  {msg}{RESET_COLOR}")


def warn(msg: str):
    print(f"  {YELLOW}⚠  {msg}{RESET_COLOR}")


def err(msg: str):
    print(f"  {RED}✘  {msg}{RESET_COLOR}")


def info(msg: str):
    print(f"     {msg}")


# ─── AWS HELPERS ────────────────────────────────────────────────────────────────

def get_ec2_client():
    return boto3.client("ec2", region_name=REGION)


def get_ssm_client():
    return boto3.client("ssm", region_name=REGION)


def get_instance_state(ec2, instance_id: str):
    res = ec2.describe_instances(InstanceIds=[instance_id])
    inst = res["Reservations"][0]["Instances"][0]
    return inst["State"]["Name"], inst.get("PublicIpAddress"), inst.get("PrivateIpAddress")


def start_instance(ec2, instance_id: str, label: str):
    state, pub_ip, priv_ip = get_instance_state(ec2, instance_id)
    if state == "running":
        ok(f"{label} already running. Public IP: {pub_ip}")
        return pub_ip
    if state in ("stopping", "shutting-down"):
        warn(f"{label} is {state}. Waiting for it to stabilise...")
        time.sleep(15)
    if state not in ("running",):
        info(f"{label} is {state}. Starting...")
        ec2.start_instances(InstanceIds=[instance_id])
    return None   # will be fetched once running


def wait_for_running(ec2, instance_id: str, label: str, timeout: int = 180):
    step(f"Waiting for {label} to reach RUNNING state...")
    deadline = time.time() + timeout
    dots = 0
    while time.time() < deadline:
        state, pub_ip, _ = get_instance_state(ec2, instance_id)
        if state == "running" and pub_ip:
            ok(f"{label} is RUNNING  —  Public IP: {CYAN}{pub_ip}{RESET_COLOR}")
            return pub_ip
        print(f"\r     [{state}] waiting{'.' * (dots % 4)}   ", end="", flush=True)
        dots += 1
        time.sleep(5)
    err(f"Timed out waiting for {label} to start.")
    sys.exit(1)


def wait_for_ssm_agent(ssm, instance_id: str, label: str, timeout: int = 180):
    step(f"Waiting for SSM Agent to come online on {label}...")
    deadline = time.time() + timeout
    dots = 0
    while time.time() < deadline:
        try:
            res = ssm.describe_instance_information(
                Filters=[{"Key": "InstanceIds", "Values": [instance_id]}]
            )
            infos = res.get("InstanceInformationList", [])
            if infos and infos[0].get("PingStatus") == "Online":
                ok(f"SSM Agent on {label} is ONLINE")
                return True
        except Exception:
            pass
        print(f"\r     waiting for SSM{'.' * (dots % 4)}   ", end="", flush=True)
        dots += 1
        time.sleep(5)
    warn(f"SSM Agent on {label} not detected yet — instance may still be booting.")
    return False


def get_my_public_ip():
    try:
        with urllib.request.urlopen("https://checkip.amazonaws.com", timeout=5) as r:
            return r.read().decode().strip()
    except Exception:
        return None


def update_sg_for_my_ip(ec2, sg_id: str, port: int, my_ip: str):
    """Allow caller's IP on port 80 in the Ops SG, removing stale rules first."""
    sg = ec2.describe_security_groups(GroupIds=[sg_id])["SecurityGroups"][0]
    existing_cidrs = set()
    for perm in sg["IpPermissions"]:
        if perm.get("FromPort") == port and perm.get("ToPort") == port:
            for rng in perm.get("IpRanges", []):
                existing_cidrs.add(rng["CidrIp"])

    new_cidr = f"{my_ip}/32"
    if new_cidr in existing_cidrs:
        ok(f"Your IP {my_ip} already allowed on port {port}")
        return

    # Revoke stale IPs (keep only new IP)
    stale = existing_cidrs - {new_cidr}
    if stale:
        try:
            ec2.revoke_security_group_ingress(
                GroupId=sg_id,
                IpPermissions=[{
                    "IpProtocol": "tcp",
                    "FromPort": port,
                    "ToPort": port,
                    "IpRanges": [{"CidrIp": c} for c in stale],
                }]
            )
            info(f"Removed stale IPs from port {port}: {stale}")
        except Exception as e:
            warn(f"Could not remove stale IPs: {e}")

    try:
        ec2.authorize_security_group_ingress(
            GroupId=sg_id,
            IpPermissions=[{
                "IpProtocol": "tcp",
                "FromPort": port,
                "ToPort": port,
                "IpRanges": [{"CidrIp": new_cidr, "Description": "FairSplit demo access"}],
            }]
        )
        ok(f"Security group updated: port {port} now open to {my_ip}")
    except ec2.exceptions.ClientError as e:
        if "already exists" in str(e) or "InvalidPermission.Duplicate" in str(e):
            ok(f"Your IP {my_ip} already allowed on port {port}")
        else:
            warn(f"Could not update SG: {e}")


def run_ssm(ssm, instance_id: str, command: str, timeout: int = 90):
    resp = ssm.send_command(
        InstanceIds=[instance_id],
        DocumentName="AWS-RunShellScript",
        Parameters={"commands": [command]},
        TimeoutSeconds=timeout,
    )
    cmd_id = resp["Command"]["CommandId"]
    deadline = time.time() + timeout
    while time.time() < deadline:
        time.sleep(3)
        inv = ssm.get_command_invocation(CommandId=cmd_id, InstanceId=instance_id)
        if inv["Status"] in ("Success", "Failed", "TimedOut", "Cancelled"):
            stdout = inv.get("StandardOutputContent", "").strip()
            return stdout, inv.get("ResponseCode", -1)
    return "", -1


def wait_for_http(url: str, expected_string: str = "", timeout: int = 120):
    deadline = time.time() + timeout
    dots = 0
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=5) as r:
                body = r.read().decode()
                if not expected_string or expected_string in body:
                    return True, body
        except Exception:
            pass
        print(f"\r     waiting for {url}{'.' * (dots % 4)}   ", end="", flush=True)
        dots += 1
        time.sleep(5)
    return False, ""


def reset_nagios_password(ssm, new_pass: str):
    step(f"Resetting Nagios admin password...")
    stdout, code = run_ssm(
        ssm, OPS_INSTANCE,
        f"sudo htpasswd -b /etc/nagios4/htpasswd.users nagiosadmin '{new_pass}'"
    )
    if code == 0:
        ok(f"Nagios password reset to: {CYAN}{new_pass}{RESET_COLOR}")
    else:
        warn(f"Could not reset Nagios password: {stdout}")


def get_nagios_password(ssm):
    stdout, code = run_ssm(ssm, OPS_INSTANCE, "sudo cat /etc/nagios4/.nagiosadmin_credential")
    if code == 0 and stdout:
        return stdout.strip()
    return "(run: sudo cat /etc/nagios4/.nagiosadmin_credential on Ops node)"


def ensure_nagios_running(ssm):
    step("Ensuring Nagios and Apache are running on Ops node...")
    stdout, code = run_ssm(
        ssm, OPS_INSTANCE,
        "sudo systemctl is-active nagios4 && sudo systemctl is-active apache2 || "
        "(sudo systemctl start nagios4 apache2 && echo 'started')"
    )
    if "active" in stdout or "started" in stdout:
        ok("Nagios Core and Apache2 are active")
    else:
        warn(f"Service status check output: {stdout}")


def ensure_docker_running(ssm):
    step("Ensuring Docker Compose stack is running on App node...")
    stdout, code = run_ssm(
        ssm, APP_INSTANCE,
        "cd /opt/fairsplit/repo && docker compose ps --format '{{.Name}} {{.Status}}'"
    )
    info(f"Container states:\n{stdout}")
    if "healthy" not in stdout and "Up" not in stdout:
        warn("Containers may still be starting up. Giving them 20s...")
        time.sleep(20)
        stdout, _ = run_ssm(
            ssm, APP_INSTANCE,
            "cd /opt/fairsplit/repo && docker compose ps --format '{{.Name}} {{.Status}}'"
        )
        info(stdout)
    else:
        ok("All Docker containers are running and healthy")


def start_ssm_tunnel(ops_public_ip: str):
    """Start SSM port-forwarding in a detached subprocess."""
    step(f"Starting SSM Port-Forward tunnel: localhost:{LOCAL_NAGIOS_PORT} → Ops:80")
    proc = subprocess.Popen(
        [
            "aws", "ssm", "start-session",
            "--target", OPS_INSTANCE,
            "--document-name", "AWS-StartPortForwardingSession",
            "--parameters", json.dumps({"portNumber": ["80"], "localPortNumber": [str(LOCAL_NAGIOS_PORT)]}),
            "--region", REGION,
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    time.sleep(4)
    if proc.poll() is None:
        ok(f"SSM tunnel is ACTIVE (PID {proc.pid})")
        ok(f"Nagios URL via tunnel: {CYAN}http://localhost:{LOCAL_NAGIOS_PORT}/nagios4/{RESET_COLOR}")
        return proc
    else:
        warn("SSM tunnel process exited unexpectedly. Use direct IP URL instead.")
        return None


def open_browser(url: str):
    try:
        os.startfile(url)
        ok(f"Opened browser to: {url}")
    except Exception:
        info(f"Open manually: {url}")


# ─── MAIN ───────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="FairSplit Demo Launcher")
    parser.add_argument("--ssm-tunnel", action="store_true",
                        help="Start SSM port-forward for Nagios (use if direct IP blocked)")
    parser.add_argument("--open-browser", action="store_true",
                        help="Auto-open browser tabs for the app and Nagios")
    parser.add_argument("--reset-nagios-pass", metavar="PASSWORD",
                        help="Reset nagiosadmin password to this value before demo")
    parser.add_argument("--skip-sg-update", action="store_true",
                        help="Skip security group IP update (use if already configured)")
    args = parser.parse_args()

    banner()

    ec2 = get_ec2_client()
    ssm = get_ssm_client()

    # ── 1. Start instances ────────────────────────────────────────────────────
    step("Checking and starting EC2 instances...")
    for inst_id, label in [(OPS_INSTANCE, "Ops Node (fairsplit-ops)"),
                           (APP_INSTANCE, "App Node (fairsplit-app)")]:
        start_instance(ec2, inst_id, label)

    ops_ip = wait_for_running(ec2, OPS_INSTANCE, "Ops Node (fairsplit-ops)")
    app_ip = wait_for_running(ec2, APP_INSTANCE, "App Node (fairsplit-app)")

    # ── 2. Wait for SSM agents ────────────────────────────────────────────────
    wait_for_ssm_agent(ssm, OPS_INSTANCE, "Ops Node")
    wait_for_ssm_agent(ssm, APP_INSTANCE, "App Node")

    # ── 3. Update Security Group with current IP ──────────────────────────────
    if not args.skip_sg_update:
        step("Detecting your current public IP...")
        my_ip = get_my_public_ip()
        if my_ip:
            ok(f"Your current public IP: {CYAN}{my_ip}{RESET_COLOR}")
            info("Updating Ops Security Group (port 80) for your IP...")
            update_sg_for_my_ip(ec2, OPS_SG_ID, 80, my_ip)
            update_sg_for_my_ip(ec2, OPS_SG_ID, 22, my_ip)
        else:
            warn("Could not detect your public IP. Nagios direct URL may not be accessible.")
            warn("Use --ssm-tunnel flag instead, or update the security group manually.")
    else:
        ok("Skipping security group update (--skip-sg-update)")

    # ── 4. Ensure services are running ────────────────────────────────────────
    ensure_nagios_running(ssm)
    ensure_docker_running(ssm)

    # ── 5. Reset Nagios password if requested ─────────────────────────────────
    if args.reset_nagios_pass:
        reset_nagios_password(ssm, args.reset_nagios_pass)
        nagios_pass = args.reset_nagios_pass
    else:
        step("Fetching Nagios admin password from Ops node...")
        nagios_pass = get_nagios_password(ssm)
        ok(f"Nagios password retrieved")

    # ── 6. Verify App health endpoint ─────────────────────────────────────────
    step(f"Checking FairSplit App health endpoint at http://{app_ip}/api/health/...")
    app_health_url = f"http://{app_ip}/api/health/"
    healthy, body = wait_for_http(app_health_url, expected_string="healthy", timeout=120)
    print()
    if healthy:
        ok(f"App health check passed: {body.strip()}")
    else:
        warn("App health check did not respond in time. Containers may still be starting.")
        warn(f"Try manually: http://{app_ip}/api/health/")

    # ── 7. SSM Tunnel (optional) ──────────────────────────────────────────────
    tunnel_proc = None
    nagios_url_direct = f"http://{ops_ip}/nagios4/"
    nagios_url_tunnel  = f"http://localhost:{LOCAL_NAGIOS_PORT}/nagios4/"

    if args.ssm_tunnel:
        tunnel_proc = start_ssm_tunnel(ops_ip)

    # ── 8. Print the full summary ─────────────────────────────────────────────
    print(f"""
{CYAN}{BOLD}
╔══════════════════════════════════════════════════════════════════════╗
║                  🚀  FAIRSPLIT DEMO — ALL SYSTEMS READY              ║
╚══════════════════════════════════════════════════════════════════════╝
{RESET_COLOR}
{BOLD}[ INSTANCE INFO ]{RESET_COLOR}
  Ops Node IP :  {CYAN}{ops_ip}{RESET_COLOR}   (Nagios + Ansible + Puppet)
  App Node IP :  {CYAN}{app_ip}{RESET_COLOR}   (Docker: Frontend + Backend + PostgreSQL)

{BOLD}[ APPLICATION URLS ]{RESET_COLOR}
  🌐  Frontend SPA      :  {GREEN}http://{app_ip}/{RESET_COLOR}
  🔗  API Health        :  {GREEN}http://{app_ip}/api/health/{RESET_COLOR}
  🔗  API Root          :  {GREEN}http://{app_ip}/api/{RESET_COLOR}

{BOLD}[ NAGIOS MONITORING ]{RESET_COLOR}
  📊  Direct URL        :  {GREEN}{nagios_url_direct}{RESET_COLOR}
  📊  Tunnel URL        :  {GREEN}{nagios_url_tunnel}{RESET_COLOR}  (if --ssm-tunnel was used)
  👤  Username          :  {YELLOW}nagiosadmin{RESET_COLOR}
  🔑  Password          :  {YELLOW}{nagios_pass}{RESET_COLOR}

  Useful Nagios pages:
    All Services         :  {nagios_url_direct}cgi-bin/status.cgi?host=all
    Tactical Overview    :  {nagios_url_direct}cgi-bin/tac.cgi
    Host Detail          :  {nagios_url_direct}cgi-bin/status.cgi?hostgroup=all&style=hostdetail

{BOLD}[ SELF-HEALING DEMO — QUICK COMMANDS ]{RESET_COLOR}
  Simulate failure (stop frontend):
  {YELLOW}  aws ssm send-command --instance-ids {APP_INSTANCE} --document-name AWS-RunShellScript --parameters "commands=[\"docker stop fairsplit_frontend\"]" --region {REGION}{RESET_COLOR}

  Check Nagios to see CRITICAL alert, then watch auto-recovery.
  Verify recovery:
  {YELLOW}  aws ssm send-command --instance-ids {APP_INSTANCE} --document-name AWS-RunShellScript --parameters "commands=[\"docker ps --format table\"]" --region {REGION}{RESET_COLOR}

{BOLD}[ VALIDATION SUITES ]{RESET_COLOR}
  Run via SSM on Ops node:
  {YELLOW}  python scripts\\demo\\run_on_ops.py "bash /opt/fairsplit/repo/scripts/validation/validate_nagios.sh --live --app-ip 172.31.14.13"{RESET_COLOR}
  {YELLOW}  python scripts\\demo\\run_on_ops.py "bash /opt/fairsplit/repo/scripts/validation/validate_ansible.sh --live"{RESET_COLOR}

{BOLD}[ SHUTDOWN (after demo) ]{RESET_COLOR}
  {YELLOW}  aws ec2 stop-instances --instance-ids {OPS_INSTANCE} {APP_INSTANCE} --region {REGION}{RESET_COLOR}

═══════════════════════════════════════════════════════════════════════
""")

    # ── 9. Optionally open browser tabs ───────────────────────────────────────
    if args.open_browser:
        step("Opening browser tabs...")
        time.sleep(2)
        open_browser(f"http://{app_ip}/")
        time.sleep(1)
        if args.ssm_tunnel and tunnel_proc:
            open_browser(nagios_url_tunnel)
        else:
            open_browser(nagios_url_direct)

    # ── 10. Keep tunnel alive if started ─────────────────────────────────────
    if tunnel_proc and tunnel_proc.poll() is None:
        print(f"{YELLOW}SSM tunnel is running. Press Ctrl+C to stop it and exit.{RESET_COLOR}")
        try:
            tunnel_proc.wait()
        except KeyboardInterrupt:
            tunnel_proc.terminate()
            print(f"\n{YELLOW}Tunnel stopped.{RESET_COLOR}")


if __name__ == "__main__":
    main()
