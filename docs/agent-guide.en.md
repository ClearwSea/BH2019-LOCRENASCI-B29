# B29 agent quick reference

Read the [universal guide](https://github.com/ClearwSea/BH-LOCRENASCI-Builder/blob/main/docs/agent-guide.en.md). Confirm the user wants the 2019 JP V2.9 client with Chinese resources. Check 32-bit ARM (A32) or x86 (X86) support before building.

1. Use [Windows x64 Builder v1.1.1](https://github.com/ClearwSea/BH-LOCRENASCI-Builder/releases/tag/v1.1.1) or a compatible newer base. Back up `user-data` before upgrading.
2. Download both ZIPs from [B29 V0.3.0](https://github.com/ClearwSea/BH2019-LOCRENASCI-B29/releases/tag/v0.3.0) and verify them against the checksums on that page. Import only Builder-Main. Select the new Supplements ZIP in the B29 window.
3. Ask for the original JP 2.9 APK, JP 190 OBB and CN 2.9 external files directory. See the [input table](../README_ENG.md#start).
4. Verify `receipt.json`. Install the matching APK and import `client-resources.zip` from the same build, including when upgrading. Back up saves before updates. Obtain permission before uninstalling or overwriting data. Leave agreements to the user.
5. Share only redacted diagnostics. Keep private keys, passwords, device identifiers, saves and original clients out of reports. See [AGENTS.md](../AGENTS.md) for development.
