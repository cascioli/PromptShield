FROM node:24-alpine AS interfaccia
WORKDIR /interfaccia
COPY interfaccia/package.json interfaccia/package-lock.json ./
RUN npm ci
COPY interfaccia/ ./
RUN npm run build

FROM caddy:2.11-alpine
COPY caddy/Caddyfile /etc/caddy/Caddyfile
COPY --from=interfaccia /interfaccia/dist /srv
