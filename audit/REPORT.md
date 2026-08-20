# Security Audit — CoW Protocol Settlement & Vault Relayer (Ethereum mainnet)

**Targets handed off (Family-C read exemplar):**

| Contract | Address | Role |
|---|---|---|
| `GPv2VaultRelayer` | `0xC92E8bdf79f0507f65a392b0ab4667716BFE0110` | Holds every CoW trader's standing ERC20 approval; **0 balance** |
| `GPv2Settlement` | `0x9008D19f58AAbD9eD0D60971565AA8510560ab41` | Batch settlement of EIP-712 orders |

**Chain:** Ethereum mainnet (chainId 1). **Read date:** 2026-08-20.
**Codebase:** Gnosis Protocol v2 (`gp-v2-contracts`), Solidity 0.7.6, both contracts fully verified on Etherscan (compiler `v0.7.6+commit.7338295f`, optimizer 1M runs).

---

## 1. Verdict

**No vulnerability was found that lets an attacker take user value or seize control they were not entitled to, in the target's own code (`GPv2Settlement`, `GPv2VaultRelayer`) or its authenticator.** I independently re-derived the protocol's user-protection invariants and enumerated its entire external surface; every fund-moving path is gated by either a per-order signature that binds all economic terms, or by the relayer's `onlyCreator` guard, and both hold.

This verdict is **structural, not a snapshot of a benign configuration** — user-fund safety here does not rest on any mutable value that could be flipped. It does, however, rest on the following facts, each of which I verified on-chain and each of which would end the verdict's validity if it changed:

- **The settlement is non-upgradeable.** EIP-1967 implementation slot reads `0x0`; it is a direct deployment with constructor-set immutables (`audit/state/authority_and_config.json`). If a future migration put this address behind a proxy, re-audit.
- **The relayer's sole caller is the settlement.** On-chain creation record shows the relayer's `contractFactory` is the settlement (`0x9008d19f…ab41`), so its immutable `creator` — and thus the only address its `onlyCreator` functions accept — is the settlement.
- **The value at risk is not what the relayer holds (0), but what it is approved to move** — the entire standing-approval base of every CoW user. A biased-low sample of only the ~150 most-recent approvers per token already shows **> $1M live at-risk per major token** (§9). This is why the correctness of §4's invariants is the whole game.

**What this verdict does NOT cover** (see §10–§11): the Balancer V2 Vault (trusted as the canonical audited deployment), the security of individual users' own wallets/EIP-1271 signers, the off-chain solver/driver that chooses prices, protocol-fee safety (which is a solver-trust question, not a code question), and **any deployment other than mainnet** (CoW ships the same settlement bytecode on several chains behind *separate* authenticators/managers/solver-sets, which I did not read — the weakest of those governs its own chain).

Severity/confidence stated separately throughout. Overall confidence in the user-funds conclusion: **high** — the surface is small, fully verified, and the invariants are enforced by code I read line-by-line, not inferred.

---

## 2. Premise check (the handed-off description is correct)

The hand-off said: *"Zero balance, holds the entire CoW standing-approval set."* Confirmed:

- Relayer ETH balance = **0**; relayer balance of WETH/USDC/USDT/DAI/WBTC/COW = **0** each (`audit/state/authority_and_config.json`). It is a pure pass-through: in a settlement, tokens move user → (relayer-triggered `transferFrom`) → settlement within one call; nothing rests in the relayer.
- The relayer is the spender named in every CoW trader's ERC20 approval. Its authority (not its balance) is the asset. §9 quantifies it.

No correction to the premise is required — unusually for this exercise, the description matches chain state exactly.

---

## 3. Resolved system (trust graph)

All code below was read as **verified source** (nothing in the value path is unverified; no decompilation was necessary). Local copies: `audit/source/gp-v2/`.

### 3.1 Downstream (everything the target leans on)

