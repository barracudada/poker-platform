# Poker Platform Backend

Realtime backend for an online Texas Hold’em platform designed with strong financial guarantees, deterministic gameplay execution, and actor-based concurrency.

The system is currently in the transition phase from infrastructure completion to realtime gameplay stabilization.

---

# Overview

This project implements a high-integrity backend for multiplayer poker with the following priorities:

- **Financial correctness is non‑negotiable**
- **Deterministic realtime gameplay**
- **Crash safety**
- **Strict state ownership**
- **Concurrency without race conditions**

The architecture intentionally favors correctness over premature scalability.

Future client target: **Telegram WebApp**, though the backend is transport-agnostic.

---

# Core Principles

## Postgres Owns Money — Nothing Else

The database is the single source of truth for all financial state.

Game state is never persisted as a primary recovery mechanism.

This prevents:

- double spending
- ledger divergence
- escrow inconsistencies
- reconciliation failures

Changing this model would require a fundamental redesign of the platform.

---

## Actor-Isolated Tables

Each poker table runs inside its own actor and exclusively owns:

- the poker engine instance
- player seats
- hand lifecycle
- broadcasts
- table stacks

There is **no shared mutable game state** across tables.

Benefits:

- deterministic execution
- ordered actions
- race-condition elimination
- simplified concurrency

---

## In-Memory Engine

The poker engine lives entirely in memory and is controlled only by the `TableActor`.

This guarantees:

- strict turn ordering
- predictable state transitions
- low latency gameplay

Accepted risk:

> Actor crash aborts the current hand (engine persistence is intentionally not implemented in the MVP phase).

---

# Architectural Invariants (DO NOT VIOLATE)

These rules define the safety model of the system.

### Financial Flow

```
Wallet → Escrow → Chips
```

- Wallet funds are durable
- Escrow locks player capital
- Chips exist only at the table level

---

### Append-Only Ledger

The ledger is immutable and protected with idempotency enforcement.

Guarantees:

- auditability
- replay protection
- financial traceability

---

### Single-Table Chip Ownership

A player may hold chips at **only one table** simultaneously.

This prevents capital duplication across actors.

---

### Hand Lifecycle

A hand is considered active while:

```
street != ENDED
```

This acts as the canonical lifecycle guard across reconnects, auto-start logic, and leave handling.

---

### Disconnect ≠ Leave

Temporary network loss does **not** release the seat or chips.

The actor distinguishes between:

- transient disconnect
- intentional leave

This preserves deterministic player lifecycle behavior.

---

### Frequent Stack Persistence

Stacks are persisted aggressively to minimize crash-gap financial exposure.

Write optimization is intentionally deprioritized in favor of safety.

---

# System Topology

Current architecture follows a **modular monolith** design.

## Major Components

- HTTP / Authentication (JWT)
- Native WebSocket realtime layer
- Actor runtime
- Poker engine
- Financial subsystem
  - wallet
  - escrow
  - ledger

No distributed infrastructure is used at this stage.

This is a deliberate decision to avoid premature scaling complexity.

---

# State Strategy

## Source of Truth

| Domain | Storage |
|--------|--------|
| Money | Postgres |
| Game state | Memory |

## Consistency Model

- **Strong consistency** for financial data
- **Actor-serialized consistency** for gameplay

Engine state is ephemeral.
Financial state is durable.

---

# Data Layer

**Database:** Postgres via `asyncpg`

Primary structures:

- `wallet_ledger` — append-only
- `table_balances`
- `table_ledger`

Explicitly NOT used:

- CQRS
- Event sourcing
- Engine persistence

These may be reconsidered only if recovery requirements grow.

---

# Realtime Architecture

Transport: **Native WebSockets**

Data flow:

```
Client → WebSocket → TableActor → Engine → Persist stacks → Broadcast
```

### Ordering

Actor serialization guarantees ordered gameplay actions.

### Broadcast Safety

Broadcast is hardened against single-socket failure to prevent cascade disconnects.

### Reconnect Strategy

State is reconstructed using snapshots.

Goals:

- deterministic recovery
- seat preservation
- stack correctness

---

# Key Engineering Decisions

| Decision | Driver |
|--------|---------|
| Actor-per-table | deterministic concurrency |
| DB authoritative only for money | financial correctness |
| No microservices | avoid premature scaling |
| Frequent persistence | crash safety |
| Snapshot reconnect | deterministic rebuild |
| User-level presence | multi-tab safety |
| Leave-after-hand | poker semantics |

---

# Rejected Approaches

### Microservices / Distributed Actors
Rejected due to early-stage complexity.
Valid when multi-node scaling becomes necessary.

### CQRS / Event Sourcing
Rejected as overengineering for MVP.
Revisit if engine persistence is required.

### Engine State in Database
Rejected because of latency and operational complexity.

### Write Optimization Before Correctness
Financial safety always wins.

---

# Current Implementation Status

## Implemented

- wallet + ledger with idempotency
- escrow system
- actor runtime
- engine integration
- JWT authentication
- WebSocket tables
- broadcast hardening
- snapshot mechanism
- leave lifecycle
- multi-tab presence
- blind persistence
- canonical hand state

## Partially Implemented

- reconnect robustness
- snapshot completeness validation
- broadcast verification
- multiplayer lifecycle testing

## Designed (Not Fully Validated)

- force leave + auto cashout
- turn timer
- deterministic reconnect behavior

## Conceptual

- Telegram client
- horizontal scaling
- rake / house logic

---

# Known Risks

- No hand recovery → actor crash aborts tables
- Possible realtime state divergence
- Memory leaks from socket management
- Actor lifecycle races
- Write amplification
- Single-node scaling ceiling

---

# Engineering Focus (Current Phase)

The system is exiting the infrastructure stage and entering **gameplay integrity validation**.

Primary focus areas:

- snapshot accuracy
- broadcast delivery guarantees
- actor state transitions
- multiplayer hand validation
- socket cleanup correctness

---

# Immediate Next Steps

1. Fix snapshot and socket defects
2. Run actor-level integration tests
3. Validate full multiplayer hand lifecycle
4. Implement turn timer
5. Add auto-cashout on force_leave
6. Build a minimal non-Telegram test client

---

# Assumptions

- The poker engine is deterministic and stable
- Actor serialization is sufficient for concurrency
- Financial writes succeed atomically
- Tables fit within single-node resources
- Reconnect frequency is manageable without distributed presence

---

# Unknowns / Open Questions

- Target concurrency
- Latency SLOs
- Deployment topology
- Observability strategy
- Backpressure handling
- Failure orchestration
- Partition tolerance expectations

---

# Guidance for Future Engineers

When working with this codebase:

**Do NOT redesign:**

- actor-per-table model
- DB as the money source of truth
- in-memory engine ownership
- wallet → escrow → chips flow
- append-only ledger
- single-table chip invariant
- frequent stack persistence
- disconnect ≠ leave semantics

Violating these constraints risks breaking the financial safety model.

---

# Project Philosophy

This system is engineered around a single idea:

> **Correctness first. Scale later.**

Financial platforms do not tolerate ambiguity, and realtime multiplayer systems do not tolerate nondeterminism.

Every architectural choice reflects those realities.

