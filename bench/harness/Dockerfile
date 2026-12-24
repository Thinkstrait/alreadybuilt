# Clean environment for one benchmark run. Change versions only between benchmark versions.
FROM node:22-bookworm
ARG CC_VERSION=2.1.358
# Behind a TLS-inspecting proxy, pass the CA with --secret id=ca,src=<bundle>. It is not kept in the image.
RUN --mount=type=secret,id=ca \
    if [ -s /run/secrets/ca ]; then export NODE_EXTRA_CA_CERTS=/run/secrets/ca; fi; \
    npm install -g "@anthropic-ai/claude-code@${CC_VERSION}" && claude --version
# bypassPermissions is refused for root, so runs use an unprivileged user.
USER node
WORKDIR /home/node/work
