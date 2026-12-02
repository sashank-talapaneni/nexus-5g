"""Add the public test subscriber to Open5GS MongoDB (run inside WSL; needs pymongo and mongod)."""

from pymongo import MongoClient

IMSI = "999700000000001"
KEY = "465B5CE8B199B49FAA5F0A2EE238A6BC"
OPC = "E8ED289DEBA952E4283B54E88E6183CA"

ambr = {"downlink": {"value": 1, "unit": 3}, "uplink": {"value": 1, "unit": 3}}
doc = {
    "schema_version": 1,
    "imsi": IMSI,
    "msisdn": [],
    "imeisv": "4370816125816151",
    "mme_host": [],
    "mme_realm": [],
    "purge_flag": [],
    "security": {"k": KEY, "opc": OPC, "amf": "8000", "sqn": 0},
    "ambr": ambr,
    "slice": [
        {
            "sst": 1,
            "default_indicator": True,
            "session": [
                {
                    "name": "internet",
                    "type": 3,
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
            ],
        }
    ],
    "access_restriction_data": 32,
    "subscriber_status": 0,
    "network_access_mode": 0,
    "subscribed_rau_tau_timer": 12,
    "__v": 0,
}
res = MongoClient("mongodb://localhost")["open5gs"].subscribers.update_one(
    {"imsi": IMSI}, {"$set": doc}, upsert=True
)
print("subscriber", IMSI, "created" if res.upserted_id else "updated")
