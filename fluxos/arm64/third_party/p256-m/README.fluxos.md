# p256-m in FluxOS

This directory vendors the `p256-m` P-256 ECDSA implementation distributed
with TF-PSA-Crypto/Mbed TLS in the local ESP-IDF 6.1 checkout. The source is
licensed under Apache-2.0 OR GPL-2.0-or-later; FluxOS uses the Apache-2.0 option.

FluxOS removes the Mbed TLS/PSA wrapper guard, supplies a local volatile
zeroizer, and disables key generation/signing because the UEFI image only
needs public-key signature verification. Release signing remains on the host.
