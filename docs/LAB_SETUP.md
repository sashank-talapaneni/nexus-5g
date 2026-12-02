# Open5GS lab on WSL2 (optional, time-boxed)

The demo never needs this (T20): simulation is the default and the recorded session replays without any lab. Use this guide only if you want live Open5GS data. Budget half a day; stop if it is not working by then and use the recorded session.

**What only you can do** (Claude Code cannot do these on your machine): enable WSL2 and reboot, run `sudo` commands inside Ubuntu, start the long-running processes (core, gNB, UE, Prometheus), and judge whether traffic really flows. The helper scripts in `scripts/lab/` automate the repeatable parts; none has been run against a real lab by Claude, so report any failure and we fix the script.

Everything below runs in **Ubuntu 22.04 under WSL2** unless it says PowerShell. Open5GS and UERANSIM are not installed natively on Windows.

## 1. Install WSL2 and Ubuntu (PowerShell, administrator, once)
```powershell
wsl --install -d Ubuntu-22.04
wsl --set-default-version 2
```
Reboot if asked, create the Linux user, then check `wsl -l -v` shows `Ubuntu-22.04` at VERSION 2.

Open Ubuntu and get the repo (`/mnt/c/Users/<you>/nexus-5g`). Optional shortcut for steps 2 to 8: `bash /mnt/c/Users/<you>/nexus-5g/scripts/lab/wsl_install_all.sh`.

## 2. MongoDB (Open5GS subscriber store)
```bash
sudo apt update && sudo apt install -y gnupg curl
curl -fsSL https://pgp.mongodb.com/server-6.0.asc | sudo gpg -o /usr/share/keyrings/mongodb-server-6.0.gpg --dearmor
echo "deb [ arch=amd64,arm64 signed-by=/usr/share/keyrings/mongodb-server-6.0.gpg ] https://repo.mongodb.org/apt/ubuntu jammy/mongodb-org/6.0 multiverse" | sudo tee /etc/apt/sources.list.d/mongodb-org-6.0.list
sudo apt update && sudo apt install -y mongodb-org
sudo systemctl start mongod || sudo mongod --fork --logpath /var/log/mongod.log --dbpath /var/lib/mongodb
```
(`systemctl` needs systemd in WSL: add `[boot]` / `systemd=true` to `/etc/wsl.conf` and run `wsl --shutdown` from PowerShell. The `mongod --fork` fallback works without it.)

## 3. Open5GS core
```bash
sudo add-apt-repository -y ppa:open5gs/latest
sudo apt update && sudo apt install -y open5gs
```
This installs and starts AMF, SMF, UPF and the other functions (`systemctl status open5gs-amfd`). Without systemd, start each daemon by hand: `sudo open5gs-amfd &` and so on (see `scripts/lab/wsl_start_core.sh`).

## 4. Enable metrics on AMF, SMF and UPF
In `/etc/open5gs/amf.yaml`, `smf.yaml` and `upf.yaml` make sure each has a `metrics:` block (defaults: AMF 127.0.0.5, SMF 127.0.0.4, UPF 127.0.0.7, all port 9090):
```yaml
amf:
  metrics:
    - addr: 127.0.0.5
      port: 9090
```
Restart: `sudo systemctl restart open5gs-amfd open5gs-smfd open5gs-upfd`. Check: `curl -s http://127.0.0.5:9090/metrics | grep fivegs_amffunction_rm_registeredsubnbr`.

## 5. Add a test subscriber
```bash
sudo apt install -y python3-pip && pip3 install --user pymongo
python3 /mnt/c/Users/<you>/nexus-5g/scripts/lab/add_subscriber.py
```
(Or use the Open5GS WebUI on port 9999.) It creates IMSI `999700000000001` with the key, OPc and DNN `internet` used by `ueransim-ue.yaml` below. These are public test values; never reuse them on a real SIM.

