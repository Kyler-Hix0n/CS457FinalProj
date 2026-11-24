# Sprint 4: Network Verification Report

**Project:** CS457 Five-Card Draw Poker  
**Author:** Kyler Hixon (`kh`)  
**CML lab:** `kh-Sprint4-1Router` (exported as [`sprint_4_topology.yaml`](sprint_4_topology.yaml))  
**DNS capture:** [`sprint_4_dns_lookup.pcap`](sprint_4_dns_lookup.pcap)  
**Game server FQDN:** `server.hixon.edu` → `192.168.20.100`  
**Verification date:** November 23, 2026

---

## 1. Topology

![CML topology: kh-R1, kh-Client1, kh-Client2, kh-Server, kh-ExtConn](docs/sprint_4_images/01_topology.png)

| Node | Type | Interface | Address | Subnet |
|---|---|---|---|---|
| `kh-R1` | Cisco IOSv | Gi0/0 | 192.168.255.109 (DHCP from External Connector, NAT outside) | 192.168.255.0/24 |
| `kh-R1` | Cisco IOSv | Gi0/1 | 192.168.10.1/24 (gateway, DHCP server, DNS server) | Subnet A |
| `kh-R1` | Cisco IOSv | Gi0/2 | 192.168.11.1/24 (gateway, DHCP server, DNS server) | Subnet B |
| `kh-R1` | Cisco IOSv | Gi0/3 | 192.168.20.1/24 (gateway, DNS server) | Subnet C |
| `kh-Client1` | Alpine Linux | eth0 | 192.168.10.2/24 (DHCP lease from `CLIENT1_POOL`) | 192.168.10.0/24 |
| `kh-Client2` | Alpine Linux | eth0 | 192.168.11.2/24 (DHCP lease from `CLIENT2_POOL`) | 192.168.11.0/24 |
| `kh-Server` | Alpine Linux | eth0 | 192.168.20.100/24 static, gateway 192.168.20.1 | 192.168.20.0/24 |
| `kh-ExtConn` | External Connector | port | NAT mode | 192.168.255.0/24 |

All three LAN subnets connect directly to R1, so R1 routes between them using connected (C) routes. No static routes are needed between the LANs.

## 2. Router R1 configuration

This is the configuration applied to `kh-R1`. The complete startup config is embedded in `sprint_4_topology.yaml`.

```
hostname R1
ip routing
ip domain lookup
!
ip dhcp excluded-address 192.168.10.1
ip dhcp excluded-address 192.168.11.1
!
ip dhcp pool CLIENT1_POOL
 network 192.168.10.0 255.255.255.0
 default-router 192.168.10.1
 dns-server 192.168.10.1
!
ip dhcp pool CLIENT2_POOL
 network 192.168.11.0 255.255.255.0
 default-router 192.168.11.1
 dns-server 192.168.11.1
!
ip dns server
ip host server.hixon.edu 192.168.20.100
!
interface GigabitEthernet0/0
 description Uplink to kh-ExtConn (NAT)
 ip address dhcp
 ip nat outside
 no shutdown
interface GigabitEthernet0/1
 description Subnet A - kh-Client1
 ip address 192.168.10.1 255.255.255.0
 ip nat inside
 no shutdown
interface GigabitEthernet0/2
 description Subnet B - kh-Client2
 ip address 192.168.11.1 255.255.255.0
 ip nat inside
 no shutdown
interface GigabitEthernet0/3
 description Subnet C - kh-Server
 ip address 192.168.20.1 255.255.255.0
 ip nat inside
 no shutdown
!
access-list 1 permit 192.168.10.0 0.0.0.255
access-list 1 permit 192.168.11.0 0.0.0.255
access-list 1 permit 192.168.20.0 0.0.0.255
ip nat inside source list 1 interface GigabitEthernet0/0 overload
end
write memory
```

