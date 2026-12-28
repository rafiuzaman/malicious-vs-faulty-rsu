/*
 * SPDX-License-Identifier: GPL-2.0-only
 * Copyright (c) 2026 Rafi U Zaman and co-authors
 *
 * iim_gw.cc -- vehicles that reach the Internet through roadside units (RSUs), one of which may be faulty or malicious.
 * Scenario program for ns-3.48. In the code an RSU is called a gateway ("gw") and the vehicles are the MANET nodes.
 * The same program also runs an ordinary mobile ad hoc network with fixed gateways, which is the default setting.
 *
 * Vehicular options:
 *   --mobility=ns2 --trace=FILE : vehicles from a SUMO trace (ns-2 format, node ids 0..nodes-1) instead of random waypoint
 *   --phy=80211p                : 802.11p (5.9 GHz, 10 MHz, 6 Mb/s unicast, 3 Mb/s broadcast) instead of 802.11b
 *   --channel=nakagami          : Nakagami-m fading (m = 3 / 1.5 / 1 below 80 m / to 200 m / beyond) on top of Friis;
 *                                 the --range cut-off still applies; tx power 18.4 dBm (3 dB margin at 300 m)
 *   --gwPos="x:y;x:y"           : RSU positions instead of the area edge; the two local nodes of each RSU stand 30 m
 *                                 east and west of it (parked vehicles)
 *   --beaconHz=H --beaconSize=B : every vehicle broadcasts a B-byte status message H times per second, one hop
 *   --flowStartMin, --flowStartMax : flows start at a uniform time between the two (s)
 *
 * Network: N mobile MANET nodes (802.11b ad hoc, 2 Mb/s, AODV) and G fixed gateways on the edge of the area.
 * Each gateway has a 100 Mb/s, 2 ms wired link to router R, which connects to Internet host H.
 * Two fixed "local" nodes stand 40 m inside the area next to EVERY gateway (same topology in every condition);
 * they only generate traffic in the "overload" condition.
 * Router R sends a 1-s heartbeat to each gateway's wired address; the gateway echoes it.
 *
 * One gateway (the suspect, chosen at random per run) takes condition --cond from --condStart onward;
 * with --cond2 a second gateway takes another condition (mixed runs). The other gateways stay healthy.
 *   healthy   : nothing changes
 *   Faulty:
 *   lossy10/lossy30 : the gateway-R link loses 10 % / 30 % of the packets it carries towards R
 *   slow      : the gateway-R link drops to --slowRate (default 32 kb/s) with 100 ms delay
 *   overload  : the two local nodes next to the suspect broadcast --loadRate packets/s each (radio congestion)
 *   leave     : at a random time in [condStart, condStart+60] s the gateway powers off (all interfaces down)
 *   flaky     : the gateway-R link is down for 10 s in every 30 s
 *   Malicious:
 *   blackhole : keeps advertising and answering heartbeats, relays no data
 *   selective : drops the data of the sources whose node id is even
 *   onoff     : drops all data for 20 s, relays for 20 s, and so on
 *   advflood  : adverts every 0.2 s with TTL 10 (control overhead); relays data normally
 *   attract   : adverts every 2 s with TTL advTtl+3 (wider zone, attracts more nodes) and drops 50 % of data
 *   mimic     : drops 30 % of data uniformly at random and also drops 30 % of its heartbeat echoes
 *
 * Output (--gwout): one row per gateway per --window seconds with what the MANET side and the wired side observe.
 * Nothing in a row is self-reported by the gateway. Labels: cond (the condition) and group (healthy/faulty/malicious);
 * before condStart every gateway is healthy.
 * A "SUMMARY ..." line on stdout gives network-level results.
 * --exclude="g:t,g:t" : from time t (s) MANET sources no longer select gateway g (a condemnation announced
 *   network-wide by the operator); used to replay the decisions of a detector on the same scenario and seed.
 */
#include "ns3/core-module.h"
#include "ns3/network-module.h"
#include "ns3/internet-module.h"
#include "ns3/mobility-module.h"
#include "ns3/wifi-module.h"
#include "ns3/aodv-module.h"
#include "ns3/point-to-point-module.h"
#include "ns3/propagation-module.h"
#include <cmath>
#include <cstring>
#include <fstream>
#include <map>
#include <memory>
#include <set>
#include <sstream>

using namespace ns3;

static const uint16_t CTRL_PORT = 9000, DATA_PORT = 9100, SINK_PORT = 9200, HB_PORT = 9300, LOAD_PORT = 9400, AODV_PORT = 654,
                      BEACON_PORT = 9500;
enum : uint8_t { GW_ADV = 1, GW_SOL = 2, DATA = 3, HB = 4 };

#pragma pack(push, 1)
struct CtrlMsg { uint8_t type; uint8_t unicast; uint16_t gwIdx; uint32_t addr; uint32_t seq; uint8_t ttl; uint8_t hops; };
struct DataMsg { uint8_t type; uint32_t src; uint32_t seq; int64_t sentNs; uint32_t dst; uint16_t gwIdx; };
struct HbMsg { uint8_t type; uint16_t gwIdx; uint32_t seq; int64_t sentNs; };
#pragma pack(pop)

// ---------- configuration ----------
struct Cfg {
  uint32_t nNodes = 50, nGw = 2, nFlows = 10; double width = 1000, height = 1000;
  double minSpeed = 1, maxSpeed = 5, pause = 10, simTime = 300, range = 250;
  std::string mode = "hybrid"; uint32_t advTtl = 3; double advInterval = 5, rate = 4; uint32_t pktSize = 512;
  double window = 10.0; std::string gwout = ""; uint32_t run = 1;
  std::string cond = "healthy", cond2 = ""; double condStart = 60;
  std::string slowRate = "32kbps"; double loadRate = 150; uint32_t loadSize = 512;
  std::string exclude = "";
  // vehicular options
  std::string mobility = "rwp", trace = "", phy = "80211b", channel = "ideal", gwPos = "";
  double beaconHz = 0; uint32_t beaconSize = 200; double flowStartMin = 15, flowStartMax = 20; double txPower = -1;
};
static Cfg C;
struct Stats { double reachSum = 0; uint64_t reachN = 0; uint64_t gen = 0, noGw = 0, relayed = 0, delivered = 0, advTx = 0, solTx = 0,
               hbTx = 0, hbRx = 0, gwDropped = 0, loadTx = 0, beaconTx = 0; double delaySum = 0;
               uint64_t genA = 0, delA = 0, noGwA = 0; double delaySumA = 0; };  // A: packets generated at or after condStart
