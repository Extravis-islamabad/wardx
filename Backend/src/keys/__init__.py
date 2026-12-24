"""Key management: the master-key provider seam and per-tenant keys.

Every encryption in PAMX goes through a ``KeyProvider``; nothing else touches
raw key-encryption keys. The master key is in the configuration or in an HSM (PKCS#11);
cloud KMS and TPM providers can implement the same interface later
(Backend/TENANCY_KEYS.md §4).
"""
