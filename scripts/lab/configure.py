"""Writes every lab config into /etc/nexus-lab (run inside WSL as root). Standard library only.

PLMN 999/70. Slice n (1 eMBB, 2 URLLC, 3 mMTC) has S-NSSAI SST n / SD 00000n, DNN embb|urllc|mmtc,
its own UPF, gNB, UE and UE subnet 10.4(4+n).0.0/16. The subscriber keys are the public Open5GS
test values; they must never be used on a real SIM.
"""

import json
import subprocess
from pathlib import Path

ETC = Path("/etc/nexus-lab")
LOG = "/var/log/nexus-lab"
SLICES = (1, 2, 3)
DNN = {1: "embb", 2: "urllc", 3: "mmtc"}
KEY = "465B5CE8B199B49FAA5F0A2EE238A6BC"
OPC = "E8ED289DEBA952E4283B54E88E6183CA"
SBI_CLIENT = "    client:\n      scp:\n        - uri: http://127.0.0.200:7777\n"
PLMN = "plmn_id:\n        mcc: 999\n        mnc: 70\n"


def logger(name: str) -> str:
    return f"logger:\n  file:\n    path: {LOG}/{name}.log\n"


def snssai(indent: str) -> str:
    return "".join(f'{indent}- sst: {n}\n{indent}  sd: "00000{n}"\n' for n in SLICES)


def ue_pool(n: int) -> str:
    return f"10.{44 + n}"


def amf() -> str:
    return (
        logger("amf")
        + "amf:\n  sbi:\n    server:\n      - address: 127.0.0.5\n        port: 7777\n"
        + SBI_CLIENT
        + "  ngap:\n    server:\n      - address: 10.200.0.1\n"
        + "  metrics:\n    server:\n      - address: 127.0.0.5\n        port: 9090\n"
        + f"  guami:\n    - {PLMN}      amf_id:\n        region: 2\n        set: 1\n"
        + f"  tai:\n    - {PLMN}      tac: 1\n"
        + f"  plmn_support:\n    - {PLMN}      s_nssai:\n"
        + snssai("        ")
        + "  security:\n    integrity_order : [ NIA2, NIA1, NIA0 ]\n"
        + "    ciphering_order : [ NEA0, NEA1, NEA2 ]\n"
        + "  network_name:\n    full: Open5GS\n    short: Next\n  amf_name: open5gs-amf0\n"
        + "  time:\n    t3512:\n      value: 540\n"
    )


def smf() -> str:
    upfs = "".join(f"        - address: 10.200.0.3{n}\n          dnn: {DNN[n]}\n" for n in SLICES)
    sessions = "".join(
        f"    - subnet: {ue_pool(n)}.0.0/16\n      gateway: {ue_pool(n)}.0.1\n      dnn: {DNN[n]}\n"
        for n in SLICES
    )
    return (
        logger("smf")
        + "smf:\n  sbi:\n    server:\n      - address: 127.0.0.4\n        port: 7777\n"
        + SBI_CLIENT
        + "  pfcp:\n    server:\n      - address: 10.200.0.1\n    client:\n      upf:\n"
        + upfs
        + "  gtpc:\n    server:\n      - address: 127.0.0.4\n"
        + "  gtpu:\n    server:\n      - address: 127.0.0.4\n"
        + "  metrics:\n    server:\n      - address: 127.0.0.4\n        port: 9090\n"
        + "  session:\n"
        + sessions
        + "  dns:\n    - 8.8.8.8\n    - 8.8.4.4\n  mtu: 1400\n"
        + "  freeDiameter: /etc/freeDiameter/smf.conf\n"
    )


def upf(n: int) -> str:
    return (
        logger(f"upf{n}")
        + f"upf:\n  pfcp:\n    server:\n      - address: 10.200.0.3{n}\n    client:\n"
        + f"  gtpu:\n    server:\n      - address: 10.1{n}.3.2\n"
        + f"  session:\n    - subnet: {ue_pool(n)}.0.0/16\n      gateway: {ue_pool(n)}.0.1\n"
        + f"      dnn: {DNN[n]}\n      dev: ogstun\n"
        + f"  metrics:\n    server:\n      - address: 10.200.0.3{n}\n        port: 9090\n"
    )


def nssf() -> str:
    nsi = "".join(
        f'        - uri: http://127.0.0.10:7777\n          s_nssai:\n            sst: {n}\n'
        f'            sd: "00000{n}"\n'
        for n in SLICES
    )
    return (
        logger("nssf")
        + "nssf:\n  sbi:\n    server:\n      - address: 127.0.0.14\n        port: 7777\n"
        + SBI_CLIENT
        + "      nsi:\n"
        + nsi
    )