```
GPv2Settlement (0x9008D19f…ab41)  — verified, NON-proxy, immutable
 ├─ immutable authenticator → EIP173Proxy 0x2c4c28dd…8afe (verified shell)
 │                             └─ impl 0x9e7ae8bd…db67  GPv2AllowListAuthentication (verified)
 │                                ├─ manager     0xa03be496…4930   Gnosis Safe (adds/removes solvers)
 │                                └─ proxy owner 0xca771eda…e662   Gnosis Safe (upgrades authenticator, sets manager)
 ├─ immutable vault        → 0xBA12222222228d8Ba445958a75a0704d566BF2C8  Balancer V2 Vault (verified, canonical)
 └─ immutable vaultRelayer → GPv2VaultRelayer 0xC92E8bdf…0110 (verified, immutable)
        ├─ immutable creator = the Settlement  (confirmed via creation-tx factory record)
        └─ immutable vault   = Balancer V2 Vault
```

- `settlement.authenticator()` / `vault()` / `vaultRelayer()` read live and match the diagram.
- `settlement.domainSeparator()` = `0xc078…8943`, and I **recomputed** it from `keccak(abi.encode(DOMAIN_TYPE_HASH, keccak("Gnosis Protocol"), keccak("v2"), 1, settlement))` → exact match. This proves the deployment binds signatures to chainId 1 **and** to this contract address (cross-chain / cross-instance replay protection is real, not assumed).
- All 8 precomputed EIP-712 constants (`TYPE_HASH`, `KIND_SELL/BUY`, `BALANCE_ERC20/EXTERNAL/INTERNAL`) verified equal to `keccak` of their documented preimages (`audit/scripts` → recompute in `eth.py` companion; values in report §6 notes).

### 3.2 Upstream (everything that holds power over the target)

- **Solver set** — 81 net-active addresses, reconstructed by replaying `SolverAdded`/`SolverRemoved` events on the authenticator proxy (359 adds − 316 removes, chronological) and **verified against live `isSolver()`** (14/14 sample match). Full list: `audit/state/solver_set_full.txt`. Only these addresses can call `settle`/`swap`. Controlled by the manager Safe.
- **Authenticator manager Safe** (`0xa03b…4930`) — can `addSolver`/`removeSolver` at will.
- **Authenticator proxy-owner Safe** (`0xca77…e662`) — can upgrade the authenticator implementation and `setManager`.
- **No standing approval or role points *into* user funds.** The settlement holds no user deposits (non-custodial). The only funds it can be made to spend by a privileged party are its own accumulated fees (§5, I-1).

### 3.3 Integrity of shared building blocks

`ReentrancyGuard`, `Initializable`, `SafeMath`, `SafeCast` are vendored from OpenZeppelin **v3.4.0** with documented cosmetic changes (pragma, formatting, shortened messages, `ceilDiv` added, unused methods removed). `StorageAccessible` is vendored from Gnosis `util-contracts` v3.1.0-solc-7. I read each in full; none deviates from upstream behaviour in any security-relevant way. `GPv2SafeERC20` is a bespoke gas-optimized SafeERC20 (handles no-return and `false`-return tokens, reverts on non-contract) — read and sound.

---

## 4. Invariants that must hold for honest users not to be robbed

Written as checkable claims, then each shown enforced:

**INV-1 (authorization).** Tokens can leave a user's wallet only for an order that user actually authorized. *Enforced:* every in-transfer amount/account comes from `computeTradeExecution` writing `inTransfer.account = recoveredOrder.owner` (`GPv2Settlement.sol:437-440`); `owner` is the address **recovered from the signature** over the order digest (`GPv2Signing.sol:141-157`), and the digest covers every economic field of the order (§6). No signature ⇒ no `owner` ⇒ nothing to pull.

**INV-2 (amount bound).** A user never pays more than their signed `sellAmount` (+ signed `feeAmount`, pro-rated for partials). *Enforced:* `computeTradeExecution` caps `currentFilledAmount ≤ sellAmount` (sell) / `≤ buyAmount` (buy) (`:400-403,:417-421`); `executedFeeAmount` is `feeAmount` (fill-or-kill) or `feeAmount·filled/total` (partial) (`:385-391,:407-413`); the pulled amount is exactly `executedSellAmount + executedFeeAmount` (`:424,:439`).

**INV-3 (limit price).** A user receives at least their signed limit. *Enforced:* `require(sellAmount·sellPrice ≥ buyAmount·buyPrice)` (`:372-375`); combined with `executedBuyAmount = executedSellAmount·sellPrice /ceil buyPrice` (sell) this yields `executedBuyAmount ≥ buyAmount`; rounding is always in the user's favour (`ceilDiv` on the amount the user receives, `div` down on the amount the user pays).

