# Google Cloud VM deployment

Run one bot on a dedicated Ubuntu 24.04 Compute Engine VM. Telegram long polling
needs outbound HTTPS only; there is no public application port or load balancer.
An `e2-medium` with 4 GiB RAM and a 30 GiB persistent boot disk is sufficient for
this POC. Use the existing dev private subnet/NAT and IAP for administration.
The bot VM needs no Google Cloud service account or API scopes.

Deployment target: project `kiduna-dev`, zone `us-central1-b`, instance
`kiomega-bot-dev`, private subnet `kiduna-vpc-private-subnet`. Only the existing
`ssh` network tag is used, permitting IAP administration without an application
ingress rule. Administer it with an authorized Google Cloud account:

```sh
gcloud compute ssh kiomega-bot-dev --project=kiduna-dev --zone=us-central1-b --tunnel-through-iap
```

`bootstrap.sh` installs Docker, Compose v2 and Python. It can be supplied as a
non-secret instance startup script. Copy a reviewed Git source archive to
`/opt/kiomega-bot`, then separately provision its private `.env` (mode 0600) and
`.local/bridge-key` (mode 0600 in a mode 0700 directory) over SSH. Never put either
secret in instance metadata, this repository, command arguments or build context.

The deployment has its own Telegram token and fresh cloud memory/state volumes;
do not run another poller with that token. Keep the existing backend URL,
integration key, numeric Telegram owner and provider configuration in `.env`.
Publishing remains off for the initial delivery. API keys still expire or may
be revoked; update the private environment and restart when that happens.

`TG_PUBLIC=on` opens all human private DMs. Each chat has its own bot session and
Omega memory; the configured QA account and Ki's account context remain shared.
The bridge is the sole Telegram poller and the Omega container schedules one
isolated native worker at a time. The daily model budget is shared globally.
The default `off` keeps local/older experiments restricted to `TG_OWNER_ID`.

After provisioning secrets:

```sh
cd /opt/kiomega-bot
sudo python3 bot.py check
sudo python3 bot.py doctor
sudo docker compose --env-file .env -f compose.yaml -f compose.cloud.yaml build
sudo install -m 0644 deploy/kiomega-bot.service /etc/systemd/system/kiomega-bot.service
sudo systemctl daemon-reload
sudo systemctl enable --now kiomega-bot.service
```

The cloud override restarts exited containers; systemd brings the deployment up
after a VM reboot. A Telegram 409 latches polling off inside the running bridge,
so resolve the competing poller/webhook before an intentional restart. Automatic
process restarts cannot renew expired credentials or resolve a polling conflict.

Operations:

```sh
sudo systemctl status kiomega-bot.service
sudo docker compose --env-file .env -f compose.yaml -f compose.cloud.yaml ps
sudo systemctl stop kiomega-bot.service
sudo systemctl restart kiomega-bot.service
```

Stopping the unit preserves both Docker volumes. Preserve the boot disk on VM
deletion. Never run `down -v`, volume pruning or `bot.py up` on this deployment:
the plain local launcher uses the base restart policy. Use systemd and the cloud
override together. A reboot test verifies startup, not Telegram replies; the
owner should also DM the deployed bot with `/dunas` and a simple Ki question.
