# Local custom-CA staging area

This directory is a local convenience location for a public PEM-encoded enterprise or antivirus
TLS-inspection root. Certificate files are excluded from both Git and the ordinary Docker build
context. No Dockerfile copies this directory.

On an inspected network, pass the certificate explicitly as a BuildKit secret:

```bash
export AURUM_BUILD_CA_FILE=/absolute/path/to/public-inspection-root.crt
docker compose \
  -f docker-compose.yml \
  -f docker-compose.custom-build-ca.yml \
  build
```

The secret exists only for dependency installation and is not added to an image layer. Default
builds use the standard public CA bundles. Never disable TLS verification.

Runtime custom trust is separate and opt-in. If an authorized provider requires it, the operator
must supply a combined public-plus-enterprise CA bundle through
`docker-compose.custom-runtime-ca.yml`. Do not use a lone inspection root as `SSL_CERT_FILE`,
because that would replace the public trust set.

Never place private keys, client certificates, credentials, or private certificate material here.
