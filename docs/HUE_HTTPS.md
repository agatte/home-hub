# Hue HTTPS migration

HomeHub uses one local Hue Bridge for v1 lights, CLIP v2 resources and the
EventStream. Each connection uses TLS 1.2 or newer. Keep the existing
`HUE_BRIDGE_IP` and `HUE_USERNAME` in the private service configuration.
The address must be a bare IPv4 address on a private network (10/8,
172.16/12 or 192.168/16). The connection goes directly to TCP 443.
No hosts-file edit, system trust change, new key, pairing, Internet lookup
or HTTP fallback is needed.

## Before changing the running service

Use the existing approved deployment procedure. When the selected source
and service environment are available, run this read-only preflight from
the repository root **before restarting the backend**. It contacts the
configured bridge, so use it only with permission for that host and read.

```sh
./venv/bin/python -B -m scripts.check_hue_https
```

A successful check returns zero after confirming the signed bridge ID,
checking the existing key, reading explicit on/off values for lights 1
through 6 and finding distinct v2 mappings for each. Extra lights may lack
a v1 reference. All v2 lights must have unique, canonical, nonzero UUIDs.
The check then opens the authenticated event stream. It uses GET only.
It sends no light command, registers
no application, saves no ID and prints no credentials or device data.
It proves the bridge could serve those reads at that moment. It cannot
prove physical light output, event delivery or the new gradient behavior.

On failure (1) or cancellation (130), leave the running service in place.
Check the local address, device clock, firmware, bridge reachability,
existing application authorization and inventory. Run the same check again
after correcting the cause. Keep any credential or identity review local.
Do not enable HTTP or replace a certificate to get past a failed check.
Deployment tooling should stop before restart on a failed migration check.
This check runs separately from `scripts/deploy.sh`.

Both the preflight and runtime require HTTP 200 and the media type
`text/event-stream`. The preflight allows ten seconds for the stream
handshake. Runtime allows 90 seconds for the handshake and 90 seconds
between lines. Rejected, silent or cancelled streams restore regular
v1 polling.

## How identity is confirmed

- On a new installation, HomeHub accepts only a chain to the two bundled
  Hue roots. A certificate-only connection with no HTTP data learns a
  16-hex bridge ID from the signed subject common name. To specify the ID
  independently before first use, set optional `HUE_BRIDGE_ID` to the ID
  from the trusted Hue app. The supplied ID skips automatic learning.
- For every HTTP connection HomeHub verifies the chain, validity, TLS host
  name and exact subject common name using the ID. Older certificates with
  only a common name work. Conflicting DNS alternate names or a conflicting
  common name fail. Network routing continues to use the configured IPv4
  address. Proxies, ambient CA stores and redirects are excluded.
- Before sending the application key, the v1 client checks that the
  bridge's HTTPS configuration reports the same ID. After a successful
  authorized light inventory read, normal service startup creates
  `data/hue-bridge-id` once. It contains only the confirmed ID and belongs
  with the private service data. V2 and the event stream reuse that identity.
  An unreadable, malformed or conflicting file blocks the connection.
- Certificate renewal under a supported root with the same identity works
  automatically. A replacement bridge requires deliberate review. Confirm
  its ID and application authorization independently. Have the owner retain
  the previous ID file under a different private name, update any configured
  ID and address, then repeat the preflight before restarting. Keep the old
  configuration and ID together for recovery. A changed IP alone does not
  justify changing the registered ID.

First-use discovery authenticates a Hue device at the selected address.
Sites that need to distinguish between several genuine bridges before
sending any key should configure the expected ID before the first read.
An older self-signed device or an incomplete certificate chain cannot be
enrolled. Check vendor firmware and current trust guidance separately.

## Maintenance and verification

Philips Hue announced the [HTTPS requirement](https://developers.meethue.com/)
and describes [bridge certificate validation](https://developers.meethue.com/develop/application-design-guidance/using-https/)
in its developer guide (account required). The public certificates in
`backend/services/hue_bridge_roots.py` match both the
[OpenHue copy](https://github.com/openhue/openhue-go/blob/main/certs.go)
and the [openHAB copy](https://github.com/openhab/openhab-addons/blob/main/bundles/org.openhab.binding.hue/src/main/resources/huebridge_cacert.pem).
The original Philips Hue root expires in January 2038. The Signify Hue
Root CA 01 expires in December 2050. Review any new anchors against vendor
guidance and independent copies before updating the fingerprint tests.
Never import a root from the bridge itself.

The v1 adapter keeps the existing nested per-lamp acknowledgement shape.
One requested mutation means one PUT. An ambiguous response may indicate
partial application. No transport retry or claim of physical completion
follows. The HTTP logger guards run for standalone checks as well as service
startup. Retest the [HTTPcore SNI extension](https://www.encode.io/httpcore/extensions/#sni_hostname),
[Python TLS hooks](https://docs.python.org/3/library/ssl.html#ssl.SSLContext.sslsocket_class)
and privacy filters on dependency changes.

Run the synthetic loopback proof and logging checks from a test checkout.
The certificate fixtures use the OpenSSL 3 command-line tool only in tests.

```sh
python -B -m pytest --noconftest -q tests/test_hue_https.py tests/test_hue_logging_privacy.py tests/test_hue_httpx_logging_privacy.py tests/test_hue_sentry_telemetry_privacy.py
```
