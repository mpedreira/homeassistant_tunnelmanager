# Tunnel Manager

Control Cloudflare tunnel systemd services from Home Assistant via a secure FastAPI backend.

---

## Architecture

```
Home Assistant  ──(HTTP Bearer)──►  FastAPI API  ──(subprocess)──►  systemctl
                                    (LAN only)
                                    tunnels.yaml  ◄── allowlist
```

- **API** runs as a dedicated `tunnel-manager` user via systemd on your Linux host.
- **Allowlist** (`tunnels.yaml`) is the only source of truth for which services can be controlled.
- **Home Assistant** is a pure consumer — it never touches systemd directly.

---

## Backend — Installation

### 1. Create directories

```bash
sudo mkdir -p /opt/tunnel-manager /etc/tunnel-manager /var/log/tunnel-manager
sudo chmod 700 /etc/tunnel-manager
```

### 2. Deploy the code

```bash
sudo cp -r backend/tunnel_manager /opt/tunnel-manager/tunnel_manager

python3 -m venv /opt/tunnel-manager/venv
/opt/tunnel-manager/venv/bin/pip install -r backend/requirements.txt
```

### 3. Configure the allowlist

```bash
sudo cp config/tunnels.yaml /etc/tunnel-manager/tunnels.yaml
sudo chmod 600 /etc/tunnel-manager/tunnels.yaml
```

Edit `/etc/tunnel-manager/tunnels.yaml` and add your real service names.

### 4. Configure environment (secrets)

```bash
# Generate a strong API key
python3 -c "import secrets; print(secrets.token_urlsafe(32))"

sudo cp systemd/.env.example /etc/tunnel-manager/.env
sudo nano /etc/tunnel-manager/.env        # paste the generated key
sudo chmod 600 /etc/tunnel-manager/.env
```

### 5. Install and start the systemd service

```bash
sudo cp systemd/tunnel-manager.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now tunnel-manager
sudo systemctl status tunnel-manager
```

### 7. Verify

```bash
TOKEN=$(grep TUNNEL_MANAGER_API_KEY /etc/tunnel-manager/.env | cut -d= -f2)

# Health (no auth needed)
curl http://localhost:8000/health

# List tunnels
curl -H "Authorization: Bearer $TOKEN" http://localhost:8000/tunnels

# Status of a specific tunnel
curl -H "Authorization: Bearer $TOKEN" http://localhost:8000/tunnels/service1/status

# Start a tunnel
curl -s -X POST -H "Authorization: Bearer $TOKEN" http://localhost:8000/tunnels/service1/start

# Stop a tunnel
curl -s -X POST -H "Authorization: Bearer $TOKEN" http://localhost:8000/tunnels/service1/stop

# Restart a tunnel
curl -s -X POST -H "Authorization: Bearer $TOKEN" http://localhost:8000/tunnels/service1/restart

# Last 100 log lines
curl -H "Authorization: Bearer $TOKEN" "http://localhost:8000/tunnels/service1/logs?lines=100"

# Reload tunnels.yaml without restart
curl -s -X POST -H "Authorization: Bearer $TOKEN" http://localhost:8000/reload

# Unknown tunnel → 404
curl -s -H "Authorization: Bearer $TOKEN" http://localhost:8000/tunnels/DOESNOTEXIST/status

# No token → 401
curl -s http://localhost:8000/tunnels
```

### Reload config without restart

```bash
kill -HUP $(systemctl show -p MainPID --value tunnel-manager)
# or use the API:
curl -s -X POST -H "Authorization: Bearer $TOKEN" http://localhost:8000/reload
```

### View audit log

```bash
tail -f /var/log/tunnel-manager/audit.log
# or via journald:
journalctl -u tunnel-manager -f
```

---

## Home Assistant — Installation

### 1. Copy the custom component

```bash
# From your HA config directory (usually /config on HA OS or ~/.homeassistant):
mkdir -p config/custom_components
cp -r homeassistant/custom_components/tunnel_manager config/custom_components/
```

### 2. Restart Home Assistant

```
Settings → System → Restart
```

### 3. Add the integration

```
Settings → Devices & Services → Add Integration → search "Tunnel Manager"
```

Fill in:
- **API URL**: `http://192.168.1.10:8000` (replace with your server's LAN IP)
- **API Key**: the value of `TUNNEL_MANAGER_API_KEY` from your `.env` file

### 4. Entities created

For each tunnel in `tunnels.yaml` you will get three entities:

| Entity | Type | Purpose |
|---|---|---|
| `sensor.tunnel_service1_status` | Sensor | State: active / inactive / failed / unknown |
| `switch.tunnel_service1_power` | Switch | ON = start, OFF = stop |
| `button.tunnel_service1_restart` | Button | Restart the service |

---

## Security notes

| Concern | Mitigation |
|---|---|
| Arbitrary service execution | `tunnels.yaml` allowlist checked before every systemctl call |
| Shell injection | `subprocess` always uses explicit args list; `shell=True` is never used |
| API key exposure | Stored in env var (chmod 600 file); never logged; timing-safe comparison |
| Network exposure | Bind to LAN interface; restrict with firewall to HA host IP only |
| Privilege escalation | Service runs as root (required for systemctl); attack surface is limited to the LAN + API key; `ProtectSystem=strict` prevents writes to /usr, /boot, /etc outside of allowed paths |
| Audit trail | Every action logged with timestamp, tunnel, result, client IP |

### Recommended firewall rule (ufw example)

```bash
# Allow only your HA host to reach the API
sudo ufw allow from 192.168.1.50 to any port 8000 proto tcp
sudo ufw deny 8000
```

Replace `192.168.1.50` with your Home Assistant host's IP.

---

## Common errors

| Error | Cause | Fix |
|---|---|---|
| `401 Unauthorized` | Wrong or missing API key | Check `TUNNEL_MANAGER_API_KEY` in `.env` and in HA config |
| `404 Not Found` | Tunnel name not in allowlist | Add entry to `tunnels.yaml` and reload |
| `500` on start/stop | systemctl failed | Check `journalctl -u tunnel-manager` for the exact error; verify the service name in `tunnels.yaml` matches the real unit name |
| `500` on logs | User not in systemd-journal group | `usermod -aG systemd-journal tunnel-manager` + re-login |
| HA: `ConfigEntryNotReady` | API unreachable at startup | Check URL, firewall, and that `tunnel-manager.service` is running |
| HA: entities unavailable | Coordinator poll failed | Check HA logs; verify API is still reachable from HA host |
