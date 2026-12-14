# Frontend (build tĩnh) + Caddy: phục vụ SPA, tự cấp HTTPS và chuyển /api tới backend.
# Build từ thư mục gốc repo:  docker build -f Docker/web.Dockerfile -t alosm-web .

# ---- Stage 1: build frontend ----
FROM node:22-alpine AS build

WORKDIR /app
COPY src/frontend/package.json src/frontend/package-lock.json ./
RUN npm ci

COPY src/frontend/ ./

# Cùng origin với backend (Caddy chuyển tiếp /api), nên không cần URL tuyệt đối và không cần CORS.
# VITE_* nằm trong bundle của trình duyệt: chỉ truyền giá trị công khai (key Maptiles giới hạn theo referrer).
ARG VITE_API_BASE_URL=/api/v1
ARG VITE_GOONG_MAPTILES_KEY=
ENV VITE_API_MODE=http \
    VITE_API_BASE_URL=${VITE_API_BASE_URL} \
    VITE_GOONG_MAPTILES_KEY=${VITE_GOONG_MAPTILES_KEY}
RUN npm run build

# ---- Stage 2: Caddy ----
FROM caddy:2-alpine

COPY Docker/Caddyfile /etc/caddy/Caddyfile
COPY --from=build /app/dist /srv

EXPOSE 80 443
