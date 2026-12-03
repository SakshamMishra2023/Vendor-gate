#!/usr/bin/env bash
# Google Compute Engine VM Startup Script for VendorGate
set -euo pipefail

echo "=== Starting VendorGate VM Provisioning ==="

# 1. Update OS and install Docker & Docker Compose plugin
apt-get update
apt-get install -y ca-certificates curl gnupg lsb-release git

install -m 0755 -d /etc/apt/keyrings
curl -fsSL https://download.docker.com/linux/ubuntu/gpg | gpg --dearmor -o /etc/apt/keyrings/docker.gpg
chmod a+r /etc/apt/keyrings/docker.gpg

echo \
  "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.gpg] https://download.docker.com/linux/ubuntu \
  $(lsb_release -cs) stable" | tee /etc/apt/sources.list.d/docker.list > /dev/null

apt-get update
apt-get install -y docker-ce docker-ce-cli containerd.io docker-compose-plugin

systemctl enable docker
systemctl start docker

# 2. Setup deploy directory
DEPLOY_DIR="/opt/vendorgate"
mkdir -p "${DEPLOY_DIR}"
cd "${DEPLOY_DIR}"

# 3. Pull or copy project artifacts and run docker compose
# Note: Place your verified .env file in /opt/vendorgate/.env before starting
if [ -f "docker-compose.yml" ]; then
    echo "Starting containers via Docker Compose..."
    docker compose up -d --build
fi

echo "=== VendorGate VM Provisioning Complete ==="
