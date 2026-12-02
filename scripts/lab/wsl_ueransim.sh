#!/usr/bin/env bash
# Build UERANSIM and write the UE credentials for the Open5GS lab (WSL). Safe to re-run.
set -eu
sudo apt install -y make gcc g++ libsctp-dev lksctp-tools iproute2 cmake git
[ -d "$HOME/UERANSIM" ] || git clone https://github.com/aligungr/UERANSIM "$HOME/UERANSIM"
cd "$HOME/UERANSIM"
make -j"$(nproc)"
cp -n config/open5gs-ue.yaml config/open5gs-ue.yaml.orig
sed -i "s/^supi:.*/supi: 'imsi-999700000000001'/" config/open5gs-ue.yaml
sed -i "s/^\( *\)key:.*/\1key: '465B5CE8B199B49FAA5F0A2EE238A6BC'/" config/open5gs-ue.yaml
sed -i "s/^\( *\)op:.*/\1op: 'E8ED289DEBA952E4283B54E88E6183CA'/" config/open5gs-ue.yaml
echo "Built. Start the gNB:  ~/UERANSIM/build/nr-gnb -c ~/UERANSIM/config/open5gs-gnb.yaml"
echo "Start the UE (sudo):   sudo ~/UERANSIM/build/nr-ue -c ~/UERANSIM/config/open5gs-ue.yaml"
