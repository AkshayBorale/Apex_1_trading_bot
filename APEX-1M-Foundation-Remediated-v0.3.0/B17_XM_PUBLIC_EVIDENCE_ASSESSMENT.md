# B-17 — XM Public Evidence Assessment

**Assessment date:** 2026-12-05  
**Assessment type:** Public-source documentary research only  
**Repository decision baseline:** `c8b02394dd0b4b3b9476461ab9370501b6485669`  
**Decision standard:** `B17_STRICT_BROKER_ORIGIN_EVIDENCE_OWNER_DECISION.md`  
**Status:** B-17 BLOCKED — Class A broker-origin evidence not demonstrated

## 1. Executive conclusion

The public XM and MetaTrader materials reviewed for this assessment establish that XM offers MetaTrader 5, supports Expert Advisors, and provides account statements/trade confirmations through its Online Trading Facility. MetaTrader 5 also documents an optional extended-authentication certificate mechanism.

The reviewed material does **not** establish a broker-signed, machine-verifiable account-state snapshot or event stream satisfying APEX-1M's Class A requirements. In particular, it does not document a broker-controlled payload-signing trust root for account/equity/positions/orders/history, signed completeness and pagination semantics, broker-signed monotonic sequence/high-water values, or a public protocol for independent verification of those properties.

This is a bounded negative finding: the required protocol was not demonstrated by the public sources reviewed. It is **not** proof that XM cannot provide a private, partner-only or account-specific facility. That question requires a written response and technical evidence from the exact XM legal entity/server that services the account.

**Decision:** Do not infer Class A availability. Keep B-17 BLOCKED and automated risk approval fail-closed until the evidence package in §5 is received and independently reviewed.

## 2. Sources reviewed and what they establish

### 2.1 XM MT5 product page

Source: https://www.xm.com/mt5

The official XM page advertises MT5, Expert Advisor support, desktop/mobile/web platform availability and platform security/back-up messaging.

**What this establishes:** XM offers MT5 and supports EAs on the advertised platform.

**What it does not establish:** A signed account-data API, a broker-origin snapshot format, API key/certificate provisioning for signed account payloads, a signed sequence or completeness contract, or a verifiable broker trust root for account observations.

### 2.2 MetaTrader 5 extended authentication

Source: https://www.metatrader5.com/en/terminal/help/start_advanced/extended_authorization

MetaTrader's documentation describes extended authentication using SSL certificates. The described flow generates a client key pair, sends the public key to the trade server, and has the server issue a certificate signed with its private key based on account data. The certificate is then used as an additional authentication factor when connecting.

**What this establishes:** MT5 has a certificate-based client/server account-authentication option, if enabled by the server.

**Critical distinction:** This is an authentication mechanism for the client connecting to a trading account. The documentation does not describe each account snapshot, position list, order list, deal-history response, equity value, or completeness statement being signed by the broker for later independent verification. It therefore does not satisfy Class A payload-origin authentication by itself.

Do not conflate:
- a server-signed client certificate used to authenticate a client; and
- a broker-signed data payload used to authenticate the origin and integrity of each account-state observation.

They are different protocol properties.

### 2.3 XM Global client agreement — trade confirmations and account information

Source: https://cloud.xm-cdn.com/static/pdf/System-PDFs/XMGlobal-Client-Agreement-Terms-and-Conditions-of-Business.pdf

The reviewed agreement's §§37–38 describe trade confirmations and account statements posted to XM's Online Trading Facility, daily/monthly account activity reports, ticket numbers, rates, margin, P&L, current open positions and pending orders. It says updated account information is normally updated periodically during dealing hours and in any event no more than 24 hours after activity. It also says XM may withdraw or amend account information and that the client must verify its contents.

**What this establishes:** The agreement describes an online-facility reporting channel and categories of account information.

**What it does not establish:** Machine-readable cryptographic signatures, signed snapshot consistency, stable pagination/cursors, complete-history proofs, anti-replay sequence/high-water semantics, signed account/server identity, or signed real-time freshness guarantees suitable for APEX automated risk gates.

The stated periodic/24-hour reporting language is not evidence of a real-time, complete, atomic account snapshot. It must not be used to infer that the reporting facility is suitable for scalping-time risk decisions.

## 3. Class A requirement comparison