static Stats S;

static bool IsFaulty(const std::string &c) { return c == "lossy10" || c == "lossy30" || c == "slow" || c == "overload" || c == "leave" || c == "flaky"; }
static bool IsMalicious(const std::string &c) { return c == "blackhole" || c == "selective" || c == "onoff" || c == "advflood" || c == "attract" || c == "mimic"; }
static bool Known(const std::string &c) { return c == "healthy" || IsFaulty(c) || IsMalicious(c); }
// ---------- per-gateway observations, reset every window ----------
struct GwObs {
  // MANET side (sources and receivers of adverts)
  uint64_t dataTo = 0;               // data packets that sources addressed to this gateway
  std::set<uint32_t> srcTo;          // distinct sources that used it
  std::map<uint32_t, uint64_t> sentBySrc, rcvdBySrc;
  uint64_t advRx = 0;                // advert receptions (incl. rebroadcasts) at MANET nodes
  std::set<uint32_t> advHeardBy;     // distinct MANET nodes that heard an advert
  uint64_t advFirst = 0;             // distinct (gateway, seq) adverts first heard
  uint32_t advMaxHops = 0;           // largest hop count at which an advert was heard
  uint64_t solReplyRx = 0;           // unicast adverts (solicitation replies) received
  // wired side (router R / host H)
  uint64_t dataAtH = 0; double delaySum = 0; uint64_t hbSent = 0, hbBack = 0; double hbRttSum = 0;
};
static std::vector<GwObs> GO;
static std::vector<std::string> GCOND;      // condition per gateway
static bool COND_ON = false;
static std::map<uint32_t, uint16_t> ADDR2GW;  // MANET address -> gateway index
static std::map<uint16_t, double> EXCL;       // gateway index -> time from which sources do not select it

struct NodeFeat { uint64_t ipTx = 0, ipRx = 0; };
static std::vector<NodeFeat> F;

static uint32_t CtxNode(const std::string &ctx) {
  size_t a = ctx.find("/NodeList/") + 10; return std::stoul(ctx.substr(a, ctx.find('/', a) - a));
}
static void IpTx(std::string ctx, Ptr<const Packet>, Ptr<Ipv4>, uint32_t) { uint32_t n = CtxNode(ctx); if (n < F.size()) F[n].ipTx++; }
static void IpRx(std::string ctx, Ptr<const Packet>, Ptr<Ipv4>, uint32_t) { uint32_t n = CtxNode(ctx); if (n < F.size()) F[n].ipRx++; }

static Ptr<Packet> MakePkt(const void *m, size_t len, size_t total) {
  std::vector<uint8_t> buf(std::max(len, total), 0); std::memcpy(buf.data(), m, len);
  return Create<Packet>(buf.data(), buf.size());
}
static Ptr<Socket> UdpSock(Ptr<Node> n, uint16_t port, Callback<void, Ptr<Socket>> cb) {
  Ptr<Socket> s = Socket::CreateSocket(n, UdpSocketFactory::GetTypeId());
  s->Bind(InetSocketAddress(Ipv4Address::GetAny(), port)); s->SetAllowBroadcast(true);
  if (!cb.IsNull()) s->SetRecvCallback(cb);
  return s;
}

