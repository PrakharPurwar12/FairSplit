#!/usr/bin/env python3
"""
Helper: Run a shell command on the FairSplit Ops EC2 node via AWS SSM.
Used by demo_startup.py and can be called standalone.

Usage:
    python run_on_ops.py "bash /opt/fairsplit/repo/scripts/validation/validate_nagios.sh --live --app-ip 172.31.14.13"
"""
import sys
import time
import boto3

OPS_INSTANCE = "i-06af045a00bfcd0d7"
REGION       = "ap-south-1"

def run_on_ops(command: str, timeout: int = 300):
    ssm = boto3.client("ssm", region_name=REGION)
    resp = ssm.send_command(
        InstanceIds=[OPS_INSTANCE],
        DocumentName="AWS-RunShellScript",
        Parameters={"commands": [command]},
        TimeoutSeconds=timeout,
    )
    cmd_id = resp["Command"]["CommandId"]
    print(f"SSM Command ID: {cmd_id}")
    deadline = time.time() + timeout
    while time.time() < deadline:
        time.sleep(3)
        inv = ssm.get_command_invocation(CommandId=cmd_id, InstanceId=OPS_INSTANCE)
        status = inv["Status"]
        if status in ("Success", "Failed", "TimedOut", "Cancelled"):
            stdout = inv.get("StandardOutputContent", "").strip()
            stderr = inv.get("StandardErrorContent", "").strip()
            code   = inv.get("ResponseCode", -1)
            print(f"\n--- [{status}] Exit Code: {code} ---\n")
            if stdout:
                print(stdout)
            if stderr:
                print("[STDERR]:", stderr)
            return code
        print(".", end="", flush=True)
    print("\n[TIMEOUT] Command did not complete in time.")
    return -1

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python run_on_ops.py \"<command>\"")
        sys.exit(1)
    cmd = sys.argv[1]
    code = run_on_ops(cmd)
    sys.exit(code)