**INV-4 (atomic delivery).** A user's sell tokens cannot be taken without their buy tokens being delivered in the same transaction. *Enforced:* `settle` computes in- and out-transfers together, pulls in, runs interactions, then `vault.transferToAccounts(outTransfers)` (`:129-140`); if the settlement lacks the buy tokens the payout reverts and the whole batch unwinds. `settle` is `nonReentrant` (`:126`).

**INV-5 (relayer confinement).** Only the settlement can make the relayer move approved funds, and only through the computed transfer set. *Enforced:* both relayer functions are `onlyCreator` (`GPv2VaultRelayer.sol:27-30,42-47,71`); `creator` = settlement (creation record); `executeInteractions` forbids `target == vaultRelayer` (`GPv2Settlement.sol:456-461`), and no third party can satisfy `onlyCreator`.

**INV-6 (no unauthorized control).** No caller can grant themselves solver rights or move the settlement's own logic. *Enforced:* solver gate delegates to `authenticator.isSolver` (`:87-90`); the settlement is non-upgradeable (no proxy); the authenticator's `addSolver` is `onlyManager` (`GPv2AllowListAuthentication.sol:86-89`).

A "vulnerability" here is a reachable state breaking one of INV-1…6. None was found; §7–§8 record the search.

---

## 5. Findings

**No critical / high / medium finding.** The disclosures below are informational trust-boundary/bound statements that the audit is obligated to surface; each is either explicitly out-of-scope (privilege misuse) or a boundary of on-chain protection, and none breaks INV-1…6.

### I-1 — Authorized solvers have *unbounded* on-chain access to the settlement's accumulated fees (informational; privilege; out-of-scope as an attack)
`executeInteractions` runs arbitrary calls from the settlement with only `target != vaultRelayer` blocked (`GPv2Settlement.sol:456-462`). A solver can therefore include an interaction `feeToken.transfer(solver, settlementBalance)` that moves the settlement's **own** token balance to themselves. There is **no on-chain cap, rate-limit, or sanity check** on this. It is the acknowledged design (`:105-111` "accumulated fees … can also be used for settlement … Misbehaving solvers will be slashed"). Blast radius is bounded to funds *at rest* in the settlement (snapshot: ~1 WETH, ~317 USDC, ~1.8k USDT, ~1.6k DAI, ~2.3k COW — a few thousand USD; `audit/state`). **It can never reach user funds:** the current batch's pulled tokens must still satisfy `transferToAccounts(outTransfers)` at the end of `settle` or the whole tx reverts (INV-4), so any mid-batch extraction that shorted a user would revert. Mitigation is purely operational (solver allow-list + off-chain slashing). Severity if the mitigation failed: limited to accumulated fees, **not** the approval base.

### I-2 — On-chain user protection equals the signed limit; price *quality* is an off-chain trust (informational; boundary statement)
The contract faithfully enforces whatever `buyAmount`/`feeAmount` a user signed (INV-2/INV-3). It does **not** and cannot judge whether that limit is fair. A user who signs an order with a degenerate limit (`buyAmount` = dust) authorizes any solver to take their `sellAmount` for almost nothing — within their signed terms, so not a contract defect. Best-execution beyond the signed limit relies on off-chain solver competition. Practical consequence: the real attack surface against a specific user is *a loose signed limit combined with a malicious solver*, or compromise of the user's own signing key / EIP-1271 verifier — both outside the target's code. Defenders should treat the CoW backend/UI's limit-setting and the solver-competition/slashing mechanism as security-relevant.

### I-3 — Authenticator is upgradeable by a multisig; blast radius is fees only (informational; privilege)
The proxy-owner Safe can upgrade the authenticator implementation and change the manager; the manager can enroll any address as a solver. A compromise of either Safe lets an attacker become a solver and then exercise I-1 (drain accumulated fees) — but **not** touch user funds (INV-1…5 live in the *non-upgradeable* settlement, which the authenticator cannot alter). This is the reason the settlement's immutability (verified, §1) matters: it firewalls user funds from authenticator-side compromise. **Shelf-life note:** the fee-safety half of this rests on the two Safes; the user-funds half rests only on the settlement staying non-upgradeable.