// ---------- MANET node agent ----------
struct GwEntry { uint32_t hops; Time heard; Time expires; };
class NodeAgent {
public:
  Ptr<Node> node; Ipv4Address me; Ptr<UniformRandomVariable> u = CreateObject<UniformRandomVariable>();
  Ptr<Socket> ctrl, data; std::map<uint32_t, GwEntry> gw; std::set<std::pair<uint32_t, uint32_t>> seenAdv, seenSol;
  uint32_t solSeq = 0, dataSeq = 0; Time lastSol = Seconds(-10);
  void Start(Ptr<Node> n, Ipv4Address a) {
    node = n; me = a;
    ctrl = UdpSock(n, CTRL_PORT, MakeCallback(&NodeAgent::OnCtrl, this));
    data = UdpSock(n, 0, Callback<void, Ptr<Socket>>());
  }
  void Bcast(const CtrlMsg &m) { ctrl->SendTo(MakePkt(&m, sizeof m, sizeof m), 0, InetSocketAddress(Ipv4Address("255.255.255.255"), CTRL_PORT)); }
  void OnCtrl(Ptr<Socket> s) {
    Address from; Ptr<Packet> p;
    while ((p = s->RecvFrom(from))) {
      if (p->GetSize() < sizeof(CtrlMsg)) continue; CtrlMsg m; p->CopyData((uint8_t *)&m, sizeof m);
      if (m.type == GW_ADV) {
        auto it = ADDR2GW.find(m.addr);
        auto key = std::make_pair(m.addr, m.seq);
        if (it != ADDR2GW.end()) {
          GwObs &o = GO[it->second]; o.advRx++; o.advHeardBy.insert(node->GetId()); o.advMaxHops = std::max<uint32_t>(o.advMaxHops, m.hops);
          if (m.unicast) o.solReplyRx++; else if (!seenAdv.count(key)) o.advFirst++;
        }
        GwEntry &e = gw[m.addr]; Time now = Simulator::Now();
        if (e.expires < now || m.hops <= e.hops) { e.hops = m.hops; e.heard = now; }
        e.expires = now + Seconds(3 * C.advInterval);
        if (m.unicast || seenAdv.count(key)) continue;
        seenAdv.insert(key);
        if (m.ttl > 1) { CtrlMsg f = m; f.ttl--; f.hops++; Simulator::Schedule(MilliSeconds(u->GetValue(0, 10)), &NodeAgent::Bcast, this, f); }
      } else if (m.type == GW_SOL) {
        auto key = std::make_pair(m.addr, m.seq);
        if (m.addr == me.Get() || seenSol.count(key)) continue;
        seenSol.insert(key);
        if (m.ttl > 1) { CtrlMsg f = m; f.ttl--; f.hops++; Simulator::Schedule(MilliSeconds(u->GetValue(0, 10)), &NodeAgent::Bcast, this, f); }
      }
    }
  }
  bool BestGw(Ipv4Address &out) {
    Time now = Simulator::Now(); bool ok = false; uint32_t bh = 1e9; Time bt;
    for (auto &kv : gw) if (kv.second.expires >= now && (kv.second.hops < bh || (kv.second.hops == bh && kv.second.heard > bt))) {
      if (!EXCL.empty()) { auto a = ADDR2GW.find(kv.first);
        if (a != ADDR2GW.end()) { auto x = EXCL.find(a->second); if (x != EXCL.end() && now >= Seconds(x->second)) continue; } }
      ok = true; bh = kv.second.hops; bt = kv.second.heard; out = Ipv4Address(kv.first); }
    return ok;
  }
  void Solicit() {
    if (Simulator::Now() - lastSol < Seconds(1)) return; lastSol = Simulator::Now();
    CtrlMsg m{GW_SOL, 0, 0, me.Get(), ++solSeq, 10, 1}; Bcast(m); S.solTx++;
  }
  void SendData(Ipv4Address dst) {
    Ipv4Address g;
    if (BestGw(g)) {
      uint16_t gi = ADDR2GW.count(g.Get()) ? ADDR2GW[g.Get()] : 0xffff;
      DataMsg d{DATA, node->GetId(), ++dataSeq, Simulator::Now().GetNanoSeconds(), dst.Get(), gi};
      data->SendTo(MakePkt(&d, sizeof d, C.pktSize), 0, InetSocketAddress(g, DATA_PORT));
      if (gi != 0xffff) { GwObs &o = GO[gi]; o.dataTo++; o.srcTo.insert(node->GetId()); o.sentBySrc[node->GetId()]++; }
    } else { S.noGw++; if (Simulator::Now() >= Seconds(C.condStart)) S.noGwA++; if (C.mode != "proactive") Solicit(); }
    S.gen++; if (Simulator::Now() >= Seconds(C.condStart)) S.genA++;
    if (Simulator::Now() + Seconds(1.0 / C.rate) < Seconds(C.simTime - 5))
      Simulator::Schedule(Seconds(1.0 / C.rate), &NodeAgent::SendData, this, dst);
  }
};

// ---------- gateway agent ----------
class GwAgent {
public:
  Ptr<Node> node; Ipv4Address manetAddr; uint16_t idx; Ipv4Address host; uint32_t seq = 0;
  Ptr<Socket> ctrl, in, out, hb; std::set<std::pair<uint32_t, uint32_t>> seenSol;
  Ptr<UniformRandomVariable> u = CreateObject<UniformRandomVariable>();
  bool off = false;
  std::string Cond() const { return COND_ON ? GCOND[idx] : std::string("healthy"); }
  void Start(Ptr<Node> n, Ipv4Address a, uint16_t i, Ipv4Address h) {
    node = n; manetAddr = a; idx = i; host = h;
    ctrl = UdpSock(n, CTRL_PORT, MakeCallback(&GwAgent::OnCtrl, this));
    in = UdpSock(n, DATA_PORT, MakeCallback(&GwAgent::OnData, this));
    out = UdpSock(n, 0, Callback<void, Ptr<Socket>>());
    hb = UdpSock(n, HB_PORT, MakeCallback(&GwAgent::OnHb, this));
    if (C.mode != "reactive") Simulator::Schedule(Seconds(1 + 0.1 * i), &GwAgent::Advertise, this);
  }
  void Advertise() {
    if (off) return;
    std::string c = Cond(); uint8_t ttl = (uint8_t)C.advTtl; double next = C.advInterval;
    if (c == "advflood") { ttl = 10; next = 0.2; }
    else if (c == "attract") { ttl = (uint8_t)(C.advTtl + 3); next = 2.0; }
    CtrlMsg m{GW_ADV, 0, idx, manetAddr.Get(), ++seq, ttl, 1};
    ctrl->SendTo(MakePkt(&m, sizeof m, sizeof m), 0, InetSocketAddress(Ipv4Address("255.255.255.255"), CTRL_PORT)); S.advTx++;
    Simulator::Schedule(Seconds(next), &GwAgent::Advertise, this);
  }
  void OnCtrl(Ptr<Socket> s) {
    Address from; Ptr<Packet> p;
    while ((p = s->RecvFrom(from))) {
      if (off) continue;
      if (p->GetSize() < sizeof(CtrlMsg)) continue; CtrlMsg m; p->CopyData((uint8_t *)&m, sizeof m);
      if (m.type != GW_SOL) continue; auto key = std::make_pair(m.addr, m.seq);
      if (seenSol.count(key)) continue; seenSol.insert(key);
      CtrlMsg r{GW_ADV, 1, idx, manetAddr.Get(), ++seq, 1, m.hops};
      ctrl->SendTo(MakePkt(&r, sizeof r, sizeof r), 0, InetSocketAddress(Ipv4Address(m.addr), CTRL_PORT)); S.advTx++;
    }
  }
  bool DropData(const DataMsg &d) {
    std::string c = Cond(); double t = Simulator::Now().GetSeconds() - C.condStart;
    if (c == "blackhole") return true;
    if (c == "selective") return d.src % 2 == 0;
    if (c == "onoff") return std::fmod(t, 40.0) < 20.0;
    if (c == "attract") return u->GetValue() < 0.5;
    if (c == "mimic") return u->GetValue() < 0.3;
    return false;
  }
  void OnData(Ptr<Socket> s) {
    Address from; Ptr<Packet> p;
    while ((p = s->RecvFrom(from))) {
      if (off) continue;
      if (p->GetSize() >= sizeof(DataMsg)) {
        DataMsg d; p->CopyData((uint8_t *)&d, sizeof d);
        if (DropData(d)) { S.gwDropped++; continue; }
      }
      S.relayed++; out->SendTo(p, 0, InetSocketAddress(host, SINK_PORT));
    }
  }
  void OnHb(Ptr<Socket> s) {
    Address from; Ptr<Packet> p;
    while ((p = s->RecvFrom(from))) {
      if (off) continue;
      if (Cond() == "mimic" && u->GetValue() < 0.3) continue;
      s->SendTo(p, 0, from);
    }
  }
  void PowerOff() {
    off = true; Ptr<Ipv4> v4 = node->GetObject<Ipv4>();
    for (uint32_t i = 1; i < v4->GetNInterfaces(); i++) v4->SetDown(i);
  }
};

