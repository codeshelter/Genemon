import os, sys, paramiko

# Run a shell command (argv[2], or stdin if "-") on the Proxmox host as root.
cmd = sys.stdin.read() if sys.argv[2] == "-" else sys.argv[2]
c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect(sys.argv[1], username="root", password=os.environ["PVE_PW"], timeout=15,
          look_for_keys=False, allow_agent=False)
_, out, err = c.exec_command(cmd, timeout=900)
print(out.read().decode(errors="replace"), end="")
e = err.read().decode(errors="replace")
if e: print("STDERR:", e)
sys.exit(out.channel.recv_exit_status())