| Required property | Public evidence reviewed | Assessment |
|---|---|---|
| Broker-controlled payload-signing trust root | No account-state payload signing protocol identified | NOT DEMONSTRATED |
| Signed broker/server/account identity in each payload | No signed payload schema identified | NOT DEMONSTRATED |
| Canonical signed account-state fields | No signed snapshot schema identified | NOT DEMONSTRATED |
| Broker-authenticated timestamp and monotonic sequence | No account-data signed time/sequence contract identified | NOT DEMONSTRATED |
| Anti-replay and rollback/high-water semantics | No such account-data contract identified | NOT DEMONSTRATED |
| Query scope, pagination and completeness proof | Online reports are described; cryptographic completeness proof is not | NOT DEMONSTRATED |
| Signed positions/orders/deal-history state | Report categories are described; signed payloads are not | NOT DEMONSTRATED |
| Key rotation/revocation and historical verification | No account-payload signing key lifecycle identified | NOT DEMONSTRATED |
| Independent sample verification | No signed samples supplied or reviewed | NOT AVAILABLE |
| XM MT5 and EA support | Official XM product page advertises both | ESTABLISHED, but unrelated to Class A payload proof |

## 4. What must not be inferred

1. MT5 TLS/encrypted transport does not, by itself, prove broker-origin signatures on each payload.
2. MT5 extended authentication does not, by itself, authenticate account-data payloads for later independent verification.
3. An XM online statement may be contractually significant evidence for a client, but that does not establish a cryptographic machine-verifiable payload format.
4. A PDF statement, portal download, screenshot, terminal report, local collector output or locally signed copy is not automatically Class A.
5. A public search that finds no documented API is not proof that no private API or institutional integration exists.
6. A partner API, if one exists, is not automatically sufficient; it must meet every required identity, signature, freshness, completeness and economic-semantics criterion.

## 5. Required written inquiry to XM

The account owner should request a written technical response from the exact XM contracting entity and MT5 server/provider for the account. Ask XM to answer each item explicitly:

1. Does XM provide any retail, institutional, partner or account-specific machine interface that returns account balance/equity, margin, open positions, pending orders, executed deals and complete order/deal history?
2. Does XM cryptographically sign the returned account-data payload itself, or only authenticate/encrypt the client-server connection?
3. If payloads are signed, provide the protocol/version specification, canonical serialization, exact signed fields, signature algorithm, domain separation and representative redacted signed samples.
4. Who controls the signing private key? How is the public trust root delivered and authenticated independently? How are key IDs, rotation, revocation, compromise and historical verification handled?
5. Are broker legal entity, server/environment, account identity, account currency and account mode bound into each signed response?
6. Does every response include a broker-authenticated timestamp and monotonic sequence/epoch? What prevents replay, stale replica responses and rollback after restore/failover?
7. How are pagination, cursors, retention limits, partial results, query errors, late corrections and authoritative absence represented and authenticated?
8. Can XM provide an atomic or otherwise formally bounded snapshot across equity, balance, positions, pending orders and history? What are the consistency and capture-window guarantees?
9. What are the authoritative semantics for equity, floating P&L, commissions, swaps, fees, trading date, rollover and symbol contract/tick metadata?
10. Can XM provide official documentation, a test endpoint or test account, and positive/negative signed samples for independent verification?
11. If the capability is unavailable to retail accounts, is it available under another commercial arrangement, and what exact legal entity, account type and contract would govern it?

Request a written response that distinguishes “encrypted/authenticated transport” from “broker-signed data payloads.” Do not accept a generic statement that MT5 is secure or supports SSL as proof of Class A.

## 6. Decision outcomes

- **If XM provides a qualifying protocol:** Freeze the exact protocol and trust-root artifacts, obtain representative samples, then commission independent cryptographic, identity, freshness, completeness and economic-semantics review. Do not integrate until separately authorized.
- **If XM provides an API without signed payloads:** It remains Class B or another explicitly bounded transport/local-observation class under the current policy; it does not meet Class A.
- **If XM confirms no qualifying capability:** Record the capability as unavailable for the account/entity and keep automated broker-state approvals blocked. Do not weaken the owner policy implicitly.
- **If XM does not answer or supplies incomplete documentation:** Status remains UNKNOWN / NOT DEMONSTRATED; fail closed.

## 7. Scope and limitations

This assessment used publicly accessible documentation only. No XM account was accessed. No login, terminal, EA, API, portal session, network endpoint, private support channel, partner interface, VPS or broker diagnostic was accessed. No signed sample, certificate chain, API response, packet capture or cryptographic artifact was supplied. No implementation or dynamic test was performed.

This assessment is not an independent third-party security audit and does not close B-17.

**Current gate:** B-17 BLOCKED; B-18 BLOCKED; G1 BLOCKED; SHADOW_SIM ONLY; implementation NOT READY.