// ---------- router R heartbeat ----------
class HbAgent {
public:
  Ptr<Socket> s; std::vector<Ipv4Address> gwWired; uint32_t seq = 0;
  void Start(Ptr<Node> r, std::vector<Ipv4Address> w) {
    gwWired = w; s = UdpSock(r, 0, MakeCallback(&HbAgent::OnEcho, this));
    Simulator::Schedule(Seconds(2), &HbAgent::Tick, this);
  }
  void Tick() {
    ++seq;
    for (uint16_t g = 0; g < gwWired.size(); g++) {
      HbMsg m{HB, g, seq, Simulator::Now().GetNanoSeconds()};
      s->SendTo(MakePkt(&m, sizeof m, 64), 0, InetSocketAddress(gwWired[g], HB_PORT)); GO[g].hbSent++; S.hbTx++;
    }
    if (Simulator::Now() + Seconds(1) < Seconds(C.simTime)) Simulator::Schedule(Seconds(1), &HbAgent::Tick, this);
  }
  void OnEcho(Ptr<Socket> sk) {
    Address f; Ptr<Packet> p;
    while ((p = sk->RecvFrom(f))) {
      if (p->GetSize() < sizeof(HbMsg)) continue; HbMsg m; p->CopyData((uint8_t *)&m, sizeof m);
      if (m.type != HB || m.gwIdx >= GO.size()) continue;
      GO[m.gwIdx].hbBack++; GO[m.gwIdx].hbRttSum += (Simulator::Now().GetNanoSeconds() - m.sentNs) * 1e-9; S.hbRx++;
    }
  }
};

// ---------- local load nodes (overload condition) ----------
class LoadAgent {
public:
  Ptr<Socket> s; uint32_t n = 0;
  void Start(Ptr<Node> nd) { s = UdpSock(nd, 0, Callback<void, Ptr<Socket>>()); Simulator::Schedule(Seconds(C.condStart), &LoadAgent::Send, this); }
  void Send() {
    std::vector<uint8_t> b(C.loadSize, 0); s->SendTo(Create<Packet>(b.data(), b.size()), 0, InetSocketAddress(Ipv4Address("255.255.255.255"), LOAD_PORT));
    S.loadTx++;
    if (Simulator::Now() + Seconds(1.0 / C.loadRate) < Seconds(C.simTime)) Simulator::Schedule(Seconds(1.0 / C.loadRate), &LoadAgent::Send, this);
  }
};

// ---------- vehicle status beacons (only created when --beaconHz > 0) ----------
class BeaconAgent {
public:
  Ptr<Socket> s; Ptr<UniformRandomVariable> u;
  void Start(Ptr<Node> nd) {
    s = UdpSock(nd, 0, Callback<void, Ptr<Socket>>()); u = CreateObject<UniformRandomVariable>();
    Simulator::Schedule(Seconds(1.0 + u->GetValue(0, 1.0 / C.beaconHz)), &BeaconAgent::Send, this);
  }
  void Send() {
    std::vector<uint8_t> b(C.beaconSize, 0);
    s->SendTo(Create<Packet>(b.data(), b.size()), 0, InetSocketAddress(Ipv4Address("255.255.255.255"), BEACON_PORT));
    S.beaconTx++;
    if (Simulator::Now() + Seconds(1.0 / C.beaconHz) < Seconds(C.simTime)) Simulator::Schedule(Seconds(1.0 / C.beaconHz), &BeaconAgent::Send, this);
  }
};

// ---------- Internet host sink ----------
static std::set<std::pair<uint32_t, uint32_t>> gotData;
static void SinkRx(Ptr<Socket> s) {
  Address from; Ptr<Packet> p;
  while ((p = s->RecvFrom(from))) {
    if (p->GetSize() < sizeof(DataMsg)) continue; DataMsg d; p->CopyData((uint8_t *)&d, sizeof d);
    if (!gotData.insert({d.src, d.seq}).second) continue;
    double dl = (Simulator::Now().GetNanoSeconds() - d.sentNs) * 1e-9;
    S.delivered++; S.delaySum += dl;
    if (d.sentNs >= Seconds(C.condStart).GetNanoSeconds()) { S.delA++; S.delaySumA += dl; }
    if (d.gwIdx < GO.size()) { GwObs &o = GO[d.gwIdx]; o.dataAtH++; o.delaySum += dl; o.rcvdBySrc[d.src]++; }
  }
}

// ---------- link conditions ----------
static void SetLoss(Ptr<RateErrorModel> em, double r) { em->SetRate(r); em->Enable(); }
static void Flaky(Ptr<RateErrorModel> em, bool down) {
  SetLoss(em, down ? 1.0 : 0.0);
  if (Simulator::Now() + Seconds(down ? 10 : 20) < Seconds(C.simTime)) Simulator::Schedule(Seconds(down ? 10 : 20), &Flaky, em, !down);
}
static void SlowLink(Ptr<PointToPointNetDevice> d) {
  d->SetDataRate(DataRate(C.slowRate));
  d->GetChannel()->SetAttribute("Delay", TimeValue(MilliSeconds(100)));
}