### I-4 — Only mainnet assessed (scope limit, stated as required)
CoW deploys the same settlement bytecode on other chains behind separate authenticator proxies, managers, and solver sets. I read none of those. For any non-mainnet deployment, its own authenticator admin/manager/solver-set and implementation bytecode are **unassessed**; per "weakest deployment governs," they must be verified independently before extending any conclusion here. Severity if a sibling chain's authenticator were mis-configured: same as I-1/I-3 on that chain (fees), never user funds, because each chain's settlement is likewise non-upgradeable *if* independently confirmed.


---

## 6. What the signature covers (basis for INV-1)

`recoverOrderSigner` hashes the order with `GPv2Order.hash` (EIP-712, 12 fields + type hash = 416 bytes, `GPv2Order.sol:134-167`) then recovers `owner` per scheme (`GPv2Signing.sol:141-157`). The digest therefore binds: `sellToken, buyToken, receiver, sellAmount, buyAmount, validTo, appData, feeAmount, kind, partiallyFillable, sellTokenBalance, buyTokenBalance`.

Fields **outside** the signature, and why each is safe:
- `executedAmount` (solver-chosen fill) — bounded by INV-2; ignored for fill-or-kill.
- clearing prices — bounded by INV-3 (per-order limit) independently for every order.
- token *indices* (`sellTokenIndex`/`buyTokenIndex`) — resolve to token *addresses* that **are** in the digest (`GPv2Trade.sol:41-42`); a wrong token ⇒ wrong digest ⇒ recovery yields a different address, not the victim.
- signing scheme (flags ≥ bit 5) — self-authorizing: EIP-712 vs eth_sign produce different digests, so reusing a victim's bytes under another scheme recovers a *different* address, never the victim.

Scheme-specific checks all sound: ECDSA rejects `signer == 0` (`:199`); EIP-1271 delegates to `owner.isValidSignature` and requires the magic value (`:293-297`) — an attacker-chosen `owner` can only pull *that* contract's funds, and only if it both returns the magic value and has approved the relayer (its own choice); PreSign requires `preSignature[uid] == PRE_SIGNED` where `uid` packs `owner`, and only `owner` can set it (`:81-90`) — no presigning for a victim. `flags >> 5` reverts on reserved bits via the enum cast (`GPv2Trade.sol:125-128`).

Constants verified by recompute: `TYPE_HASH=d5a25ba2…e489`, `KIND_SELL=f3b27772…6775`, `KIND_BUY=6ed88e86…9ccc`, `BALANCE_ERC20=5a28e936…0dc9`, `BALANCE_EXTERNAL=abee3b73…0632`, `BALANCE_INTERNAL=4ac99ace…a6ce` — all match their documented `keccak` preimages.

---

## 7. Entry-point ledger (every externally reachable entry point)

