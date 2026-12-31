# 2. Network and firewall

Two connections are needed, and nothing else:

| From | To | Port | Why |
|---|---|---|---|
| The server running the service | The photo source | TCP 445 (SMB) | Read photos while the source is online |
| The tablet | The server running the service | TCP 8099 (or the port you choose) | Load the slideshow page and photos |

## If the server and the source are on different networks

Home networks are often split into segments, for example a trusted LAN for computers and a separate network for servers or smart-home devices. Many firewalls block traffic from the server segment into the LAN by default, which is the right default.

In that case, add **one narrow rule** instead of opening the LAN:

- **Source:** the server's address only
- **Destination:** the photo source's address only
- **Protocol and port:** TCP 445 only

Everything else from the server to the LAN stays blocked.

To check from the server that the rule works, while the source is on:

```sh
timeout 3 bash -c 'echo > /dev/tcp/<source-address>/445' && echo reachable || echo blocked
```

## The page

The page and photos are served over plain HTTP without a login, which is fine inside your home but not on the internet:

- Bind the port to the server's LAN address (see `compose.example.yaml`), not to `0.0.0.0` on a machine that is reachable from outside.
- Do not forward the port on your router.
- If you prefer HTTPS and a host name, route it through your existing reverse proxy with an IP allow list for your home networks.

Next: [3. Install and verify](3-install.md)