def gnb(n: int) -> str:
    return (
        f"mcc: '999'\nmnc: '70'\nnci: '0x0000000{n}0'\nidLength: 32\ntac: 1\n"
        f"linkIp: 10.1{n}.1.2\nngapIp: 10.200.0.1{n}\ngtpIp: 10.1{n}.2.1\n"
        f"amfConfigs:\n  - address: 10.200.0.1\n    port: 38412\n"
        f"slices:\n  - sst: {n}\n    sd: {n}\nignoreStreamIds: true\n"
    )


def ue(n: int) -> str:
    return (
        f"supi: 'imsi-99970000000000{n}'\nmcc: '999'\nmnc: '70'\nprotectionScheme: 0\n"
        "homeNetworkPublicKey: '5a8d38864820197c3394b92613b20b91633cbd897119273bf8e4a6f4eec0a650'\n"
        "homeNetworkPublicKeyId: 1\nroutingIndicator: '0000'\n"
        f"key: '{KEY}'\nop: '{OPC}'\nopType: 'OPC'\namf: '8000'\n"
        f"imei: '35693803564380{n}'\nimeiSv: '437081612581615{n}'\n"
        "tunNetmask: '255.255.255.0'\n"
        f"gnbSearchList:\n  - 10.1{n}.1.2\n"
        "uacAic:\n  mps: false\n  mcs: false\n"
        "uacAcc:\n  normalClass: 0\n  class11: false\n  class12: false\n  class13: false\n"
        "  class14: false\n  class15: false\n"
        f"sessions:\n  - type: 'IPv4'\n    apn: '{DNN[n]}'\n    slice:\n      sst: {n}\n"
        f"      sd: {n}\n"
        f"configured-nssai:\n  - sst: {n}\n    sd: {n}\n"
        f"default-nssai:\n  - sst: {n}\n    sd: {n}\n"
        "integrity:\n  IA1: true\n  IA2: true\n  IA3: true\n"
        "ciphering:\n  EA1: true\n  EA2: true\n  EA3: true\n"
        "integrityMaxRate:\n  uplink: 'full'\n  downlink: 'full'\n"
    )


def prometheus() -> str:
    jobs = [
        ("open5gs-amf", ["127.0.0.5:9090"]),
        ("open5gs-smf", ["127.0.0.4:9090"]),
        ("open5gs-upf", [f"10.200.0.3{n}:9090" for n in SLICES]),
        ("nexus-lab", ["127.0.0.1:9200"]),
        ("node", ["127.0.0.1:9100"]),
        ("process", ["127.0.0.1:9256"]),
    ]
    body = "global:\n  scrape_interval: 2s\n  evaluation_interval: 2s\nscrape_configs:\n"
    for name, targets in jobs:
        quoted = ", ".join(f'"{t}"' for t in targets)
        body += f"  - job_name: {name}\n    static_configs: [{{ targets: [{quoted}] }}]\n"
    return body


def subscribers() -> None:
    gbps = {"value": 1, "unit": 3}
    ambr = {"downlink": gbps, "uplink": gbps}
    docs = []
    for n in SLICES:
        session = {
            "name": DNN[n],
            "type": 1,
            "qos": {
                "index": 9,
                "arp": {
                    "priority_level": 8,
                    "pre_emption_capability": 1,
                    "pre_emption_vulnerability": 1,
                },
            },
            "ambr": ambr,
        }
        docs.append(
            {
                "schema_version": 1,
                "imsi": f"99970000000000{n}",
                "msisdn": [],
                "security": {"k": KEY, "opc": OPC, "amf": "8000"},
                "ambr": ambr,
                "slice": [
                    {"sst": n, "sd": f"00000{n}", "default_indicator": True, "session": [session]}
                ],
                "access_restriction_data": 32,
                "subscriber_status": 0,
                "network_access_mode": 0,
                "subscribed_rau_tau_timer": 12,
            }
        )
    script = (
        f"for (const d of {json.dumps(docs)}) "
        "db.subscribers.updateOne({imsi: d.imsi}, {$set: d}, {upsert: true});"
        "print('subscribers: ' + db.subscribers.countDocuments())"
    )
    subprocess.run(["mongosh", "--quiet", "open5gs", "--eval", script], check=True)


def main() -> None:
    ETC.mkdir(parents=True, exist_ok=True)
    Path(LOG).mkdir(parents=True, exist_ok=True)
    files = {"amf.yaml": amf(), "smf.yaml": smf(), "nssf.yaml": nssf()}
    files["prometheus.yml"] = prometheus()
    for n in SLICES:
        files |= {f"upf{n}.yaml": upf(n), f"gnb{n}.yaml": gnb(n), f"ue{n}.yaml": ue(n)}
    for name, text in files.items():
        (ETC / name).write_text(text, encoding="utf-8")
    subscribers()
    print(f"wrote {len(files)} config files to {ETC}")


if __name__ == "__main__":
    main()
