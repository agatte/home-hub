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
It sends no light command, registers no application, saves no ID and
prints no credentials or device data.
It proves the bridge could serve those reads at that moment. It cannot
prove physical light output, event delivery or the new gradient behavior.

On failure (1) or cancellation (130), leave the running service in place.
Check the local address, device clock, firmware, bridge reachability,
existing application authorization and inventory. Run the same check again
after correcting the cause. Keep any credential or identity review local.
Do not enable HTTP or replace a certificate to get past a failed check.
Deployment tooling should stop before restart on a failed migration check.
This check runs separately from `scripts/deploy.sh`.

If the service starts without a verified connection, lamp discovery
remains unavailable. Dashboard **Refresh** reads from an established
connection. It cannot complete startup for the service. Correct the cause
and rerun the read-only preflight before an approved service restart.
A temporary outage after a successful start can recover on later reads.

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

## Bedroom Gradient

Pair the lamp with the existing Bridge in Hue. On the direct HomeHub owner
page, open **Control** or **Settings → Overview → Hue lights**. HomeHub
checks for newly paired lights when the screen opens, on reconnect and
every 15 seconds while visible. **Refresh** requests another read.

1. Select **Add to Bedroom** beside the intended lamp. If several names
   match, compare the displayed Hue numbers. A name alone never grants
   control. There is one Bedroom Gradient role.
2. Open **Bedroom → Colors**. Pick **Solid** or **Gradient**. For a gradient,
   choose a palette or edit the numbered colors with the picker or a
   six-digit hex value. Use **Reverse** to change direction. The editor
   accepts two to five stops within the lamp's advertised limit and shows
   the blend modes supported by both HomeHub and the lamp.
3. Apply to send one native command. Power and brightness have separate
   controls. Color and brightness edits leave power alone. The preview
   approximates the color within the lamp's gamut. Readback comes from Hue.
   An accepted command alone cannot establish physical light output.
4. **Resume Auto** releases the current manual hold without forcing a light
   change. The next eligible room decision sets the light. The configured
   manual timeout also applies. A restart keeps the role and any valid
   matching hold. It does not replay the last color or power request.

**Unlink** in Settings releases local control and preserves the Hue pairing
and current light setting. The direct owner can also unlink an existing
assignment if the Bridge is down. An unavailable inventory can only supply
a local unlink action. An unreadable assignment stays protected. A new
device with an old light number or name needs a fresh owner choice.

### What participates in lighting

Only a verified assignment participates. Discovery itself is read-only.
An eligible lamp needs matching v1 and v2 records, a device owner, a unique
endpoint, a usable gamut and an advertised gradient with at least two points
and interpolated blending. Other discoveries stay outside HomeHub writers.
A changed identity or capability prevents commands to that assignment.
The owner session never receives a Bridge key, serial number or hardware UUID.

Room automation starts with low indirect whites and static color pairs in
Relax and Gaming. Its maximum levels are 34, 26, 15 and 8 on the 254-step
scale for day, evening, night and late night. These are initial comfort
limits. Confirm stop order and glare from the seated and lying positions
before increasing them. Watching and Sleeping request Off subject to room
ownership and manual holds. Keep projection dark until contrast is checked.

An authorized whole-home Off includes the linked lamp as its own result.
If a newer individual command is acknowledged while the group request
waits, the older Off skips that lamp. An unconfirmed edit creates no hold,
so a pending Off can still apply. Check Hue readback after an uncertain result.
Away and Travel use the existing departure shutdown. Grouped On, desk
sliders, ScreenSync, guest presets, effect operations and learned targets
keep their original fixture sets. A native bridge scene is eligible only
when all of its declared targets belong to the fixed set.

Bridge and network changes can race the last verification. If a request
is unconfirmed, check its state before taking another action. HomeHub
does not replay an uncertain adjustment. The existing bounded Away
convergence can retry an outstanding Off only for the original assignment.
After rollout, verify polling and event delivery before reviewing the
Bridge's insecure connection warning. Other applications may still need
migration. HomeHub never changes the Bridge's connection policy.
