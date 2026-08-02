#include "updater.h"
#include "update_public_key.h"

#include <assert.h>
#include <stdio.h>
#include <string.h>

int main(void) {
    static const char manifest_text[] =
        "FLUXUP2\n"
        "version=0.2.0\n"
        "image_url=http://10.0.2.2:18080/FLUXKERN.EFI\n"
        "sha256=3dabeb177aab359d3e1577576ee32c484869eb68d54099d4ef2372a0206bfd54\n"
        "size=93184\n"
        "signature=73dea401037c3210d17197cbb1a6d04fa430c78f55e676282617105f90ee82bc"
        "360f50b824def5503d042bad24023724bd5dabda003e1258d491fa331b09d9e4\n";
    FluxUpdateManifest manifest;
    assert(flux_update_parse_manifest(manifest_text, strlen(manifest_text), &manifest) == FLUX_UPDATE_PARSE_OK);
    assert(strcmp(manifest.version, "0.2.0") == 0);
    assert(manifest.size == 93184);
    assert(flux_update_verify_manifest_signature(manifest_text, &manifest, flux_update_public_key));
    char tampered[sizeof(manifest_text)];
    memcpy(tampered, manifest_text, sizeof(manifest_text));
    tampered[18] = '3';
    FluxUpdateManifest tampered_manifest;
    assert(flux_update_parse_manifest(tampered, strlen(tampered), &tampered_manifest) == FLUX_UPDATE_PARSE_OK);
    assert(!flux_update_verify_manifest_signature(tampered, &tampered_manifest, flux_update_public_key));
    assert(flux_update_version_compare("0.2.0", "0.1.9") > 0);
    assert(flux_update_version_compare("1.0.0", "1.0.0") == 0);
    assert(flux_update_version_compare("0.9.9", "1.0.0") < 0);
    static const char abc_sha[] =
        "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad";
    assert(flux_update_sha256_matches((const uint8_t *)"abc", 3, abc_sha));
    assert(!flux_update_sha256_matches((const uint8_t *)"abd", 3, abc_sha));
    puts("arm64 updater core: ok");
    return 0;
}