## 6. UERANSIM gNB and UE
```bash
sudo apt install -y make gcc g++ libsctp-dev lksctp-tools iproute2 cmake git
git clone https://github.com/aligungr/UERANSIM ~/UERANSIM && cd ~/UERANSIM && make
```
Config: copy `config/open5gs-gnb.yaml` and `config/open5gs-ue.yaml` from the UERANSIM repo, and set in the UE file `supi: 'imsi-999700000000001'`, `key: '465B5CE8B199B49FAA5F0A2EE238A6BC'`, `op: 'E8ED289DEBA952E4283B54E88E6183CA'`, `opType: 'OP'`, and the `internet` session. `scripts/lab/wsl_ueransim.sh` does this and builds.

Start (two terminals):
```bash
~/UERANSIM/build/nr-gnb -c ~/UERANSIM/config/open5gs-gnb.yaml
sudo ~/UERANSIM/build/nr-ue  -c ~/UERANSIM/config/open5gs-ue.yaml
```

## 7. Confirm registration and the PDU session
In the UE terminal look for `Registration is successful` and `PDU Session establishment is successful`, and `TUN interface[uesimtun0, 10.45.0.2]`. Then:
```bash
ip addr show uesimtun0
ip addr show ogstun
curl -s http://127.0.0.5:9090/metrics | grep registeredsubnbr   # expect 1
curl -s http://127.0.0.4:9090/metrics | grep sm_sessionnbr      # expect 1
```

## 8. Send traffic through the tunnel
```bash
ping -I uesimtun0 -c 20 8.8.8.8
sudo apt install -y iperf3 && iperf3 -s &        # then, in another shell:
iperf3 -c 127.0.0.1 -B 10.45.0.2 -t 30            # use the UE tunnel address from step 7
```
Keep a background `ping -I uesimtun0 10.45.0.1` running while you demo, so `ogstun` always has traffic. If `ping` answers nothing, enable forwarding and NAT: `sudo sysctl -w net.ipv4.ip_forward=1; sudo iptables -t nat -A POSTROUTING -s 10.45.0.0/16 ! -o ogstun -j MASQUERADE`.

## 9. node_exporter, Prometheus and the optional probe
```bash
sudo apt install -y prometheus prometheus-node-exporter prometheus-blackbox-exporter
sudo cp /mnt/c/Users/<you>/nexus-5g/scripts/lab/prometheus.yml /etc/prometheus/prometheus.yml
sudo systemctl restart prometheus prometheus-node-exporter prometheus-blackbox-exporter
```
Check in a browser on Windows (WSL2 forwards localhost): <http://localhost:9090/targets> should show the `open5gs-*`, `node` and `nexus-probe` jobs UP. Then run this expression in the Prometheus UI: `fivegs_amffunction_rm_registeredsubnbr`.

Note: Prometheus itself defaults to port 9090 on 127.0.0.1, and the Open5GS functions use 9090 on *other* loopback addresses, so there is no clash.

## 10. Point NEXUS-5G at it (PowerShell, repo root)
```powershell
powershell -File scripts\lab\check_lab.ps1          # WSL, Prometheus, registration, PDU session
$env:DATA_SOURCE = "open5gs_live"; python scripts\dev.py
```
Or start normally and press "Use this source" on Open5GS live in Data sources. If Prometheus is down the card turns red, the header pill turns amber ("Open5GS live: disconnected"), and a button offers simulation (labelled "not live").

## 11. Record a real session for the demo (replaces the placeholder)
```powershell
powershell -File scripts\lab\capture.ps1 -Minutes 10
```
This writes `fixtures/open5gs_session.jsonl` (the old file is kept if the capture fails). Generate some activity while it records (a ping, an iperf3 run, ideally a stress burst: `stress-ng --cpu 4 --timeout 60s`). Commit the file only if you are happy to publish it; it contains metric values and timestamps only, no subscriber keys.

## Troubleshooting
- `Prometheus at ... is unreachable` on the card: WSL2 localhost forwarding is off or Prometheus is down; run `check_lab.ps1`.
- Frames arrive but throughput stays unavailable: node_exporter is not in the namespace with `ogstun` / `uesimtun0` (no such device label), or no traffic in the last 30 s.
- The UE does not register: IMSI, key or OPc mismatch (step 5 against step 6), or the AMF NGAP address differs from the gNB `linkIp`/`ngapIp`.
