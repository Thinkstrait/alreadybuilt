# License scanner. Runs without network access.
FROM python:3.12-bookworm
# Behind a TLS-inspecting proxy, pass the CA with --secret id=ca,src=<bundle>. It is not kept in the image.
RUN --mount=type=secret,id=ca \
    if [ -s /run/secrets/ca ]; then export PIP_CERT=/run/secrets/ca; fi; \
    pip install --no-cache-dir "scancode-toolkit[full]==33.0.0"
USER nobody