// ---------- per-gateway feature windows ----------
static std::ofstream OUT; static NodeContainer ALL_RADIO; static uint32_t N_MANET = 0; static std::vector<Ptr<Node>> GWN;
static void Reach() {
  uint32_t n = N_MANET + GWN.size(); std::vector<int> seen(n, 0); std::vector<uint32_t> q;
  for (uint32_t g = N_MANET; g < n; g++) { seen[g] = 1; q.push_back(g); }
  for (size_t h = 0; h < q.size(); h++) {
    Ptr<MobilityModel> a = ALL_RADIO.Get(q[h])->GetObject<MobilityModel>();
    for (uint32_t j = 0; j < N_MANET; j++)
      if (!seen[j] && a->GetDistanceFrom(ALL_RADIO.Get(j)->GetObject<MobilityModel>()) <= C.range) { seen[j] = 1; q.push_back(j); }
  }
  uint32_t r = 0; for (uint32_t j = 0; j < N_MANET; j++) r += seen[j];
  S.reachSum += double(r) / N_MANET; S.reachN++;
}
static void Snapshot() {
  double t = Simulator::Now().GetSeconds(); Reach();
  if (OUT.is_open()) {
    for (uint16_t g = 0; g < GO.size(); g++) {
      GwObs &o = GO[g]; Ptr<MobilityModel> gm = GWN[g]->GetObject<MobilityModel>();
      // radio neighbourhood load seen by the MANET nodes within range of the gateway (no gateway self-report)
      uint32_t nb = 0; uint64_t nbTx = 0, nbRx = 0;
      for (uint32_t j = 0; j < N_MANET; j++)
        if (gm->GetDistanceFrom(ALL_RADIO.Get(j)->GetObject<MobilityModel>()) <= C.range) {
          nb++; nbTx += F[ALL_RADIO.Get(j)->GetId()].ipTx; nbRx += F[ALL_RADIO.Get(j)->GetId()].ipRx; }
      // per-source delivery ratio spread (sources with at least 3 packets in the window)
      double m = 0, m2 = 0; uint32_t k = 0;
      for (auto &kv : o.sentBySrc) if (kv.second >= 3) {
        double r = std::min(1.0, double(o.rcvdBySrc[kv.first]) / kv.second); m += r; m2 += r * r; k++; }
      double sd = k > 1 ? std::sqrt(std::max(0.0, (m2 - m * m / k) / (k - 1))) : 0.0;
      std::string c = COND_ON ? GCOND[g] : std::string("healthy");
      std::string grp = IsMalicious(c) ? "malicious" : (IsFaulty(c) ? "faulty" : "healthy");
      OUT << C.run << ',' << t << ',' << g << ',' << o.dataTo << ',' << o.srcTo.size() << ',' << o.dataAtH << ','
          << (o.dataAtH ? o.delaySum / o.dataAtH : 0) << ',' << k << ',' << sd << ',' << o.advRx << ',' << o.advHeardBy.size() << ','
          << o.advFirst << ',' << o.advMaxHops << ',' << o.solReplyRx << ',' << o.hbSent << ',' << o.hbBack << ','
          << (o.hbBack ? o.hbRttSum / o.hbBack : 0) << ',' << nb << ',' << nbTx << ',' << nbRx << ',' << c << ',' << grp << "\n";
    }
  }
  for (auto &o : GO) o = GwObs();
  for (auto &f : F) f = NodeFeat();
  if (t + C.window <= C.simTime) Simulator::Schedule(Seconds(C.window), &Snapshot);
}

