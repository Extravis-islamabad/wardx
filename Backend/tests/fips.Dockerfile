# The FIPS image with the repository in it, to run the tests on the validated module. From the
# repository's root: docker build -f Backend/tests/fips.Dockerfile --build-arg IMAGE=... .
ARG IMAGE
FROM ${IMAGE}
USER root
WORKDIR /pamx/Backend
COPY . /pamx
RUN pip install -q -r requirements-dev.txt && chown -R wardx:wardx /pamx
USER wardx
ENV HOME=/tmp WARDX_ENVIRONMENT=test
ENTRYPOINT []
CMD ["python", "-m", "pytest", "-q", "-p", "no:cacheprovider"]
