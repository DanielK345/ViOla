#!/usr/bin/env bash
# Nạp cấu hình từ một file KEY=VALUE LOCAL lên AWS SSM Parameter Store (SecureString).
# Chạy trên máy của bạn, đã đăng nhập AWS CLI. Xem docs/DEPLOY_AWS.md, mục 6.
#
#   scripts/aws-put-ssm-params.sh /path/to/staging.env [/alosm/staging/app]
#
# File chỉ nằm trên máy bạn; KHÔNG commit nó. Dòng trống, dòng bắt đầu bằng # và biến có giá trị rỗng bị bỏ qua.
# Script không in giá trị. Lưu ý: giá trị đi qua tham số dòng lệnh của `aws`, nên chỉ chạy trên máy bạn tin cậy.
set -euo pipefail

env_file="${1:?Cách dùng: $0 <file.env> [tiền-tố-SSM]}"
prefix="${2:-/alosm/staging/app}"
region="${AWS_REGION:-ap-southeast-1}"

[ -f "${env_file}" ] || { echo "Không thấy file: ${env_file}" >&2; exit 1; }

count=0
while IFS= read -r line || [ -n "${line}" ]; do
  line="${line%$'\r'}"
  case "${line}" in ''|'#'*) continue ;; esac
  key="${line%%=*}"
  value="${line#*=}"
  [[ "${key}" =~ ^[A-Z][A-Z0-9_]*$ ]] || { echo "Bỏ qua dòng không hợp lệ (tên biến: '${key}')" >&2; continue; }
  [ -n "${value}" ] || { echo "Bỏ qua ${key}: giá trị rỗng" >&2; continue; }
  aws --region "${region}" ssm put-parameter \
    --name "${prefix}/${key}" \
    --type SecureString \
    --value "${value}" \
    --overwrite >/dev/null
  echo "đã nạp ${prefix}/${key}"
  count=$((count + 1))
done < "${env_file}"

echo "Xong: ${count} tham số."
