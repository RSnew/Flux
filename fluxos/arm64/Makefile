ROOT := $(abspath ../..)
BUILD := $(CURDIR)/build

LLVM_PREFIX ?= $(lastword $(sort $(wildcard /opt/homebrew/Cellar/llvm/*)))
CLANG ?= $(LLVM_PREFIX)/bin/clang
LLD_LINK ?= $(firstword $(wildcard $(HOME)/.rustup/toolchains/*-aarch64-apple-darwin/lib/rustlib/aarch64-apple-darwin/bin/gcc-ld/lld-link))
LLVM_READOBJ ?= $(LLVM_PREFIX)/bin/llvm-readobj
PYTHON ?= python3

QEMU ?= /opt/homebrew/bin/qemu-system-aarch64
QEMU_EFI ?= /opt/homebrew/share/qemu/edk2-aarch64-code.fd
QEMU_IMG ?= /opt/homebrew/bin/qemu-img

CFLAGS := --target=aarch64-pc-windows-msvc -ffreestanding -fshort-wchar \
	-fno-stack-protector -fno-builtin -fno-asynchronous-unwind-tables \
	-fno-unwind-tables -mno-stack-arg-probe -Wall -Wextra -Werror -Oz
LWIP_INCLUDES := -Ilwip_port -Ithird_party/lwip/src/include
P256_INCLUDES := -Ithird_party/p256-m
LWIP_CFLAGS := $(filter-out -Werror,$(CFLAGS)) $(LWIP_INCLUDES) \
	-Wno-unused-parameter -Wno-unused-function

LWIP_SOURCES := \
	third_party/lwip/src/core/def.c \
	third_party/lwip/src/core/dns.c \
	third_party/lwip/src/core/inet_chksum.c \
	third_party/lwip/src/core/init.c \
	third_party/lwip/src/core/ip.c \
	third_party/lwip/src/core/mem.c \
	third_party/lwip/src/core/memp.c \
	third_party/lwip/src/core/netif.c \
	third_party/lwip/src/core/pbuf.c \
	third_party/lwip/src/core/stats.c \
	third_party/lwip/src/core/sys.c \
	third_party/lwip/src/core/tcp.c \
	third_party/lwip/src/core/tcp_in.c \
	third_party/lwip/src/core/tcp_out.c \
	third_party/lwip/src/core/timeouts.c \
	third_party/lwip/src/core/udp.c \
	third_party/lwip/src/core/ipv4/acd.c \
	third_party/lwip/src/core/ipv4/dhcp.c \
	third_party/lwip/src/core/ipv4/etharp.c \
	third_party/lwip/src/core/ipv4/icmp.c \
	third_party/lwip/src/core/ipv4/ip4.c \
	third_party/lwip/src/core/ipv4/ip4_addr.c \
	third_party/lwip/src/core/ipv4/ip4_frag.c \
	third_party/lwip/src/netif/ethernet.c
LWIP_OBJECTS := $(patsubst third_party/lwip/%.c,$(BUILD)/lwip/%.obj,$(LWIP_SOURCES))

BOOT_MANAGER := $(BUILD)/BOOTAA64.EFI
KERNEL := $(BUILD)/FLUXKERN.EFI
IMAGE := $(BUILD)/fluxos-arm64.img
ISO := $(BUILD)/fluxos-arm64.iso
PARALLELS_DISK := $(BUILD)/fluxos-arm64.hdd
OTA_TEST_KERNEL := $(BUILD)/update-server/FLUXKERN.EFI
OTA_UNCONFIRMED_KERNEL := $(BUILD)/update-server/FLUXKERN-UNCONFIRMED.EFI

all: $(IMAGE) $(ISO) $(PARALLELS_DISK)

$(BUILD):
	mkdir -p $@

$(BUILD)/kernel.obj: kernel.c uefi.h display.h network.h ota.h platform.h runtime.h slot_state.h updater.h | $(BUILD)
	$(CLANG) $(CFLAGS) $(LWIP_INCLUDES) -DFLUXOS_VERSION='"0.1.0"' -c kernel.c -o $@

$(BUILD)/kernel-ota-test.obj: kernel.c uefi.h display.h network.h ota.h platform.h runtime.h slot_state.h updater.h | $(BUILD)
	$(CLANG) $(CFLAGS) $(LWIP_INCLUDES) -DFLUXOS_VERSION='"0.2.0"' -c kernel.c -o $@

$(BUILD)/kernel-unconfirmed-test.obj: kernel.c uefi.h display.h network.h ota.h platform.h runtime.h slot_state.h updater.h | $(BUILD)
	$(CLANG) $(CFLAGS) $(LWIP_INCLUDES) -DFLUXOS_VERSION='"0.2.0"' \
		-DFLUXOS_SKIP_CONFIRM=1 -c kernel.c -o $@

$(BUILD)/display.obj: display.c display.h uefi.h ../../esp32-terminal/main/terminal_fonts_generated.h | $(BUILD)
	$(CLANG) $(CFLAGS) -c display.c -o $@

$(BUILD)/updater.obj: updater.c updater.h third_party/p256-m/p256-m.h | $(BUILD)
	$(CLANG) $(CFLAGS) $(P256_INCLUDES) -c updater.c -o $@

$(BUILD)/p256-m.obj: third_party/p256-m/p256-m.c third_party/p256-m/p256-m.h | $(BUILD)
	$(CLANG) $(CFLAGS) $(P256_INCLUDES) -Ilwip_port -c $< -o $@

$(BUILD)/network.obj: network.c network.h runtime.h uefi.h uefi_snp.h | $(BUILD)
	$(CLANG) $(CFLAGS) $(LWIP_INCLUDES) -c network.c -o $@

$(BUILD)/http_client.obj: http_client.c http_client.h http_response.h network.h runtime.h uefi.h | $(BUILD)
	$(CLANG) $(CFLAGS) $(LWIP_INCLUDES) -c http_client.c -o $@

$(BUILD)/http_response.obj: http_response.c http_response.h http_client.h runtime.h uefi.h | $(BUILD)
	$(CLANG) $(CFLAGS) -c http_response.c -o $@

$(BUILD)/ota.obj: ota.c ota.h http_client.h network.h platform.h runtime.h slot_state.h updater.h uefi.h | $(BUILD)
	$(CLANG) $(CFLAGS) $(LWIP_INCLUDES) -c ota.c -o $@

$(BUILD)/lwip/%.obj: third_party/lwip/%.c lwip_port/lwipopts.h lwip_port/arch/cc.h
	mkdir -p $(dir $@)
	$(CLANG) $(LWIP_CFLAGS) -c $< -o $@

$(BUILD)/runtime.obj: runtime.c runtime.h uefi.h | $(BUILD)
	$(CLANG) $(CFLAGS) -c runtime.c -o $@

$(BUILD)/platform.obj: platform.c platform.h uefi.h | $(BUILD)
	$(CLANG) $(CFLAGS) -c platform.c -o $@

$(BUILD)/slot_state.obj: slot_state.c slot_state.h runtime.h uefi.h | $(BUILD)
	$(CLANG) $(CFLAGS) -c slot_state.c -o $@

$(BUILD)/boot_manager.obj: boot_manager.c platform.h runtime.h slot_state.h uefi.h | $(BUILD)
	$(CLANG) $(CFLAGS) -c boot_manager.c -o $@

$(BOOT_MANAGER): $(BUILD)/boot_manager.obj $(BUILD)/platform.obj $(BUILD)/runtime.obj $(BUILD)/slot_state.obj
	$(LLD_LINK) /machine:arm64 /subsystem:efi_application /entry:efi_main \
		/nodefaultlib /dynamicbase /nxcompat /base:0x44000000 /out:$@ $^

$(KERNEL): $(BUILD)/kernel.obj $(BUILD)/display.obj $(BUILD)/updater.obj \
		$(BUILD)/network.obj $(BUILD)/platform.obj $(BUILD)/runtime.obj \
		$(BUILD)/http_client.obj $(BUILD)/http_response.obj $(BUILD)/ota.obj $(BUILD)/p256-m.obj \
		$(BUILD)/slot_state.obj $(LWIP_OBJECTS)
	$(LLD_LINK) /machine:arm64 /subsystem:efi_application /entry:efi_main \
		/nodefaultlib /dynamicbase /nxcompat /base:0x45000000 /out:$@ $^

$(OTA_TEST_KERNEL): $(BUILD)/kernel-ota-test.obj $(BUILD)/display.obj $(BUILD)/updater.obj \
		$(BUILD)/network.obj $(BUILD)/platform.obj $(BUILD)/runtime.obj \
		$(BUILD)/http_client.obj $(BUILD)/http_response.obj $(BUILD)/ota.obj $(BUILD)/p256-m.obj \
		$(BUILD)/slot_state.obj $(LWIP_OBJECTS)
	mkdir -p $(dir $@)
	$(LLD_LINK) /machine:arm64 /subsystem:efi_application /entry:efi_main \
		/nodefaultlib /dynamicbase /nxcompat /base:0x45000000 /out:$@ $^

$(OTA_UNCONFIRMED_KERNEL): $(BUILD)/kernel-unconfirmed-test.obj $(BUILD)/display.obj $(BUILD)/updater.obj \
		$(BUILD)/network.obj $(BUILD)/platform.obj $(BUILD)/runtime.obj \
		$(BUILD)/http_client.obj $(BUILD)/http_response.obj $(BUILD)/ota.obj $(BUILD)/p256-m.obj \
		$(BUILD)/slot_state.obj $(LWIP_OBJECTS)
	mkdir -p $(dir $@)
	$(LLD_LINK) /machine:arm64 /subsystem:efi_application /entry:efi_main \
		/nodefaultlib /dynamicbase /nxcompat /base:0x45000000 /out:$@ $^

ota-test-payload: $(OTA_TEST_KERNEL) $(OTA_UNCONFIRMED_KERNEL)

$(IMAGE): $(BOOT_MANAGER) $(KERNEL) build_fat_image.py
	$(PYTHON) build_fat_image.py $(BOOT_MANAGER) $(KERNEL) $(IMAGE)

$(ISO): $(IMAGE) build_uefi_iso.py
	$(PYTHON) build_uefi_iso.py $(IMAGE) $(ISO)

$(PARALLELS_DISK): $(IMAGE)
	$(QEMU_IMG) convert -f raw -O parallels $< $@

inspect: $(BOOT_MANAGER) $(KERNEL)
	$(LLVM_READOBJ) --file-headers --sections --coff-basereloc $(BOOT_MANAGER)
	$(LLVM_READOBJ) --file-headers --sections --coff-basereloc $(KERNEL)

test-updater: | $(BUILD)
	$(CC) -std=c17 -Wall -Wextra -Werror -Ithird_party/p256-m \
		updater.c third_party/p256-m/p256-m.c test_updater.c -o $(BUILD)/test_updater
	$(BUILD)/test_updater

test-slot-state: | $(BUILD)
	$(CC) -std=c17 -fno-builtin -Wall -Wextra -Werror \
		runtime.c slot_state.c test_slot_state.c -o $(BUILD)/test_slot_state
	$(BUILD)/test_slot_state

test-http-response: | $(BUILD)
	$(CC) -std=c17 -fno-builtin -Wall -Wextra -Werror \
		runtime.c http_response.c test_http_response.c -o $(BUILD)/test_http_response
	$(BUILD)/test_http_response

test-platform: | $(BUILD)
	$(CC) -std=c17 -Wall -Wextra -Werror \
		platform.c test_platform.c -o $(BUILD)/test_platform
	$(BUILD)/test_platform

run: $(IMAGE)
	$(QEMU) -machine virt -cpu cortex-a72 -m 256M -bios $(QEMU_EFI) \
		-device ramfb -netdev user,id=net0 -device virtio-net-pci,netdev=net0 \
		-drive if=virtio,format=raw,file=$(IMAGE) -nographic

run-iso: $(ISO)
	$(QEMU) -machine virt -cpu cortex-a72 -m 256M -bios $(QEMU_EFI) \
		-device ramfb -device virtio-scsi-pci \
		-drive if=none,id=cdrom,media=cdrom,format=raw,file=$(ISO) \
		-device scsi-cd,drive=cdrom -nographic

run-parallels-disk: $(PARALLELS_DISK)
	$(QEMU) -machine virt -cpu cortex-a72 -m 256M -bios $(QEMU_EFI) \
		-device ramfb -drive if=virtio,format=parallels,file=$(PARALLELS_DISK) \
		-nographic

clean:
	rm -rf $(BUILD)

.PHONY: all inspect ota-test-payload test-http-response test-platform test-slot-state test-updater run run-iso run-parallels-disk clean