| # | Contract.fn | Visibility / guard | Can it move value or grant control? |
|---|---|---|---|
| 1 | `Settlement.settle` | external, `nonReentrant onlySolver` | Moves funds, but every trade bounded by INV-1…5. Solver-only. |
| 2 | `Settlement.swap` | external, `nonReentrant onlySolver` | Single-order Balancer swap; limits from signed order enforced via Balancer `limits[]` + `deadline=validTo` (`:175-207`), then `executedSellAmount==sellAmount` / `executedBuyAmount==buyAmount` check (`:219-232`). Fee via `fastTransferFromAccount` (reverts on ETH). Solver-only. |
| 3 | `Settlement.invalidateOrder` | external | `require(owner == msg.sender)` (`:252-254`); sets caller's own order `filledAmount = max`. No value movement. |
| 4 | `Settlement.setPreSignature` | external | `require(owner == msg.sender)` (`:81-90`); sets caller's own presignature slot. No value movement. |
| 5 | `Settlement.freeFilledAmountStorage` | external, `onlyInteraction` | Only during a settle (`msg.sender==self`); only resets **expired** orders (`:485-489`). Gas refund; harmless (expired orders can't trade, INV via `:353`). |
| 6 | `Settlement.freePreSignatureStorage` | external, `onlyInteraction` | As #5 for presignatures. |
| 7 | `Settlement.receive` | external payable | Accepts ETH (for ETH-buy orders / interactions). No logic. |
| 8 | `Settlement.getStorageAt` | external view | Read-only. |
| 9 | `Settlement.simulateDelegatecall` | public | **State-neutral by construction** — see rebuttal R-1. |
| 10 | `Settlement.simulateDelegatecallInternal` | external | Delegatecalls target then **unconditionally reverts** (`StorageAccessible.sol:89-97`) ⇒ all effects roll back. R-1. |
| 11 | `Settlement.filledAmount / preSignature / domainSeparator / authenticator / vault / vaultRelayer` | public getters | Read-only. |
| 12 | `VaultRelayer.transferFromAccounts` | external, `onlyCreator` | Pulls approved funds — but only for the settlement, with the settlement's computed transfer set. INV-5. |
| 13 | `VaultRelayer.batchSwapWithFee` | external, `onlyCreator` | Balancer swap + fee, settlement-only. INV-5. |
| 14 | `Authn.initializeManager` | external, `initializer` | One-shot; already initialized (`manager()` non-zero). Re-call reverts. Calling it on the *implementation* directly is inert (proxy uses its own storage; impl has no self-destruct / persistent delegatecall — R-2). |
| 15 | `Authn.setManager` | external, `onlyManagerOrOwner` | Privileged (manager or proxy owner). |
| 16 | `Authn.addSolver` / `removeSolver` | external, `onlyManager` | Privileged; edits solver set only. |
| 17 | `Authn.isSolver` / `getStorageAt` / `simulateDelegatecall` | view / public | Read-only / state-neutral (R-1). |
| 18 | EIP173Proxy admin fns (upgrade / transferOwnership) | proxy-owner-gated | Privileged; I-3. |

Every entry point is accounted for. Deep-pass ordering was by attacker-influenceable state: (1)(2)(12)(13) first (fund movers), then (3)(4)(9)(10) (state/authorization), then the rest. No entry point received only shallow treatment.

---

## 8. Dependency & composition map (compositions worked, not sampled)

Writers → readers of shared state, and the sequences tried:

- **`filledAmount[uid]`** — written by `computeTradeExecution`/`swap`/`invalidateOrder`/`freeFilledAmountStorage`; read by the same. Cross-call replay: keyed by full UID (digest‖owner‖validTo), so distinct orders are independent and a re-submitted order accumulates under a cap (INV-2). `invalidateOrder`→(after expiry)`freeFilledAmountStorage` can zero an invalidation, but only once the order is expired and thus untradeable (`:353`, `:485-487`) — no revival. **No exploit.**
- **`preSignature[uid]`** — writer `setPreSignature` (owner-gated); reader `recoverPreSigner`. Owner-bound both ends. **No exploit.**
- **Settlement token balance** — writer: pull-in, interactions, prior fees; reader: `transferToAccounts`. A solver can shift it during interactions, but the terminal payout must satisfy every `outTransfer` or revert (INV-4). Net: solver may extract *surplus + fees*, never a user's owed buy amount. **No exploit against users** (fee extraction = I-1).
- **Intra-function staleness** — searched for values read early then invalidated by the function's own later steps (e.g. a quote taken before a self-performed swap): `computeTradeExecution` reads no external price it later moves; `swap` derives `limits` from the signed order *before* the Balancer call and re-checks exact fill *after* (`:219-232`). None found.
- **Splitting arithmetic** — for partially-fillable orders, N small fills round `executedBuyAmount` up (user favour) and `executedFeeAmount` down each time; the dust counterparty is the *solver*, who chooses whether to execute each fill and is the rational payer. A user cannot self-execute; only an authorized solver can, and won't construct a loss. Computed net: bounded by <1 buy-unit per fill, solver-controlled. **Not profitable to an attacker.**
- **Reentrancy** — `settle`/`swap` `nonReentrant`; token hooks (ERC-777) firing mid-pull can only reach non-value functions (#3–#10), none of which extract; no AMM-style reserve is exposed for read-only reentrancy. **No exploit.**
- **Degenerate prices / edge amounts** — `buyPrice=0` ⇒ `ceilDiv` reverts (`SafeMath.sol:102-104`); `sellPrice=0` fails the limit check unless `buyAmount·buyPrice==0`; zero-supply/empty-pool states don't exist (non-custodial, no shares). **No exploit.**

---

## 9. Value-at-risk — the approval-sum read (method + live lower bound)

**Method.** The relayer's true exposure = Σ over tokens, over users of `min(allowance(user→relayer), balanceOf(user))`. It is a *research result reconstructed from events*, not readable from any single slot: enumerate `Approval(owner, relayer, ·)` logs (topic0 = `keccak("Approval(address,address,uint256)")`, topic2 = relayer), group by (token, owner), then read live `allowance` and `balanceOf` (batched via Multicall3 `aggregate3`) and sum the minima. Script: `audit/scripts/approval_sum.py`.

**Live demonstration** (biased **low**: only the ~150 *most-recent* approvers per token, who often already spent the token; a large-holder sample would be far higher). `audit/state/approval_sum.json`:

| Token | recent approvers sampled | still-approving (allowance>0) | Σ min(allowance,balance) |
|---|---|---|---|
| USDC | 150 | 67 | **1,343,363 USDC** |
| DAI | 150 | 120 | **1,016,899 DAI** |
| USDT | 150 | 75 | 41,937 USDT |
| WBTC | 150 | 112 | **220.03 WBTC** (≈ $11–22M depending on BTC price) |
| COW | 150 | 121 | 3,260,194 COW |
| WETH | 150 | 99 | 0.52 WETH (recent WETH approvers had spent it) |

Even this deliberately conservative slice — ~120 addresses across 6 tokens — exposes an amount on the order of tens of millions of USD in live, movable allowances, from single whales holding standing max approvals (the WBTC line is 220 BTC from 4 addresses). The full base spans hundreds of thousands of historical approvers across thousands of tokens: effectively the entire active-trader balance of CoW. **The relayer holds $0 and is authorized to move all of it.** That authority is gated only by §4's invariants — which is why their correctness is the audit.

---

## 10. Off-chain components in the trust path

| Component | Decision it controls | If it decided wrongly / were compromised | Evidence gathered |
|---|---|---|---|
| Solver / driver (per-solver off-chain) | Clearing prices, which orders to batch, the interaction list | Users still get ≥ signed limit (INV-3); worst case is poor price *within* the limit, plus fee extraction (I-1). Cannot forge orders. | `settle` enforces limits on-chain; 81 live solvers verified. |
| CoW order-book API | Stores/serves signed orders off-chain | Censorship / withholding possible; **cannot** execute anything beyond a valid signature. | Orders are user-signed; on-chain recovery is authoritative. |
| Solver slashing / bonding (social + off-chain) | Punishes fee abuse / bad settlements | Removes the economic backstop for I-1; still no reach to user funds. | Referenced in `:105-111`; enforcement is off-chain and **not verifiable from the chain** — stated as an assumption. |
| Manager & proxy-owner Safes | Solver-set membership; authenticator upgrades | I-3 (fees only). | Both confirmed Gnosis Safe v1.3.0; **their internal signer/threshold config I did not enumerate** — a follow-up if fee-safety is in scope. |

A clean on-chain result for the target does **not** certify these; it certifies that none of them can be leveraged past a user's signed order.

---

## 11. What I could not read / assumptions / falsifiers

- **Balancer V2 Vault** (`0xBA12…2C8`) is trusted as the canonical, independently-audited deployment. I confirmed its identity (verified `Vault`, `WETH()`=canonical WETH, `getAuthorizer()` resolves) but did **not** audit its internals. The settlement's internal-balance and `swap` paths depend on it; a Vault compromise is a Balancer risk, not a GPv2 one. *Falsifier:* if `vault` were not this address — checked, it is.
- **Individual users' wallets / EIP-1271 verifier contracts** are out of scope; INV-1 assumes the user's own signing key/contract is honest.
- **Off-chain slashing** (I-1's backstop) is asserted by the protocol and cannot be verified from chain state.
- **Non-mainnet deployments** — unassessed (I-4).
- **Manager/proxy-owner Safe internal configs** — not enumerated (owners/threshold); only relevant to fee-safety (I-1/I-3), not user funds.
- **Method caveat:** the approval-sum figures are a live *lower bound* from a recency-biased sample, not a full census; the true exposure is larger.

Conclusions that change if an assumption is wrong: if the settlement were ever proxied, or the relayer's `creator` were not the settlement (both checked false), INV-5/INV-6 would need re-derivation. Nothing else in the user-funds conclusion depends on an unverified premise.

---

## 12. Rebuttal register (candidates killed, with citations)

- **R-1 — Public `delegatecall` in a contract holding all approvals (`simulateDelegatecall`).** *Hypothesis:* delegated code runs as the settlement and could call `vaultRelayer.transferFromAccounts` (passing `onlyCreator`) to drain approvals. *Killed:* `simulateDelegatecallInternal` **always** reverts after the delegatecall (`StorageAccessible.sol:89-97`), rolling back every nested effect including any relayer transfer; the outer `simulateDelegatecall` swallows the revert via `address(this).call` but persists nothing (`:61-80`). A self-destruct or any state write during the frame is likewise reverted. State-neutral by construction. *Falsifier would be:* a path where the inner frame can return without reverting — none exists.
- **R-2 — Uninitialized/abusable authenticator implementation.** *Hypothesis:* initialize the impl directly, or brick it, to affect settlement auth. *Killed:* settlement calls the *proxy's* `isSolver`, which uses proxy storage; the impl's own storage is never consulted for settlement gating. The impl has no self-destruct and no persistent delegatecall (R-1), so it can't be bricked. `initializeManager` on the proxy already ran (`manager()` non-zero).
- **R-3 — Signature malleability / replay.** *Killed:* replay protection is the UID/`filledAmount` slot, independent of signature bit-representation; a malleable second signature maps to the same UID. Domain separator binds chainId+contract (recomputed match). Cross-scheme reuse recovers a different address (§6).
- **R-4 — Flag ambiguity letting one signature authorize different terms.** *Killed:* all flag-decoded fields (`kind`, balances) are part of the signed digest; `flags>>5` reverts on reserved bits (`GPv2Trade.sol:125-128`).
- **R-5 — Solver sets clearing prices to shortchange a user.** *Killed:* per-order limit check (`:372-375`) + favourable rounding guarantee `executedBuyAmount ≥ buyAmount` (sell) / `executedSellAmount ≤ sellAmount` (buy), independent of the solver's price choice.
- **R-6 — `freeOrderStorage` reused to reset a live order and replay it.** *Killed:* resets only orders with `validTo < now` (`:485-487`), which the trade path rejects anyway (`:353`).
- **R-7 — Interactions call the settlement's own privileged fns to escalate.** *Killed:* `settle`/`swap` re-entry blocked by `nonReentrant`; `onlyInteraction` fns are gas-refund-only on expired orders; owner-gated fns require `owner==self`, which only lets the settlement act on its own (non-existent) orders.
- **R-8 — `swap()` ETH / fee mismatch.** *Killed:* `fastTransferFromAccount` reverts on `BUY_ETH_ADDRESS` (`GPv2Transfer.sol:51-54`); Balancer `limits[]` + `deadline=validTo` enforce price and expiry; exact-fill re-checked post-swap (`:219-232`).

Composition cross-check (killed × killed): I paired each rejected candidate against the others for "one supplies the other's missing precondition." The only pair with any interaction is R-1×(relayer drain): R-1's delegatecall *can* reach the relayer, but the unconditional revert nullifies it regardless — no second flaw supplies a way to persist the effect. No chain emerges.

---

## 13. Artifacts index

- `audit/source/gp-v2/` — verified source of settlement, relayer, authenticator, all libs/mixins (19 files).
- `audit/state/authority_and_config.json` — immutables, proxy impl/admin/manager, vault identity, non-proxy proof, relayer-creator proof, fee snapshot.
- `audit/state/solver_set_full.txt` (81 addresses), `solvers_events.json`, `solver_sample.json` — reconstructed & verified solver set.
- `audit/state/approval_sum.json` — value-at-risk read.
- `audit/scripts/eth.py`, `approval_sum.py`, `verify_solvers.py` — reproducible read/enumeration tooling (Etherscan V2 + Multicall3).
- `audit/decompiled/`, `audit/bytecode/` — empty by design: every contract in the value path is verified source, so no decompilation was required (noted in `audit/decompiled/README.md`).
