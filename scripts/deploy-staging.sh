#!/usr/bin/env bash
# Chạy TRÊN máy EC2 (qua AWS Systems Manager Run Command). Xem docs/DEPLOY_AWS.md.
#
# Việc script làm: lấy cấu hình từ SSM Parameter Store -> ghi .env.production (chmod 600),
# kéo image, chạy migration, khởi động stack, kiểm tra health. Không in giá trị bí mật.
#
# Rollback: chạy lại với IMAGE_TAG=<sha cũ>.
set -euo pipefail

AWS_REGION="${AWS_REGION:-ap-southeast-1}"
PARAM_PATH="${PARAM_PATH:-/alosm/staging/app}"
GHCR_PARAMETER="${GHCR_PARAMETER:-/alosm/staging/ghcr/token}"
GHCR_USERNAME="${GHCR_USERNAME:?GHCR_USERNAME chưa được đặt}"
IMAGE_NAME="${IMAGE_NAME:?IMAGE_NAME chưa được đặt}"
IMAGE_TAG="${IMAGE_TAG:?IMAGE_TAG chưa được đặt}"
PUBLIC_HOSTNAME="${PUBLIC_HOSTNAME:?PUBLIC_HOSTNAME chưa được đặt}"
DEPLOY_DIR="${DEPLOY_DIR:-/opt/alosm}"
COMPOSE_FILE="${DEPLOY_DIR}/docker-compose.staging.yml"
ENV_FILE="${DEPLOY_DIR}/.env.production"
COMPOSE_ENV_FILE="${DEPLOY_DIR}/.env"

# Biến bắt buộc cho luồng voice + đặt xe. Thiếu biến nào thì dừng và nêu TÊN biến (không in giá trị).
REQUIRED_KEYS=(
  DATABASE_URL
  QUOTE_SIGNING_KEY
  FIELD_ENCRYPTION_KEY
  LIVEKIT_URL
  LIVEKIT_API_KEY
  LIVEKIT_API_SECRET
  BLAZE_API_BASE_URL
  BLAZE_API_TOKEN
  GROQ_API_KEY
)

install -d -m 700 "${DEPLOY_DIR}"

env_tmp="$(mktemp "${DEPLOY_DIR}/.env.production.XXXXXX")"
trap 'rm -f "${env_tmp}"' EXIT

# Mỗi tham số SSM /alosm/staging/app/<TÊN_BIẾN> trở thành một dòng <TÊN_BIẾN>=<giá trị>.
aws --region "${AWS_REGION}" ssm get-parameters-by-path \
  --path "${PARAM_PATH}" \
  --recursive \
  --with-decryption \
  --query "Parameters[].[Name,Value]" \
  --output text |
  while IFS="$(printf '\t')" read -r parameter_name parameter_value; do
    [ -n "${parameter_name}" ] || continue
    printf '%s=%s\n' "${parameter_name##*/}" "${parameter_value}"
  done > "${env_tmp}"

missing=()
for key in "${REQUIRED_KEYS[@]}"; do
  grep -qE "^${key}=.+$" "${env_tmp}" || missing+=("${key}")
done
if [ "${#missing[@]}" -gt 0 ]; then
  echo "Thiếu biến trong SSM ${PARAM_PATH}: ${missing[*]}" >&2
  exit 1
fi

install -m 600 "${env_tmp}" "${ENV_FILE}"

# File .env cạnh file compose: các biến thay thế ${...} trong compose.
umask 077
{
  printf 'IMAGE_NAME=%s\n' "${IMAGE_NAME}"
  printf 'IMAGE_TAG=%s\n' "${IMAGE_TAG}"
  printf 'PUBLIC_HOSTNAME=%s\n' "${PUBLIC_HOSTNAME}"
  printf 'DEPLOY_DIR=%s\n' "${DEPLOY_DIR}"
} > "${COMPOSE_ENV_FILE}"

ghcr_token="$(aws --region "${AWS_REGION}" ssm get-parameter \
  --name "${GHCR_PARAMETER}" \
  --with-decryption \
  --query 'Parameter.Value' \
  --output text)"
printf '%s' "${ghcr_token}" |
  docker login ghcr.io --username "${GHCR_USERNAME}" --password-stdin >/dev/null

compose=(docker compose --project-directory "${DEPLOY_DIR}" -f "${COMPOSE_FILE}")

"${compose[@]}" pull

# Migration chạy trước khi đổi code. Nếu migration lỗi thì dừng, stack cũ vẫn chạy.
"${compose[@]}" run --rm --no-deps backend alembic upgrade head

"${compose[@]}" up -d --remove-orphans
docker logout ghcr.io >/dev/null

# Kiểm tra health ngay trong container backend. Không dùng curl qua Caddy vì với tên miền thật Caddy
# chuyển HTTP sang HTTPS (mã 308), curl --fail sẽ coi đó là thành công dù backend đang chết.
for attempt in $(seq 1 30); do
  if "${compose[@]}" exec -T backend python -c \
      "import urllib.request; urllib.request.urlopen('http://localhost:8000/health', timeout=5)" >/dev/null 2>&1; then
    echo "Backend khỏe sau ${attempt} lần thử"
    "${compose[@]}" ps
    echo "Kiểm tra HTTPS từ ngoài: curl https://${PUBLIC_HOSTNAME}/health"
    exit 0
  fi
  sleep 5
done

echo "Health check thất bại; log gần nhất:" >&2
"${compose[@]}" ps >&2 || true
"${compose[@]}" logs --tail 60 backend voice-worker web >&2 || true
exit 1
