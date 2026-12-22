# Run on Lambda or RunPod

After [cloning the repository](../README.md#start-here), run the command for your provider and paste its SSH line at the prompt.

```bash
./run.sh --cloud lambda
./run.sh --cloud runpod
```

Use an existing GPU machine you trust. For [Lambda](https://docs.lambda.com/public-cloud/on-demand/connecting-instance/),
copy the SSH command for your instance. For [RunPod](https://docs.runpod.io/pods/configuration/use-ssh),
open **Connect** and copy **SSH over exposed TCP**. This needs a public IP and a mapped SSH port.
The basic `ssh.runpod.io` proxy lacks the full SSH connection the launcher needs.

Your computer needs Bash, Python 3.9+ and OpenSSH. The GPU machine needs x86-64 Ubuntu, Bash,
tar, Python 3.9 or newer, an NVIDIA driver and enough disk space for the packages and models.
The first run sets up the tools there, uv and Node.js included, for your login user only.
To check the machine without installing anything, add `--doctor` after the SSH line. Use the same menus to chat, compare models or run
benchmarks. Model folders must be on that machine. Add `--device cuda` to require a GPU
instead of allowing a fallback to CPU when memory runs low.

You can also quote the whole SSH line and follow it with the usual options. Replace the example
addresses, port and key paths with yours.

```bash
./run.sh --cloud lambda 'ssh -i ~/.ssh/id_ed25519 ubuntu@192.0.2.10' --list
./run.sh --cloud runpod 'ssh root@192.0.2.20 -p 17445 -i ~/.ssh/id_ed25519' allenai/OLMo-2-0425-1B-Instruct -m "Hello"
```

Keep the SSH session open during a run. The launcher copies the runtime files over SSH. Model
downloads, OpenClaw sessions, chat history and reports stay on the GPU machine. The model server listens on loopback. No provider
API key is needed. Run `./run.sh --cloud --help` for connection options.
This edition uses the public, ungated catalog anonymously, even if you have signed in on the GPU machine.

**Before you shut down**, copy back any reports you want to keep from `~/.loyalty-bench/results/`
on the remote machine. Exiting the launcher leaves the rental running. Stop or terminate it in
your provider's console to manage charges.