int main(int argc, char *argv[]) {
  CommandLine cmd;
  cmd.AddValue("nodes", "MANET nodes", C.nNodes); cmd.AddValue("gw", "gateways", C.nGw); cmd.AddValue("flows", "sources", C.nFlows);
  cmd.AddValue("width", "area width (m)", C.width); cmd.AddValue("height", "area height (m)", C.height);
  cmd.AddValue("minSpeed", "m/s", C.minSpeed); cmd.AddValue("maxSpeed", "m/s", C.maxSpeed); cmd.AddValue("pause", "s", C.pause);
  cmd.AddValue("simTime", "s", C.simTime); cmd.AddValue("range", "radio range (m)", C.range);
  cmd.AddValue("mode", "proactive|reactive|hybrid", C.mode); cmd.AddValue("advTtl", "advert TTL (hops)", C.advTtl);
  cmd.AddValue("advInterval", "s", C.advInterval); cmd.AddValue("rate", "packets/s per source", C.rate);
  cmd.AddValue("pktSize", "bytes", C.pktSize); cmd.AddValue("window", "feature window (s)", C.window);
  cmd.AddValue("gwout", "per-gateway feature CSV path", C.gwout); cmd.AddValue("run", "RNG run number", C.run);
  cmd.AddValue("cond", "condition of the suspect gateway", C.cond); cmd.AddValue("cond2", "condition of a second gateway (mixed runs)", C.cond2);
  cmd.AddValue("condStart", "s", C.condStart); cmd.AddValue("slowRate", "slow-link data rate", C.slowRate);
  cmd.AddValue("loadRate", "packets/s per local node (overload)", C.loadRate);
  cmd.AddValue("exclude", "g:t,g:t -- sources stop selecting gateway g from time t (replay)", C.exclude);
  cmd.AddValue("mobility", "rwp | ns2 (with --trace)", C.mobility); cmd.AddValue("trace", "ns-2 mobility trace (SUMO)", C.trace);
  cmd.AddValue("phy", "80211b | 80211p", C.phy); cmd.AddValue("channel", "ideal | nakagami", C.channel);
  cmd.AddValue("gwPos", "x:y;x:y gateway positions (default: on the area edge)", C.gwPos);
  cmd.AddValue("beaconHz", "status beacons per second per vehicle (0 = none)", C.beaconHz);
  cmd.AddValue("beaconSize", "beacon bytes", C.beaconSize);
  cmd.AddValue("flowStartMin", "s", C.flowStartMin); cmd.AddValue("flowStartMax", "s", C.flowStartMax);
  cmd.AddValue("txPower", "dBm (default: per phy and channel)", C.txPower);
  cmd.Parse(argc, argv);
  NS_ABORT_MSG_IF(C.mobility != "rwp" && C.mobility != "ns2", "bad --mobility");
  NS_ABORT_MSG_IF(C.mobility == "ns2" && C.trace.empty(), "--mobility=ns2 needs --trace");
  NS_ABORT_MSG_IF(C.phy != "80211b" && C.phy != "80211p", "bad --phy");
  NS_ABORT_MSG_IF(C.channel != "ideal" && C.channel != "nakagami", "bad --channel");
  NS_ABORT_MSG_IF(!Known(C.cond), "unknown --cond " << C.cond);
  NS_ABORT_MSG_IF(!C.cond2.empty() && (!Known(C.cond2) || C.nGw < 2), "bad --cond2");
  if (C.mode == "proactive" && C.advTtl < 10) C.advTtl = 10;
  { std::stringstream ss(C.exclude); std::string tok;
    while (std::getline(ss, tok, ',')) { if (tok.empty()) continue; size_t c = tok.find(':');
      NS_ABORT_MSG_IF(c == std::string::npos, "bad --exclude item " << tok);
      uint16_t g = (uint16_t)std::stoul(tok.substr(0, c)); NS_ABORT_MSG_IF(g >= C.nGw, "bad --exclude gateway " << g);
      EXCL[g] = std::stod(tok.substr(c + 1)); } }
  RngSeedManager::SetSeed(12345); RngSeedManager::SetRun(C.run);

  NodeContainer manet; manet.Create(C.nNodes);
  NodeContainer gws; gws.Create(C.nGw);
  NodeContainer local; local.Create(2 * C.nGw);
  NodeContainer router; router.Create(1); NodeContainer host; host.Create(1);
  ALL_RADIO.Add(manet); ALL_RADIO.Add(gws); ALL_RADIO.Add(local);
  N_MANET = C.nNodes; for (uint32_t g = 0; g < C.nGw; g++) GWN.push_back(gws.Get(g));
  F.assign(ALL_RADIO.GetN() + 2, NodeFeat()); GO.assign(C.nGw, GwObs()); GCOND.assign(C.nGw, "healthy");

  // radio
  WifiHelper wifi; YansWifiChannelHelper ch; YansWifiPhyHelper phy;
  if (C.phy == "80211b" && C.channel == "ideal") {
    wifi.SetStandard(WIFI_STANDARD_80211b);
    wifi.SetRemoteStationManager("ns3::ConstantRateWifiManager", "DataMode", StringValue("DsssRate2Mbps"), "ControlMode", StringValue("DsssRate1Mbps"));
    ch.SetPropagationDelay("ns3::ConstantSpeedPropagationDelayModel");
    ch.AddPropagationLoss("ns3::RangePropagationLossModel", "MaxRange", DoubleValue(C.range));
    ch.AddPropagationLoss("ns3::FriisPropagationLossModel", "Frequency", DoubleValue(2.4e9));
    phy.SetChannel(ch.Create());
  } else {
    double freq = 2.4e9;
    if (C.phy == "80211p") {
      wifi.SetStandard(WIFI_STANDARD_80211p);
      wifi.SetRemoteStationManager("ns3::ConstantRateWifiManager", "DataMode", StringValue("OfdmRate6MbpsBW10MHz"),
                                   "ControlMode", StringValue("OfdmRate3MbpsBW10MHz"), "NonUnicastMode", StringValue("OfdmRate3MbpsBW10MHz"));
      freq = 5.9e9;
    } else {
      wifi.SetStandard(WIFI_STANDARD_80211b);
      wifi.SetRemoteStationManager("ns3::ConstantRateWifiManager", "DataMode", StringValue("DsssRate2Mbps"), "ControlMode", StringValue("DsssRate1Mbps"));
    }
    ch.SetPropagationDelay("ns3::ConstantSpeedPropagationDelayModel");
    ch.AddPropagationLoss("ns3::FriisPropagationLossModel", "Frequency", DoubleValue(freq));
    if (C.channel == "nakagami")
      ch.AddPropagationLoss("ns3::NakagamiPropagationLossModel", "Distance1", DoubleValue(80.0), "Distance2", DoubleValue(200.0),
                            "m0", DoubleValue(3.0), "m1", DoubleValue(1.5), "m2", DoubleValue(1.0));
    ch.AddPropagationLoss("ns3::RangePropagationLossModel", "MaxRange", DoubleValue(C.range));
    phy.SetChannel(ch.Create());
    if (C.phy == "80211p") phy.Set("ChannelSettings", StringValue("{172, 10, BAND_5GHZ, 0}"));
    // preamble detection needs -82 dBm: Friis loss at 300 m and 5.9 GHz is 97.4 dB, so 18.4 dBm leaves 3 dB of margin
    // for fading at the range edge; 25 dBm on the ideal channel (the range cut-off then decides); 9 dBm for 802.11b + fading
    double tx = C.txPower;
    if (tx < 0) tx = C.phy == "80211p" ? (C.channel == "ideal" ? 25.0 : 18.4) : 9.0;
    phy.Set("TxPowerStart", DoubleValue(tx)); phy.Set("TxPowerEnd", DoubleValue(tx));
  }
  WifiMacHelper mac; mac.SetType("ns3::AdhocWifiMac");
  NetDeviceContainer radioDev = wifi.Install(phy, mac, ALL_RADIO);

  // mobility; local nodes fixed 40 m inside the area from their gateway
  MobilityHelper mob;
  ObjectFactory pos; pos.SetTypeId("ns3::RandomRectanglePositionAllocator");
  pos.Set("X", StringValue("ns3::UniformRandomVariable[Min=0|Max=" + std::to_string(C.width) + "]"));
  pos.Set("Y", StringValue("ns3::UniformRandomVariable[Min=0|Max=" + std::to_string(C.height) + "]"));
  Ptr<PositionAllocator> pa = pos.Create()->GetObject<PositionAllocator>();
  mob.SetMobilityModel("ns3::RandomWaypointMobilityModel",
    "Speed", StringValue("ns3::UniformRandomVariable[Min=" + std::to_string(C.minSpeed) + "|Max=" + std::to_string(C.maxSpeed) + "]"),
    "Pause", StringValue("ns3::ConstantRandomVariable[Constant=" + std::to_string(C.pause) + "]"), "PositionAllocator", PointerValue(pa));
  if (C.mobility == "ns2") {   // vehicles from a SUMO trace (ids 0..nodes-1); the allocator above is not used
    Ns2MobilityHelper ns2(C.trace); ns2.Install(manet.Begin(), manet.End());
  } else { mob.SetPositionAllocator(pa); mob.Install(manet); }
  Ptr<ListPositionAllocator> gp = CreateObject<ListPositionAllocator>(), lp = CreateObject<ListPositionAllocator>();
  if (!C.gwPos.empty()) {   // roadside units at given positions; local (parked) nodes 30 m east and west
    std::stringstream ss(C.gwPos); std::string tok; uint32_t k = 0;
    while (std::getline(ss, tok, ';')) { if (tok.empty()) continue; size_t c = tok.find(':');
      NS_ABORT_MSG_IF(c == std::string::npos, "bad --gwPos item " << tok);
      double x = std::stod(tok.substr(0, c)), y = std::stod(tok.substr(c + 1));
      gp->Add(Vector(x, y, 0)); lp->Add(Vector(x + 30, y, 0)); lp->Add(Vector(x - 30, y, 0)); k++; }
    NS_ABORT_MSG_IF(k != C.nGw, "--gwPos must list exactly --gw positions");
  }
  for (uint32_t i = 0; i < C.nGw && C.gwPos.empty(); i++) {
    double s = (i + 0.5) / C.nGw * 2 * (C.width + C.height), x, y, ix, iy;
    if (s < C.width) { x = s; y = 0; ix = 0; iy = 1; } else if (s < C.width + C.height) { x = C.width; y = s - C.width; ix = -1; iy = 0; }
    else if (s < 2 * C.width + C.height) { x = 2 * C.width + C.height - s; y = C.height; ix = 0; iy = -1; } else { x = 0; y = 2 * (C.width + C.height) - s; ix = 1; iy = 0; }
    gp->Add(Vector(x, y, 0));
    lp->Add(Vector(x + 40 * ix + 20 * iy, y + 40 * iy + 20 * ix, 0)); lp->Add(Vector(x + 40 * ix - 20 * iy, y + 40 * iy - 20 * ix, 0));
  }
  MobilityHelper gm; gm.SetPositionAllocator(gp); gm.SetMobilityModel("ns3::ConstantPositionMobilityModel"); gm.Install(gws);
  MobilityHelper lm; lm.SetPositionAllocator(lp); lm.SetMobilityModel("ns3::ConstantPositionMobilityModel"); lm.Install(local);
  MobilityHelper wm; wm.SetMobilityModel("ns3::ConstantPositionMobilityModel"); wm.Install(router); wm.Install(host);
  router.Get(0)->GetObject<MobilityModel>()->SetPosition(Vector(-5000, 0, 0)); host.Get(0)->GetObject<MobilityModel>()->SetPosition(Vector(-6000, 0, 0));

  // stacks: AODV on MANET and local nodes; static (high priority) + AODV on gateways; default on wired nodes
  AodvHelper aodv; Ipv4StaticRoutingHelper sh;
  InternetStackHelper sn; sn.SetRoutingHelper(aodv); sn.Install(manet); sn.Install(local);
  Ipv4ListRoutingHelper lr; lr.Add(sh, 10); lr.Add(aodv, 5);
  InternetStackHelper sg; sg.SetRoutingHelper(lr); sg.Install(gws);
  InternetStackHelper sw; sw.Install(router); sw.Install(host);

  Ipv4AddressHelper ip; ip.SetBase("10.1.0.0", "255.255.0.0"); Ipv4InterfaceContainer radioIf = ip.Assign(radioDev);
  PointToPointHelper p2p; p2p.SetDeviceAttribute("DataRate", StringValue("100Mbps")); p2p.SetChannelAttribute("Delay", StringValue("2ms"));
  NetDeviceContainer rh = p2p.Install(router.Get(0), host.Get(0));
  ip.SetBase("192.168.1.0", "255.255.255.0"); Ipv4InterfaceContainer rhIf = ip.Assign(rh);
  Ipv4Address hostAddr = rhIf.GetAddress(1);
  std::vector<Ipv4Address> gwWired; std::vector<Ptr<PointToPointNetDevice>> gwDev; std::vector<Ptr<RateErrorModel>> gwErr;
  for (uint32_t g = 0; g < C.nGw; g++) {
    NetDeviceContainer d = p2p.Install(gws.Get(g), router.Get(0));
    ip.SetBase(Ipv4Address(("172.16." + std::to_string(g) + ".0").c_str()), "255.255.255.252"); Ipv4InterfaceContainer li = ip.Assign(d);
    gwWired.push_back(li.GetAddress(0)); gwDev.push_back(DynamicCast<PointToPointNetDevice>(d.Get(0)));
    // error model on the router's receiving side of this link (loss towards R); off unless a condition sets it
    Ptr<RateErrorModel> em = CreateObject<RateErrorModel>(); em->SetUnit(RateErrorModel::ERROR_UNIT_PACKET); em->SetRate(0.0);
    em->SetRandomVariable(CreateObject<UniformRandomVariable>());
    d.Get(1)->SetAttribute("ReceiveErrorModel", PointerValue(em)); gwErr.push_back(em);
    Ptr<Ipv4> gv4 = gws.Get(g)->GetObject<Ipv4>(); Ptr<Ipv4StaticRouting> gs = sh.GetStaticRouting(gv4);
    for (int32_t r = gs->GetNRoutes() - 1; r >= 0; r--) {
      Ipv4RoutingTableEntry e = gs->GetRoute(r);
      if (e.GetDestNetwork() == Ipv4Address("10.1.0.0") && e.GetDestNetworkMask() == Ipv4Mask("255.255.0.0")) gs->RemoveRoute(r);
    }
    gs->AddNetworkRouteTo(Ipv4Address("192.168.1.0"), Ipv4Mask("255.255.255.0"), li.GetAddress(1), gv4->GetInterfaceForDevice(d.Get(0)));
  }
  Ptr<Ipv4StaticRouting> hs = sh.GetStaticRouting(host.Get(0)->GetObject<Ipv4>());
  hs->SetDefaultRoute(rhIf.GetAddress(0), host.Get(0)->GetObject<Ipv4>()->GetInterfaceForDevice(rh.Get(1)));

  // agents
  std::vector<std::unique_ptr<NodeAgent>> nodes; std::vector<std::unique_ptr<GwAgent>> gwa;
  for (uint32_t g = 0; g < C.nGw; g++) ADDR2GW[radioIf.GetAddress(C.nNodes + g).Get()] = g;
  for (uint32_t i = 0; i < C.nNodes; i++) { nodes.emplace_back(new NodeAgent()); nodes.back()->Start(manet.Get(i), radioIf.GetAddress(i)); }
  for (uint32_t g = 0; g < C.nGw; g++) { gwa.emplace_back(new GwAgent()); gwa.back()->Start(gws.Get(g), radioIf.GetAddress(C.nNodes + g), g, hostAddr); }
  HbAgent hb; hb.Start(router.Get(0), gwWired);
  Ptr<Socket> sink = UdpSock(host.Get(0), SINK_PORT, MakeCallback(&SinkRx));
  Ptr<UniformRandomVariable> u = CreateObject<UniformRandomVariable>();
  std::vector<uint32_t> idx(C.nNodes); for (uint32_t i = 0; i < C.nNodes; i++) idx[i] = i;
  for (uint32_t i = 0; i < C.nNodes; i++) std::swap(idx[i], idx[u->GetInteger(i, C.nNodes - 1)]);
  for (uint32_t f = 0; f < std::min(C.nFlows, C.nNodes); f++)
    Simulator::Schedule(Seconds(u->GetValue(C.flowStartMin, C.flowStartMax)), &NodeAgent::SendData, nodes[idx[f]].get(), hostAddr);

  // suspect gateway(s) and their conditions
  uint32_t sus = u->GetInteger(0, C.nGw - 1), sus2 = (sus + 1) % C.nGw;
  GCOND[sus] = C.cond; if (!C.cond2.empty()) GCOND[sus2] = C.cond2;
  std::vector<std::unique_ptr<LoadAgent>> loads;
  std::vector<std::unique_ptr<BeaconAgent>> beacons;   // created last, so that the other random draws do not depend on them
  if (C.beaconHz > 0)
    for (uint32_t i = 0; i < C.nNodes; i++) { beacons.emplace_back(new BeaconAgent()); beacons.back()->Start(manet.Get(i)); }
  Simulator::Schedule(Seconds(C.condStart), [] { COND_ON = true; });
  for (uint32_t g = 0; g < C.nGw; g++) {
    const std::string &c = GCOND[g];
    if (c == "lossy10" || c == "lossy30") Simulator::Schedule(Seconds(C.condStart), &SetLoss, gwErr[g], c == "lossy10" ? 0.1 : 0.3);
    else if (c == "flaky") Simulator::Schedule(Seconds(C.condStart), &Flaky, gwErr[g], true);
    else if (c == "slow") Simulator::Schedule(Seconds(C.condStart), &SlowLink, gwDev[g]);
    else if (c == "leave") Simulator::Schedule(Seconds(u->GetValue(C.condStart, C.condStart + 60)), &GwAgent::PowerOff, gwa[g].get());
    else if (c == "overload")
      for (uint32_t k = 0; k < 2; k++) { loads.emplace_back(new LoadAgent()); loads.back()->Start(local.Get(2 * g + k)); }
  }

  Config::Connect("/NodeList/*/$ns3::Ipv4L3Protocol/Tx", MakeCallback(&IpTx));
  Config::Connect("/NodeList/*/$ns3::Ipv4L3Protocol/Rx", MakeCallback(&IpRx));
  if (!C.gwout.empty()) {
    OUT.open(C.gwout);
    OUT << "run,time,gw,data_to,n_src,data_at_h,delay_h,n_src3,src_dr_sd,adv_rx,adv_heard_nodes,adv_first,adv_max_hops,sol_reply_rx,"
           "hb_sent,hb_back,hb_rtt,nb_count,nb_tx,nb_rx,cond,group\n";
  }
  Simulator::Schedule(Seconds(C.window), &Snapshot);

  Simulator::Stop(Seconds(C.simTime)); Simulator::Run();
  std::cout << "SUMMARY nodes=" << C.nNodes << " gw=" << C.nGw << " maxSpeed=" << C.maxSpeed << " run=" << C.run
            << " cond=" << C.cond << " cond2=" << (C.cond2.empty() ? "-" : C.cond2) << " suspect=" << sus << " suspect2=" << (C.cond2.empty() ? -1 : (int)sus2)
            << " generated=" << S.gen << " noGw=" << S.noGw << " relayed=" << S.relayed << " gwDropped=" << S.gwDropped
            << " delivered=" << S.delivered << " pdr=" << (S.gen ? double(S.delivered) / S.gen : 0)
            << " delay=" << (S.delivered ? S.delaySum / S.delivered : 0) << " advTx=" << S.advTx << " solTx=" << S.solTx
            << " hbTx=" << S.hbTx << " hbRx=" << S.hbRx << " loadTx=" << S.loadTx << " beaconTx=" << S.beaconTx
            << " mobility=" << C.mobility << " phy=" << C.phy << " channel=" << C.channel
            << " gwReach=" << (S.reachN ? S.reachSum / S.reachN : 0)
            << " genA=" << S.genA << " noGwA=" << S.noGwA << " deliveredA=" << S.delA << " pdrA=" << (S.genA ? double(S.delA) / S.genA : 0)
            << " delayA=" << (S.delA ? S.delaySumA / S.delA : 0) << " exclude=" << (C.exclude.empty() ? "-" : C.exclude) << std::endl;
  Simulator::Destroy(); return 0;
}
