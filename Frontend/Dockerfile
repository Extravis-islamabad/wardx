# PAMX web console: build with Node, serve the static bundle with nginx,
# which also proxies /api to the backend so the browser sees one origin.
# The desktop client, for people to download from the console. .NET Framework, built on Linux.
FROM mcr.microsoft.com/dotnet/sdk:10.0-alpine AS desktop
WORKDIR /src
COPY clients/desktop-client ./
RUN dotnet build PAMX.csproj -c Release -o /out -nologo -v quiet

FROM node:20-alpine AS build
WORKDIR /src
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY . .
RUN npm run build
# For people to download from the console (Security, "Connected apps").
RUN apk add --no-cache zip && mkdir dist/downloads \
    && cd clients/browser-extension && zip -qr /src/dist/downloads/pamx-browser-extension.zip . -x 'tests/*'
COPY --from=desktop /out/PAMX.exe dist/downloads/PAMX.exe

FROM nginx:1.27-alpine
COPY docker/nginx.conf.template /etc/nginx/templates/default.conf.template
COPY --from=build /src/dist /usr/share/nginx/html
# Upstream for /api; override with the backend's address.
ENV WARDX_API_UPSTREAM=http://api:8741 \
    WARDX_DESKTOP_UPSTREAM=http://gateway:8742
EXPOSE 80
HEALTHCHECK --interval=15s --timeout=5s --retries=5 CMD wget -qO- http://127.0.0.1/healthz >/dev/null || exit 1
