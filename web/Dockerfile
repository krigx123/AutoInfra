# AutoInfra web app (Next.js 15, standalone server). Build from the repository root:
#   docker build -f web/Dockerfile -t autoinfra-web .
# The browser only talks to this server; /api/* is forwarded to FastAPI at AUTOINFRA_API_URL.

FROM node:20-bookworm-slim AS deps
WORKDIR /app
COPY web/package.json web/package-lock.json ./
RUN --mount=type=secret,id=ca,required=false \
    if [ -f /run/secrets/ca ]; then export NODE_EXTRA_CA_CERTS=/run/secrets/ca; fi; \
    npm ci --no-audit --no-fund

FROM node:20-bookworm-slim AS build
WORKDIR /app
ENV NEXT_TELEMETRY_DISABLED=1 NEXT_OUTPUT=standalone
# Next.js writes the /api rewrite target into the build. A placeholder is built in and replaced with
# the real backend address when the container starts (web/docker-entrypoint.sh), so one image works
# with Docker Compose, Render or any other host.
ENV AUTOINFRA_API_URL=http://autoinfra-api-url.invalid:9
COPY --from=deps /app/node_modules ./node_modules
COPY web/ ./
RUN npm run build

FROM node:20-bookworm-slim AS run
WORKDIR /app
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 HOSTNAME=0.0.0.0 PORT=3000
# The entrypoint rewrites files in place (sed -i needs to write next to them).
RUN chown node:node /app
COPY --from=build --chown=node:node /app/.next/standalone ./
COPY --from=build --chown=node:node /app/.next/static ./.next/static
COPY --chown=node:node web/docker-entrypoint.sh /usr/local/bin/docker-entrypoint.sh
# Strip CR in case the file was checked out with Windows line endings.
RUN sed -i 's/\r$//' /usr/local/bin/docker-entrypoint.sh
USER node
EXPOSE 3000
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD node -e "fetch('http://127.0.0.1:'+(process.env.PORT||3000)+'/login').then(r=>process.exit(r.ok?0:1)).catch(()=>process.exit(1))"
ENTRYPOINT ["sh", "/usr/local/bin/docker-entrypoint.sh"]
