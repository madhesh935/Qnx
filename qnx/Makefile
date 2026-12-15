# PocketLink QNX sample programs.
#   make qnx ARCH=x86_64       -> qcc -Vgcc_ntox86_64   (requires QNX SDP with qnxsdp-env.sh sourced)
#   make qnx ARCH=aarch64le    -> qcc -Vgcc_ntoaarch64le
#   make host                  -> host cc build, for pipeline testing ONLY (NOT a QNX binary)
PROGS := hello_qnx latency_analyzer ipc_benchmark system_probe
ARCH ?= x86_64
ifeq ($(ARCH),x86_64)
VARIANT := gcc_ntox86_64
else ifeq ($(ARCH),aarch64le)
VARIANT := gcc_ntoaarch64le
else
$(error unsupported ARCH=$(ARCH))
endif
CFLAGS ?= -O2 -g -Wall

.PHONY: qnx host clean
qnx: $(addprefix build/$(ARCH)/,$(PROGS))
build/$(ARCH)/%: %.c
	@mkdir -p build/$(ARCH)
	qcc -V$(VARIANT) $(CFLAGS) $< -o $@
host: $(addprefix build/host/,$(PROGS))
build/host/%: %.c
	@mkdir -p build/host
	$(CC) $(CFLAGS) -pthread $< -o $@
clean:
	rm -rf build
