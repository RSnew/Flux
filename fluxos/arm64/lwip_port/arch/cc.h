#ifndef FLUXOS_ARM64_LWIP_ARCH_CC_H
#define FLUXOS_ARM64_LWIP_ARCH_CC_H

#include <stddef.h>
#include <stdint.h>

#define BYTE_ORDER LITTLE_ENDIAN
#define LWIP_NO_INTTYPES_H 1
#define LWIP_NO_UNISTD_H 1
#define LWIP_NO_CTYPE_H 1

#define X8_F "02x"
#define U16_F "u"
#define S16_F "d"
#define X16_F "x"
#define U32_F "u"
#define S32_F "d"
#define X32_F "x"
#define SZT_F "u"

#define PACK_STRUCT_BEGIN
#define PACK_STRUCT_END
#define PACK_STRUCT_STRUCT __attribute__((packed))
#define PACK_STRUCT_FIELD(field) field

void flux_lwip_assert(const char *message);
uint32_t flux_lwip_rand(void);

#define LWIP_PLATFORM_DIAG(arguments) do { (void)0; } while (0)
#define LWIP_PLATFORM_ASSERT(message) flux_lwip_assert(message)
#define LWIP_RAND() flux_lwip_rand()

#endif
