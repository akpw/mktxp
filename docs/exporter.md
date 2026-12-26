# Prometheus Metrics Exporter (`mktxp export`)

`mktxp export` is a metrics daemon for MikroTik RouterOS devices. It connects to configured routers via the RouterOS API, collects device health and network performance counters, performs DHCP address resolution and metric enrichment, and serves Prometheus-formatted telemetry over HTTP on default port `49090`.

---

## Table of Contents
- [Quick Start](#quick-start)
- [Grafana Dashboard Integration](#grafana-dashboard-integration)
- [Configuration Reference](#configuration-reference)
  - [Minimal Router Entry](#minimal-router-entry)
  - [Canonical Template](#canonical-template)
  - [System Settings (`_mktxp.conf`)](#system-settings-_mktxpconf)
- [Wireless Client Metrics](#wireless-client-metrics)
- [Prometheus Scrape Configuration](#prometheus-scrape-configuration)
- [Multi-Target Exporter Pattern (`/probe`)](#multi-target-exporter-pattern-probe)
- [Production Daemon Deployments](#production-daemon-deployments)
  - [Docker & Docker Compose](#docker--docker-compose)
  - [Kubernetes](#kubernetes)
  - [Linux `systemd` Service](#linux-systemd-service)
  - [FreeBSD Service](#freebsd-service)
- [Companion Monitoring Stack](#companion-monitoring-stack)

---

## Quick Start

1. Start the exporter daemon:
   ```bash
   ❯ mktxp export
   ```
2. Verify metrics are being served:
   ```bash
   ❯ curl http://localhost:49090/metrics
   ```
   For container / Kubernetes liveness and readiness probes without triggering RouterOS scrapes, use `/health` (returns `200 OK` with `ok`):
   ```bash
   ❯ curl http://localhost:49090/health
   ```

---

## Grafana Dashboard Integration

MKTXP includes a turnkey [Grafana Dashboard (ID: 13679)](https://grafana.com/grafana/dashboards/13679):

<img width="32%" alt="Traffic & Interface" src="https://user-images.githubusercontent.com/5028474/217029083-3c2f561e-853f-45a7-b9f1-d818a830daf5.png"> <img width="32%" alt="Wireless Clients" src="https://user-images.githubusercontent.com/5028474/217029092-2b86b41b-1f89-4383-ac48-16652e820f7e.png"> <img width="32%" alt="Device Health" src="https://user-images.githubusercontent.com/5028474/217029096-dbf6b46c-3ed7-4c76-a57b-8cebfb3b671c.png">

The dashboard provides out-of-the-box panels for:
- WAN and LAN interface traffic, error rates, and packet loss
- Wireless client registrations, signal levels (RSSI), and negotiated rates
- System resource monitoring (CPU load, memory, voltage, temperature)
- DHCP active lease tracking and IP address pool utilization
- IP connection tracking socket count and active host accounting
- Firewall rule traffic and address-list counters

---

## Configuration Reference

### Minimal Router Entry

At minimum, each router entry in `mktxp.conf` needs connection credentials:

```ini
[Core-Router]
    hostname = 192.168.88.1
    username = mktxp_user
    password = secret_password
```

### Canonical Template

To view or customize the comprehensive list of metrics collected by MKTXP (including PoE, BGP, OSPF, WireGuard, LTE, Kid Control, and bridge VLANs), refer to the canonical template:
- [`mktxp/cli/config/mktxp.conf`](../mktxp/cli/config/mktxp.conf) in this repository.
- Edit locally using `mktxp edit`.

### System Settings (`_mktxp.conf`)

Tune daemon-level parameters with `mktxp edit -i`:
```ini
[MKTXP]
    listen = 0.0.0.0:49090          # Listen address (IPv4 and IPv6)
    socket_timeout = 2               # Socket connection timeout in seconds
    initial_delay_on_failure = 120   # Backoff delay when router is unreachable
    max_delay_on_failure = 900
    bandwidth = False                # Built-in periodic bandwidth testing
    compact_default_conf_values = True
```

> 📖 *For the complete configuration reference, multi-router `[default]` inheritance, parallel scraping, and Docker deployment, see the [Configuration Guide](configuration.md).*

---

## Wireless Client Metrics

With `wireless_clients` / `capsman_clients` enabled, every connected station is exported as one info series plus a set of per-client gauges and counters. The `wlan_` and `capsman_` families are identical in shape:

| Metric | Type | Labels (in addition to `routerboard_name`, `routerboard_address`) |
|---|---|---|
| `mktxp_{wlan,capsman}_clients_devices_info` | info | `dhcp_name`, `dhcp_address`, `mac_address`, `ssid`, `interface`, `band` |
| `mktxp_{wlan,capsman}_clients_uptime_seconds` | gauge | `dhcp_name`, `mac_address` |
| `mktxp_{wlan,capsman}_clients_tx_rate_bps` | gauge | `dhcp_name`, `mac_address` |
| `mktxp_{wlan,capsman}_clients_rx_rate_bps` | gauge | `dhcp_name`, `mac_address` |
| `mktxp_{wlan,capsman}_clients_signal_strength` | gauge | `dhcp_name`, `mac_address` |
| `mktxp_{wlan,capsman}_clients_tx_bytes` / `_rx_bytes` | counter | `dhcp_name`, `mac_address` |
| `mktxp_wlan_clients_signal_to_noise`, `mktxp_wlan_clients_tx_ccq` | gauge | `dhcp_name`, `mac_address` |

The info metric carries only labels that stay constant while a station is connected, so each client maps to a single time series. Values that change from scrape to scrape (uptime, negotiated rates, signal) are exported as gauges and can be joined to the info series on `mac_address`, e.g.:

```promql
mktxp_wlan_clients_tx_rate_bps * on (routerboard_name, mac_address) group_left (ssid, band) mktxp_wlan_clients_devices_info
```

Negotiated rates are parsed from the RouterOS rate string (e.g. `866.6Mbps-80MHz/2S/SGI` → `866600000`), uptime from the RouterOS duration string (e.g. `1d2h3m4s` → `93784`). A value that cannot be parsed is logged and its sample omitted; the rest of the scrape is unaffected.

---

## BGP Metrics

Enable `bgp = True` for a router to export BGP session status, uptime, received prefix count, cumulative message/byte counts, negotiated peer details (including the last notification), connection and instance configuration info, and the current advertised-prefix count per peer and address family (`mktxp_bgp_advertised_prefixes`). RouterOS 7 connection info comes from `/routing/bgp/connection`; RouterOS 6 uses its legacy `/routing/bgp/peer` configuration resource. The `mktxp_bgp_connections_info` metric represents configured connections, while `mktxp_bgp_established` represents current session state. The advertisements API response is filtered per peer/address family and counted by MKTXP.

MKTXP reports RouterOS session counters as exposed by the API; message and byte counters are per session and are not divided by address family. The API does not expose advertised-prefix counts per address family here.

---

## OSPF & Route Metrics

* **OSPF (`ospf = True`):** Queries `/routing/ospf/neighbor` (compatible with both RouterOS 7 and RouterOS 6) to export `mktxp_ospf_neighbors_info`, `mktxp_ospf_neighbor_state` (0=Down .. 7=Full), `mktxp_ospf_neighbor_full`, `mktxp_ospf_neighbor_state_changes`, `mktxp_ospf_neighbor_adjacency` (in milliseconds), `mktxp_ospf_neighbor_ls_retransmits`, `mktxp_ospf_neighbor_ls_requests`, `mktxp_ospf_neighbor_db_summaries`, and `mktxp_ospf_area_neighbors_count` (ROS 7), plus total LSA database count (`mktxp_ospf_lsa_count`) via `/routing/ospf/lsa` `count-only`.
* **OSPF routes (`ospf_routes = True`, needs `ospf = True`):** Exports `mktxp_ospf_route_cost` with `instance`, `dst_address`, `gateway`, `interface` and `area` labels, one series per OSPF route (*Caution: High Cardinality* on large OSPF domains). RouterOS 7 reads `/routing/route` filtered by `ospf=yes`; RouterOS 6 reads `/routing/ospf/route`. Both return OSPF routes only, never the full routing table. An unreachable route (RouterOS 6 reports its cost as `infinity`) is exported with cost `4294967295`; a route whose cost cannot be read is skipped without affecting the others. RouterOS 6 leaves the gateway and interface empty for imported external routes: MKTXP fills them from the active `/ip/route` entry for that destination, requested in one query for all such routes (OR-ed `dst-address` filters), never by reading the full table. RouterOS 7 route entries carry no area or instance: MKTXP takes them from the neighbor that is the route's gateway, then from `/routing/ospf/interface`.
* **Routes (`route = True` / `ipv6_route = True`):** In addition to total RIB counts (`mktxp_routes_total_routes`, `mktxp_routes_protocol_count`), MKTXP exports active-only route counts (`mktxp_routes_active_routes`, `mktxp_routes_active_protocol_count`, and their `_ipv6` counterparts) filtered by `active=yes`.

---

## Per-Core CPU Metrics

`mktxp_system_cpu_load` is the RouterOS average across all cores, so a single saturated core can hide behind a low average. MKTXP also reads `/system/resource/cpu` and exports each core with a `core` label:

* `mktxp_system_cpu_core_load`: percentage of the core in use
* `mktxp_system_cpu_core_irq`: percentage of the core spent handling interrupts

RouterOS may report a value with a `%` sign; MKTXP strips it. A core without a value is left out of that metric.

```promql
max by (routerboard_name) (mktxp_system_cpu_core_load) > 90
```

---

## IPSec Status Metrics

The `ipsec` collector reports active IKE sessions, so a peer that is completely down disappears from it. With `ipsec_status = True` (in addition to `ipsec = True`), MKTXP also reads `/ip/ipsec/peer`, `/ip/ipsec/policy`, `/ip/ipsec/installed-sa` and `/ip/ipsec/statistics` (same shape on RouterOS 6 and 7), reuses the `/ip/ipsec/active-peers` response of the `ipsec` collector, and reports status per **configured** peer and policy. Disabled peers and policies are skipped.

| Metric | Type | Labels (in addition to `routerboard_name`, `routerboard_address`) |
|---|---|---|
| `mktxp_ipsec_peer_ike_sessions` | gauge | `peer`, `remote_address`, `profile`, `state`: IKE (phase 1) sessions per state; `established` is always reported (0 when none) |
| `mktxp_ipsec_policy_ph2_sas` | gauge | `peer`, `src_address`, `dst_address`, `protocol`: installed phase 2 SAs (2 = one per direction, 4 during re-key) |
| `mktxp_ipsec_policy_ph2_established` | gauge | same: 1 when phase 2 is established |
| `mktxp_ipsec_policy_sa_expires_seconds` | gauge | same + `direction` (`in` / `out`): longest remaining SA lifetime; low means the re-key is late |
| `mktxp_ipsec_errors_total` | counter | `counter`: router-wide IPSec error counters (`in_no_states`, `out_no_states`, `in_state_expired`, ...) |

Cost: four extra API reads per scrape and about one series per peer, four per policy and one per error counter. Only the fields that are used are read from `/ip/ipsec/peer` and `/ip/ipsec/installed-sa`, so SA keys and pre-shared secrets are not fetched.

```promql
# phase 1 down
mktxp_ipsec_peer_ike_sessions{state="established"} == 0
# phase 1 up, phase 2 missing on a policy
mktxp_ipsec_policy_ph2_established == 0
# re-key late
mktxp_ipsec_policy_sa_expires_seconds < 120
# packets dropped: no SA for the policy, or an expired SA
increase(mktxp_ipsec_errors_total{counter=~"in_no_states|out_no_states|in_state_expired|out_state_expired"}[10m]) > 0
```

---

## Ethernet Port Statistics

`switch_port` reads `/interface/ethernet/switch/port`, so routers whose ports are not behind a switch chip (CCR1036, CCR1009, x86, ...) get no FCS or collision counters from it. With `ethernet_stats = True`, MKTXP reads `/interface/ethernet print stats` once per scrape, which every RouterOS Ethernet port supports, and exports its counters per port with the `name` label (formatted like the `interface` collector, see `interface_name_format`).

Each Ethernet chip reports its own set of counters, so a metric is only exported for the ports that report it: a counter that a chip does not have is left out, not reported as 0. Bytes and packets are left to the `interface` collector.

| Metric | Type | Labels (in addition to `routerboard_name`, `routerboard_address`) |
|---|---|---|
| `mktxp_ethernet_rx_fcs_error_total`, `..._rx_code_error_total`, `..._rx_align_error_total`, `..._rx_fragment_total`, `..._rx_jabber_total`, `..._rx_length_error_total`, `..._rx_too_short_total`, `..._rx_too_long_total`, `..._rx_overflow_total`, `..._rx_drop_total`, `..._rx_error_events_total`, `..._rx_ip_header_checksum_error_total`, `..._rx_tcp_checksum_error_total`, `..._rx_udp_checksum_error_total` | counter | `name`: receive errors |
| `mktxp_ethernet_tx_fcs_error_total`, `..._tx_carrier_sense_error_total`, `..._tx_collision_total`, `..._tx_single_collision_total`, `..._tx_multiple_collision_total`, `..._tx_excessive_collision_total`, `..._tx_late_collision_total`, `..._tx_deferred_total`, `..._tx_excessive_deferred_total`, `..._tx_underrun_total`, `..._tx_too_long_total`, `..._tx_drop_packet_total`, `..._tx_drop_byte_total` | counter | `name`: transmit errors and drops |
| `mktxp_ethernet_{rx,tx}_{unicast,broadcast,multicast,pause}_total` | counter | `name`: frames by type, including flow control pause frames |
| `mktxp_ethernet_frames_by_size_total` | counter | `name`, `direction` (`rx`, `tx`, or `tx_rx` when the chip counts both directions together), `size` (`64`, `65-127`, ..., `1519-max`) |
| `mktxp_ethernet_tx_queue_packet_total`, `..._tx_queue_byte_total`, `..._tx_queue_drop_packet_total`, `..._tx_queue_drop_byte_total` | counter | `name`, `queue`: per hardware queue, on chips that report them (e.g. CCR2216) |

Cost: one API read per scrape that returns every counter of every Ethernet port. Series: about 25 to 40 per port, plus 32 per port on chips with 8 hardware queues. Counters change slowly, so a longer scrape interval than for traffic is usually enough, especially on single-core routers.

```promql
# CRC errors: bad cable, dirty fibre or a failing transceiver
increase(mktxp_ethernet_rx_fcs_error_total[10m]) > 0
# collisions only happen on half duplex: a duplex mismatch
increase(mktxp_ethernet_tx_late_collision_total[10m]) > 0
# the link partner is asking this port to pause
rate(mktxp_ethernet_rx_pause_total[5m]) > 0
```

---

## UPS Metrics

With `ups = True`, MKTXP reads `/system ups print` and then `/system ups monitor <id> once` for each enabled UPS. This needs the RouterOS `ups` package. Without the package, with no enabled UPS under `/system ups`, or with an empty monitor reply, nothing is exported for that router or UPS. The reason is logged once per router (or UPS), and again only when it changes. The API user needs only the `read` and `api` policies.

Every metric carries the `name` and `model` labels (in addition to `routerboard_name`, `routerboard_address`). The monitor fields differ between connection types (USB HID, serial APC Smart) and UPS models, so a metric is only exported for the UPS units that report it.

| Metric | Type | Value |
|---|---|---|
| `mktxp_ups_on_line` | gauge | `1` on line power, `0` otherwise |
| `mktxp_ups_on_battery` | gauge | `1` on battery, `0` otherwise. Some UPS units only report `on-battery` while on battery; then it is derived from `on-line` |
| `mktxp_ups_battery_charge` | gauge | battery charge in percent |
| `mktxp_ups_runtime_left_seconds` | gauge | estimated runtime left on battery, in seconds |
| `mktxp_ups_battery_voltage` | gauge | battery voltage in volts |
| `mktxp_ups_line_voltage` | gauge | input line voltage in volts |
| `mktxp_ups_load` | gauge | output load in percent |

Cost: one API read per scrape, plus one `monitor once` per UPS.

Tested with an APC Back-UPS BE850G2 on USB (HID) on RouterOS 7.24 (Chateau LTE18 ax).

```promql
# power cut: the router is running on its UPS
mktxp_ups_on_battery == 1
# less than 10 minutes of battery left
mktxp_ups_runtime_left_seconds < 600
```

---

## Prometheus Scrape Configuration

Add MKTXP to your `/etc/prometheus/prometheus.yml`:

```yaml
scrape_configs:
  - job_name: 'mktxp'
    static_configs:
      - targets: ['mktxp_host_ip:49090']
```

---

## Multi-Target Exporter Pattern (`/probe`)

For large or dynamic infrastructure, MKTXP supports Prometheus dynamic target discovery via `/probe`:

1. Define a probe module in `mktxp.conf`:
   ```ini
   [router-module]
       module_only = True
       probe_allowed_targets = 192.168.88.0/24, 10.0.0.0/16, *.corp.local
       username = mktxp_user
       password = secret_password
   ```

2. Configure Prometheus relabeling:
   ```yaml
   scrape_configs:
     - job_name: 'mktxp-multi-target'
       metrics_path: /probe
       params:
         module: [router-module]
       static_configs:
         - targets:
           - 192.168.88.1
           - 192.168.88.2
       relabel_configs:
         - source_labels: [__address__]
           target_label: __param_target
         - source_labels: [__param_target]
           target_label: instance
         - target_label: __address__
           replacement: mktxp_host_ip:49090
   ```

### Security Safeguards for `/probe`
- **Module restriction (Breaking Change)**: Dynamic `target` overrides are strictly permitted only for sections configured with `module_only = True`. Static router entries reject dynamic target overrides with `403 Forbidden` (they can only be scraped at their configured `hostname`). If your Prometheus setup was dynamically probing a static router section, change that section to `module_only = True`.
- **Target Allowlisting**: All dynamic targets must match an allowed CIDR subnet, IP address, or hostname configured via `probe_allowed_targets` (per-module in `mktxp.conf` or globally in `_mktxp.conf`). Setting `probe_allowed_targets = *` explicitly allows any target.
- **DNS Consideration for Hostnames**: If using hostname or wildcard domain rules (e.g. `*.corp.local`), targets are matched textually against the query parameter. Ensure the DNS resolver used by MKTXP is trusted, as whoever controls DNS resolution determines which IP address receives the API connection and credentials.
- **Disabling `/probe`**: If dynamic probing is not needed, disable the endpoint completely by setting `enable_probe = False` in `_mktxp.conf`.

---

## Production Daemon Deployments

### Docker & Docker Compose

Run official multi-arch containers as non-root (UID 1000):

```bash
docker run -d \
  --name mktxp \
  -v "$(pwd)/mktxp-config:/etc/mktxp" \
  -p 49090:49090 \
  --restart unless-stopped \
  ghcr.io/akpw/mktxp:latest
```

Verify container health via `/health` (no RouterOS API calls):
```bash
docker exec mktxp wget -qO- http://127.0.0.1:49090/health
```

### Kubernetes

A complete manifest is provided in [deploy/kubernetes/deployment.yaml](../deploy/kubernetes/deployment.yaml):
```bash
kubectl apply -f deploy/kubernetes/deployment.yaml
```

### Linux `systemd` Service

Create `/etc/systemd/system/mktxp.service`:

```ini
[Unit]
Description=MKTXP MikroTik Prometheus Exporter
After=network.target

[Service]
User=mktxp
# Use default auto-discovery (/etc/mktxp) or specify custom config directory with --cfg-dir:
ExecStart=/usr/local/bin/mktxp --cfg-dir /etc/mktxp export
Restart=always
RestartSec=5s

[Install]
WantedBy=multi-user.target
```

Enable and start the service:
```bash
❯ sudo systemctl daemon-reload
❯ sudo systemctl enable --now mktxp
❯ systemctl status mktxp
```

### Multi-Instance Daemon Deployments

To run multiple isolated exporter instances on the same host (e.g. separate datacenters, environments, or scrape intervals on different ports), use `--cfg-dir` to point each daemon to its own configuration directory:

```bash
# Instance 1: listening on port 49090 configured via /etc/mktxp/dc1/
❯ mktxp --cfg-dir /etc/mktxp/dc1 export

# Instance 2: listening on port 49091 configured via /etc/mktxp/dc2/
❯ mktxp --cfg-dir /etc/mktxp/dc2 export
```

### FreeBSD Service

Create `/usr/local/etc/rc.d/mktxp`:

```sh
#!/bin/sh
# PROVIDE: mktxp
# REQUIRE: DAEMON NETWORKING
# KEYWORD: shutdown

. /etc/rc.subr

name=mktxp
rcvar=mktxp_enable
: ${mktxp_enable:="NO"}
: ${mktxp_user:="root"}

pidfile="/var/run/${name}.pid"
command="/usr/sbin/daemon"
command_args="-c -f -P ${pidfile} /usr/local/bin/mktxp export"

load_rc_config $name
run_rc_command "$1"
```

Enable and start:
```bash
❯ sudo sysrc mktxp_enable="YES"
❯ sudo service mktxp start
```

---

## Companion Monitoring Stack

For a complete turn-key monitoring environment including Prometheus, Grafana dashboards, and centralized MikroTik syslog ingestion with Grafana Loki, check out the companion project:
- [MKTXP Stack (GitHub)](https://github.com/akpw/mktxp-stack)

<img width="50%" alt="MKTXP Stack Centralized Logging" src="https://user-images.githubusercontent.com/5028474/210771516-06a3e6ab-8eab-458c-9f38-5d44f95d23d4.png">
