#!/bin/sh
set -eu

# A container binds to 0.0.0.0, which PageGlyph refuses without a token.
# Generate one on first start if the user did not provide a secret.  It is
# printed once to stderr and stored in /data so restarts keep the same token.
if [ -z "${PAGEGLYPH_SERVER__API_TOKEN:-}" ]; then
  if [ -s /data/api-token ]; then
    PAGEGLYPH_SERVER__API_TOKEN="$(cat /data/api-token)"
  else
    PAGEGLYPH_SERVER__API_TOKEN="$(python -c 'import secrets; print(secrets.token_urlsafe(24))')"
    printf '%s\n' "$PAGEGLYPH_SERVER__API_TOKEN" > /data/api-token
    chmod 600 /data/api-token
  fi
  export PAGEGLYPH_SERVER__API_TOKEN
  printf '\nPageGlyph API token: %s\n' "$PAGEGLYPH_SERVER__API_TOKEN" >&2
  printf 'Set this token in the extension options for non-loopback access.\n\n' >&2
fi

exec "$@"
