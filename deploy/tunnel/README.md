# Hot Standby Deployment: Cloudflare Tunnel

In case of cloud latency, quota limits, or live venue Wi-Fi blocks, your laptop acts as the primary hot standby using an ephemeral or zero-trust Cloudflare Tunnel (`cloudflared`).

---

## 1. Quick One-Line Ephemeral Tunnel (Zero Configuration)

If `cloudflared` is installed locally:
```bash
# 1. Start VendorGate locally on port 8000
cd backend && ../.venv/Scripts/uvicorn.exe app.main:app --port 8000

# 2. Expose over HTTPS via quick tunnel
cloudflared tunnel --url http://localhost:8000
```
This prints an ephemeral public HTTPS URL (e.g. `https://xxxx-xxxx.trycloudflare.com`) accessible worldwide with zero router or firewall changes.

---

## 2. Named Tunnel with Fixed Domain

To link to a pre-configured domain:
```bash
cloudflared tunnel create vendorgate-hot-standby
cloudflared tunnel route dns vendorgate-hot-standby onboarding.yourdomain.com
cloudflared tunnel run vendorgate-hot-standby
```
