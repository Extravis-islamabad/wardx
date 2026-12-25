# PAMX backend: API, scheduler and SSH session gateway share this image;
# WARDX_APP_ROLE picks which one a container runs (see docker-compose.yml).
#
# With --build-arg FIPS=1 all cryptography is done by OpenSSL's FIPS 140-3 validated module
# (docs/phase1/FIPS.md).
ARG FIPS=0

FROM python:3.12-slim AS python-0

# The module must be built from exactly the validated source: 3.5.9, certificate 5586. The rest
# of OpenSSL stays Debian's, which gets security updates.
FROM python:3.12-slim AS fips-build
ADD --checksum=sha256:603f5602e2eef00d77fbd429d34dcd5822bb301757a1bc9cdb24c670f1eb859a \
    https://github.com/openssl/openssl/releases/download/openssl-3.5.9/openssl-3.5.9.tar.gz /src/
RUN apt-get update && apt-get install -y --no-install-recommends \
      build-essential perl pkg-config libssl-dev libffi-dev rustc cargo
RUN cd /src && tar xf openssl-3.5.9.tar.gz && cd openssl-3.5.9 \
 && ./Configure enable-fips && make -j"$(nproc)" && make DESTDIR=/fips install_fips \
 && find /fips -name fips.so -exec cp {} /fips.so \;
# The wheels of PyPI carry an OpenSSL of their own, without the module.
COPY requirements.txt /src/
RUN pip wheel --no-cache-dir --no-deps --no-binary cryptography --wheel-dir /wheels \
      "$(grep '^cryptography' /src/requirements.txt | cut -d' ' -f1)"

FROM python:3.12-slim AS python-1
COPY --from=fips-build /fips.so /tmp/fips.so
COPY --from=fips-build /wheels /tmp/wheels
RUN modules="$(openssl version -m | cut -d'"' -f2)" \
 && mv /tmp/fips.so "$modules/fips.so" \
 && openssl fipsinstall -module "$modules/fips.so" -out /etc/ssl/fipsmodule.cnf \
 && pip install --no-cache-dir /tmp/wheels/*.whl && rm -r /tmp/wheels
COPY docker/fips/openssl.cnf /etc/ssl/openssl.cnf
ENV WARDX_FIPS_MODE=true \
    CRYPTOGRAPHY_OPENSSL_NO_LEGACY=1

FROM python-${FIPS} AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

RUN groupadd --system --gid 10001 wardx \
 && useradd --system --uid 10001 --gid wardx --home-dir /app --shell /usr/sbin/nologin wardx

WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY --chown=wardx:wardx main.py ./
COPY --chown=wardx:wardx src ./src
COPY --chown=wardx:wardx migrations ./migrations
COPY --chown=wardx:wardx docker/entrypoint.sh /usr/local/bin/wardx-entrypoint

# /data holds recordings and the gateway host key; mount a volume there. /transfers is shared
# with guacd: files on their way to and from remote desktops.
RUN chmod 0755 /usr/local/bin/wardx-entrypoint \
 && mkdir -p /data/recordings /data/keys \
 && chown -R wardx:wardx /data && chmod 0700 /data/keys \
 && install -d -o wardx -g wardx -m 0700 /transfers

ENV WARDX_ENVIRONMENT=production \
    WARDX_APP_ROLE=api \
    WARDX_RECORDING_DIR=/data/recordings \
    WARDX_API_PORT=8741

USER wardx
VOLUME ["/data"]
EXPOSE 8741 8742 2222

HEALTHCHECK --interval=15s --timeout=5s --start-period=30s --retries=5 \
  CMD ["python", "-c", "import os,socket,sys,urllib.request as u; r=os.environ.get('WARDX_APP_ROLE','api'); p=os.environ.get('WARDX_API_PORT','8741'); g=int(os.environ.get('WARDX_GATEWAY_PORT','2222')); sys.exit(0) if r=='scheduler' else (socket.create_connection(('127.0.0.1',g),3).close() if r=='gateway' else u.urlopen(f'http://127.0.0.1:{p}/health',timeout=3))"]

ENTRYPOINT ["wardx-entrypoint"]
CMD ["python", "main.py"]
