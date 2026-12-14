#!/usr/bin/env bash
# Chạy MỘT LẦN trên máy EC2 mới (Amazon Linux 2023) với quyền root: dán vào "User data" khi tạo máy,
# hoặc chạy qua SSM Session Manager. Cài Docker + Docker Compose plugin và tạo thư mục triển khai.
# AWS CLI v2 và SSM Agent đã có sẵn trên Amazon Linux 2023. Xem docs/DEPLOY_AWS.md, mục 4.
set -euo pipefail

COMPOSE_VERSION="${COMPOSE_VERSION:-v2.29.7}"
DEPLOY_DIR="${DEPLOY_DIR:-/opt/alosm}"

dnf install -y docker
systemctl enable --now docker

# Docker Compose plugin (Amazon Linux không có gói riêng). Kiểm tra checksum trước khi cài.
arch="$(uname -m)"
base="https://github.com/docker/compose/releases/download/${COMPOSE_VERSION}"
install -d /usr/local/lib/docker/cli-plugins
curl -fsSL "${base}/docker-compose-linux-${arch}" -o /tmp/docker-compose
curl -fsSL "${base}/docker-compose-linux-${arch}.sha256" -o /tmp/docker-compose.sha256
(cd /tmp && echo "$(cut -d' ' -f1 docker-compose.sha256)  docker-compose" | sha256sum -c -)
install -m 755 /tmp/docker-compose /usr/local/lib/docker/cli-plugins/docker-compose
rm -f /tmp/docker-compose /tmp/docker-compose.sha256

# Giới hạn dung lượng log của container để đĩa không đầy.
cat > /etc/docker/daemon.json <<'JSON'
{ "log-driver": "json-file", "log-opts": { "max-size": "20m", "max-file": "5" } }
JSON
systemctl restart docker

install -d -m 700 "${DEPLOY_DIR}"

# Swap 2 GiB: máy nhỏ (RAM 2 GiB) tránh bị OOM khi kéo image và khởi động worker.
if ! swapon --show | grep -q /swapfile; then
  dd if=/dev/zero of=/swapfile bs=1M count=2048 status=none
  chmod 600 /swapfile
  mkswap /swapfile >/dev/null
  swapon /swapfile
  echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi

docker --version
docker compose version
echo "Bootstrap xong. Tiếp theo: nạp cấu hình lên SSM rồi chạy workflow deploy."
