# decompiled/ — empty by design

Every contract in the value path is verified source on Etherscan and was read as
source (see `audit/source/`). No decompilation was required:

- GPv2Settlement 0x9008D19f…ab41 — verified
- GPv2VaultRelayer 0xC92E8bdf…0110 — verified
- Authenticator shell 0x2c4c28dd…8afe — verified (EIP173Proxy)
- Authenticator impl 0x9e7ae8bd…db67 — verified (GPv2AllowListAuthentication)
- Balancer V2 Vault 0xBA12…2C8 — verified (canonical, trusted, not internally audited here)

The settlement's non-proxy status was confirmed by reading its EIP-1967
implementation slot (== 0x0), and the relayer's creator by its on-chain
creation record (contractFactory == the settlement). See
`audit/state/authority_and_config.json`.
