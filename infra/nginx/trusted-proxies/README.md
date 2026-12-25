# Optional upstream HTTPS proxy trust

Leave this directory without `.conf` files when nginx receives visitors directly.
If a separate HTTPS proxy sits immediately in front of nginx, create a `.conf` file
containing only its exact source IP or narrowly scoped CIDR, for example:

    set_real_ip_from 192.0.2.10;

The upstream proxy must append the actual TCP client address to `X-Forwarded-For`
and prevent direct traffic from reaching nginx. Nginx then resolves the rightmost
untrusted address and sends a fresh single-address header to the API. Never trust
`0.0.0.0/0`, a whole Docker network, or arbitrary caller-supplied headers.