**Running-config spot check (`show running-config | include hostname|ip host|ip dns|dhcp pool|ip nat`):**
```
R1#show running-config | include hostname|ip host|ip dns|dhcp pool|ip nat
hostname R1
ip dhcp pool CLIENT1_POOL
ip dhcp pool CLIENT2_POOL
ip host server.hixon.edu 192.168.20.100
 ip nat outside
 ip nat inside
 ip nat inside
 ip nat inside
ip dns server
ip nat inside source list 1 interface GigabitEthernet0/0 overload
```

## 3. Game server static configuration (`kh-Server`)

Commands applied at boot (from the node's `node.cfg` in the topology file):
```sh
ip link set eth0 up
ip addr add 192.168.20.100/24 dev eth0
ip route add default via 192.168.20.1
echo "nameserver 192.168.20.1" > /etc/resolv.conf
```

**Verification:**
```
kh-Server:~$ ip addr show eth0
2: eth0: <BROADCAST,MULTICAST,UP,LOWER_UP> mtu 1500 qdisc pfifo_fast state UP qlen 1000
    link/ether 52:54:00:8a:c4:da brd ff:ff:ff:ff:ff:ff
    inet 192.168.20.100/24 scope global eth0
       valid_lft forever preferred_lft forever
    inet6 fe80::5054:ff:fe8a:c4da/64 scope link
       valid_lft forever preferred_lft forever
kh-Server:~$ ip route
default via 192.168.20.1 dev eth0
192.168.20.0/24 dev eth0 scope link  src 192.168.20.100
kh-Server:~$ cat /etc/resolv.conf
nameserver 192.168.20.1
```

![kh-Server ip addr / ip route / resolv.conf](docs/sprint_4_images/02_server_static_ip.png)

The server has the static address **192.168.20.100/24** and a **default route via 192.168.20.1**. Without that default route, the server could not send replies back to clients on 192.168.10.0/24 and 192.168.11.0/24.

## 4. Router verification

### 4.1 `show ip interface brief`
```
R1#show ip interface brief
Interface              IP-Address      OK? Method Status                Protocol
GigabitEthernet0/0     192.168.255.109 YES DHCP   up                    up
GigabitEthernet0/1     192.168.10.1    YES TFTP   up                    up
GigabitEthernet0/2     192.168.11.1    YES TFTP   up                    up
GigabitEthernet0/3     192.168.20.1    YES TFTP   up                    up
NVI0                   unassigned      YES unset  up                    up
```
All three LAN interfaces have the required IP addresses and are **up/up**. Gi0/0 got its address from the External Connector by DHCP. ("TFTP" in the Method column means the address came from the startup config CML loaded at boot.)

![show ip interface brief](docs/sprint_4_images/05_r1_show_ip_int_brief.png)

### 4.2 `show ip route`
```
R1#show ip route
Gateway of last resort is 192.168.255.1 to network 0.0.0.0

S*    0.0.0.0/0 [254/0] via 192.168.255.1
      192.168.10.0/24 is variably subnetted, 2 subnets, 2 masks
C        192.168.10.0/24 is directly connected, GigabitEthernet0/1
L        192.168.10.1/32 is directly connected, GigabitEthernet0/1
      192.168.11.0/24 is variably subnetted, 2 subnets, 2 masks
C        192.168.11.0/24 is directly connected, GigabitEthernet0/2
L        192.168.11.1/32 is directly connected, GigabitEthernet0/2
      192.168.20.0/24 is variably subnetted, 2 subnets, 2 masks
C        192.168.20.0/24 is directly connected, GigabitEthernet0/3
L        192.168.20.1/32 is directly connected, GigabitEthernet0/3
      192.168.255.0/24 is variably subnetted, 2 subnets, 2 masks
C        192.168.255.0/24 is directly connected, GigabitEthernet0/0
L        192.168.255.109/32 is directly connected, GigabitEthernet0/0
```
All three LAN subnets appear as **connected (C)** routes. The default route (`S*`) was learned from the External Connector's DHCP and is used only for NAT'd internet access.

![show ip route](docs/sprint_4_images/06_r1_show_ip_route.png)

### 4.3 `show ip dhcp binding`
```
R1#show ip dhcp binding
Bindings from all pools not associated with VRF:
IP address          Client-ID/              Lease expiration        Type
                    Hardware address/
                    User name
192.168.10.2        0152.5400.77a5.b8       Nov 24 2026 06:23 PM    Automatic
192.168.11.2        0152.5400.f795.b2       Nov 24 2026 06:23 PM    Automatic
```
There are two active automatic leases, one on each client subnet. The client IDs match the clients' MAC addresses: kh-Client1 eth0 `52:54:00:77:a5:b8` and kh-Client2 eth0 `52:54:00:f7:95:b2`. Each client received `.2`, which confirms that the excluded `.1` gateway addresses were never handed out.

![show ip dhcp binding](docs/sprint_4_images/07_r1_show_ip_dhcp_binding.png)

### 4.4 `show hosts`
```
R1#show hosts
Default domain is not set
Name/address lookup uses domain service
Name servers are 192.168.255.1

Codes: UN - unknown, EX - expired, OK - OK, ?? - revalidate
       temp - temporary, perm - permanent
       NA - Not Applicable None - Not defined

Host                      Port  Flags      Age Type   Address(es)
server.hixon.edu          None  (perm, OK) 21  IP     192.168.20.100
```
The static host entry `server.hixon.edu → 192.168.20.100` is permanent (`perm, OK`). R1 answers DNS queries for this name from its own host table. Any other name is forwarded upstream to 192.168.255.1, which R1 learned by DHCP on Gi0/0.

![show hosts](docs/sprint_4_images/08_r1_show_hosts.png)

## 5. Client verification

Each Alpine client runs `ip link set eth0 up; udhcpc -b -i eth0` at boot (see `node.cfg` in the topology file), so each one requests its DHCP lease from R1 automatically.

### 5.1 kh-Client1 (Subnet A)

**DHCP lease, route, and resolver:**
```
kh-Client1:~$ ip addr show eth0
2: eth0: <BROADCAST,MULTICAST,UP,LOWER_UP> mtu 1500 qdisc pfifo_fast state UP qlen 1000
    link/ether 52:54:00:77:a5:b8 brd ff:ff:ff:ff:ff:ff
    inet 192.168.10.2/24 scope global eth0
       valid_lft forever preferred_lft forever
    inet6 fe80::5054:ff:fe77:a5b8/64 scope link
       valid_lft forever preferred_lft forever
kh-Client1:~$ ip route
default via 192.168.10.1 dev eth0  metric 202
192.168.10.0/24 dev eth0 scope link  src 192.168.10.2
kh-Client1:~$ cat /etc/resolv.conf
nameserver 192.168.10.1
```
![kh-Client1 DHCP results](docs/sprint_4_images/03_client1_dhcp.png)

**`ping -c 4 192.168.20.100` and `nslookup -type=A server.hixon.edu`:**
```
kh-Client1:~$ ping -c 4 192.168.20.100
PING 192.168.20.100 (192.168.20.100): 56 data bytes
64 bytes from 192.168.20.100: seq=0 ttl=42 time=7.981 ms
64 bytes from 192.168.20.100: seq=1 ttl=42 time=2.036 ms
64 bytes from 192.168.20.100: seq=2 ttl=42 time=3.096 ms
64 bytes from 192.168.20.100: seq=3 ttl=42 time=3.097 ms

--- 192.168.20.100 ping statistics ---
4 packets transmitted, 4 packets received, 0% packet loss
round-trip min/avg/max = 2.036/4.052/7.981 ms
kh-Client1:~$ nslookup -type=A server.hixon.edu
Server:         192.168.10.1
Address:        192.168.10.1:53

Non-authoritative answer:
Name:   server.hixon.edu
Address: 192.168.20.100
```
![kh-Client1 ping and nslookup](docs/sprint_4_images/09_client1_ping_nslookup.png)

### 5.2 kh-Client2 (Subnet B)

**DHCP lease, route, and resolver:**
```
kh-Client2:~$ ip addr
...
2: eth0: <BROADCAST,MULTICAST,UP,LOWER_UP> mtu 1500 qdisc pfifo_fast state UP qlen 1000
    link/ether 52:54:00:f7:95:b2 brd ff:ff:ff:ff:ff:ff
    inet 192.168.11.2/24 scope global eth0
       valid_lft forever preferred_lft forever
    inet6 fe80::5054:ff:fef7:95b2/64 scope link
       valid_lft forever preferred_lft forever
kh-Client2:~$ ip route
default via 192.168.11.1 dev eth0  metric 202
192.168.11.0/24 dev eth0 scope link  src 192.168.11.2
kh-Client2:~$ cat /etc/resolv.conf
nameserver 192.168.11.1
```
![kh-Client2 DHCP results](docs/sprint_4_images/04_client2_dhcp.png)

**`ping -c 4 192.168.20.100` and `nslookup -type=A server.hixon.edu`:**
```
kh-Client2:~$ ping -c 4 192.168.20.100
PING 192.168.20.100 (192.168.20.100): 56 data bytes
64 bytes from 192.168.20.100: seq=0 ttl=42 time=2.628 ms
64 bytes from 192.168.20.100: seq=1 ttl=42 time=2.692 ms
64 bytes from 192.168.20.100: seq=2 ttl=42 time=2.695 ms
64 bytes from 192.168.20.100: seq=3 ttl=42 time=2.626 ms

--- 192.168.20.100 ping statistics ---
4 packets transmitted, 4 packets received, 0% packet loss
round-trip min/avg/max = 2.626/2.660/2.695 ms
kh-Client2:~$ nslookup -type=A server.hixon.edu
Server:         192.168.11.1
Address:        192.168.11.1:53

Non-authoritative answer:
Name:   server.hixon.edu
Address: 192.168.20.100
```
![kh-Client2 ping and nslookup](docs/sprint_4_images/10_client2_ping_nslookup.png)

**What these results show:**
- Both clients reach the game server across R1 with **0% packet loss**.
- Both clients resolve `server.hixon.edu` to **192.168.20.100**, each using the DNS server its own DHCP pool assigned (192.168.10.1 for Client1, 192.168.11.1 for Client2).
- The `Non-authoritative answer` label is how the BusyBox `nslookup` client reports any reply whose AA flag is clear. Cisco IOS answers `ip host` entries with AA=0, but the record does come from R1's own host table (§4.4), and no upstream resolver was involved.

## 6. Wireshark DNS capture (`sprint_4_dns_lookup.pcap`)

| | |
|---|---|
| **Capture point** | CML link `kh-R1 Gi0/1 ↔ kh-Client1 eth0` (Subnet A) |
| **Trigger** | `nslookup -type=A server.hixon.edu` on kh-Client1, run twice |
| **Display filter** | `dns` |
| **File** | 8 frames: 2 DNS query/response pairs, plus ARP and Ethernet keepalive (LOOP) frames |

### 6.1 Annotated screenshots

**DNS Standard Response (frame 3 selected).** The query and response pair is highlighted, with the answer `A 192.168.20.100` and UDP source port 53:

![Annotated DNS query/response](docs/sprint_4_images/11_wireshark_dns_annotated.png)

**DNS Standard Query (frame 2 selected).** The query from Client1 to R1 on UDP destination port 53:

![Annotated DNS query](docs/sprint_4_images/12_wireshark_dns_query_annotated.png)

### 6.2 Packet summary

| Frame | Time (s) | Direction | Src → Dst | UDP ports | Info |
|---|---|---|---|---|---|
| 2 | 3.678241 | **Query** | 192.168.10.2 → 192.168.10.1 | 37973 → **53** | Standard query `0xf4b0` A `server.hixon.edu` |
| 3 | 3.687740 | **Response** | 192.168.10.1 → 192.168.10.2 | **53** → 37973 | Standard query response `0xf4b0` A `server.hixon.edu` **A 192.168.20.100** |
| 7 | 12.311617 | Query | 192.168.10.2 → 192.168.10.1 | → 53 | Standard query `0x5c7d` A `server.hixon.edu` |
| 8 | 12.321621 | Response | 192.168.10.1 → 192.168.10.2 | 53 → | Standard query response `0x5c7d` A `server.hixon.edu` A 192.168.20.100 |

### 6.3 Decoded DNS fields (`tshark -r sprint_4_dns_lookup.pcap -O dns`, frames 2–3)
```
Frame 2  192.168.10.2 -> 192.168.10.1   UDP 37973 -> 53
  Domain Name System (query)
    Transaction ID: 0xf4b0
    Flags: 0x0120 Standard query  (Recursion desired)
    Questions: 1   Answer RRs: 0
    Queries:  server.hixon.edu: type A, class IN

Frame 3  192.168.10.1 -> 192.168.10.2   UDP 53 -> 37973
  Domain Name System (response)
    Transaction ID: 0xf4b0
    Flags: 0x8180 Standard query response, No error
    Questions: 1   Answer RRs: 1
    Queries:  server.hixon.edu: type A, class IN
    Answers:  server.hixon.edu: type A, class IN, addr 192.168.20.100
    [Request In: 2]   [Time: 9.499 ms]
```

### 6.4 How the exchange works

1. kh-Client1 learned its resolver address (192.168.10.1) from DHCP option 6 in `CLIENT1_POOL`.
2. Its stub resolver sends a **DNS Standard Query** in a UDP datagram to **port 53** on R1's Gi0/1 address, asking for the **A record** of `server.hixon.edu` (frame 2, ID `0xf4b0`).
3. R1's IOS DNS server (`ip dns server`) finds the static `ip host server.hixon.edu 192.168.20.100` entry. It sends a **DNS Standard Query Response** from UDP **source port 53**, with the **same transaction ID** and `RCODE = No error`, 9.5 ms later (frame 3).
4. The Answers section contains a single A record, **`server.hixon.edu → 192.168.20.100`**, the game server's static address.
5. The second nslookup run (frames 7 and 8, ID `0x5c7d`) gives the same result. The capture shows no retransmissions or unanswered queries.

## 7. Results summary

| Requirement | Evidence | Status |
|---|---|---|
| One router with three routed subnets; Gi0/1, Gi0/2 and Gi0/3 have the correct IPs and are up/up | §2, §4.1, §4.2 | ✅ |
| Server has static IP 192.168.20.100/24 with default via 192.168.20.1 | §3 | ✅ |
| Separate DHCP pools `CLIENT1_POOL` and `CLIENT2_POOL`, `.1` gateways excluded, default-router and dns-server options set | §2, §4.3, §5.1, §5.2 | ✅ |
| `show ip dhcp binding` shows leases for both clients (192.168.10.2, 192.168.11.2) | §4.3 | ✅ |
| `ip dns server` and `ip host server.hixon.edu 192.168.20.100` configured on R1 | §2, §4.4 | ✅ |
| `server.hixon.edu` resolves to 192.168.20.100 on **both** clients | §5.1, §5.2 | ✅ |
| Zero-loss ping from **both** clients to 192.168.20.100 | §5.1, §5.2 | ✅ |
| `sprint_4_dns_lookup.pcap` shows the query to R1 on UDP 53 and the response with 192.168.20.100, annotated | §6 | ✅ |
| Node names use the `kh-` initials prefix (`kh-R1`, `kh-Client1`, `kh-Client2`, `kh-Server`) | §1, `sprint_4_topology.yaml` | ✅ |
