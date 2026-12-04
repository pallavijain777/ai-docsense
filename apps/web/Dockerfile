# syntax=docker/dockerfile:1
# AI DocSense web image (Next.js standalone server). Build from the repo root:
#   docker build -f apps/web/Dockerfile -t docsense-web .
# Behind an HTTPS-inspecting antivirus or proxy, pass a CA bundle for the build only (not kept in the image):
#   docker build --secret id=ca,src=path/to/ca-bundle.pem ...
FROM node:20-alpine AS build
# Not /app: a project root named /app collides with our /app route and Next builds / from the wrong page.
WORKDIR /srv/web
ENV NEXT_TELEMETRY_DISABLED=1
COPY apps/web/package.json apps/web/pnpm-lock.yaml ./
RUN --mount=type=secret,id=ca,required=false \
    if [ -f /run/secrets/ca ]; then export NODE_EXTRA_CA_CERTS=/run/secrets/ca; fi; \
    npm install -g pnpm@10.34.5 && pnpm install --frozen-lockfile
COPY apps/web ./
# The API runs as a sidecar in the same replica, reachable on localhost.
ENV DOCSENSE_API_URL=http://127.0.0.1:8000
RUN pnpm build

FROM node:20-alpine
# Not /app: a project root named /app collides with our /app route and Next builds / from the wrong page.
WORKDIR /srv/web
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 PORT=3000 HOSTNAME=0.0.0.0
COPY --from=build --chown=node:node /srv/web/.next/standalone ./
COPY --from=build --chown=node:node /srv/web/.next/static ./.next/static
USER node
EXPOSE 3000
CMD ["node", "server.js"]
