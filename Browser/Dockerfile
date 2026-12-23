# Chromium for the web launcher: one throwaway browser per session, drawn over VNC to guacd.
# Rebuild it now and then for Chromium's security fixes:
#   docker compose build --pull --no-cache browser && docker compose up -d browser
FROM debian:trixie-slim

RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      chromium chromium-sandbox- tigervnc-standalone-server tigervnc-tools \
      matchbox-window-manager x11-xkb-utils xkb-data python3 ca-certificates \
      fonts-liberation fonts-noto-core \
 && rm -rf /var/lib/apt/lists/* \
 && useradd --system --uid 10002 --create-home browser

COPY policies.json /etc/chromium/policies/managed/pamx.json
COPY pamx_browser /app/pamx_browser

USER browser
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
EXPOSE 4823
CMD ["python3", "-m", "pamx_browser"]
