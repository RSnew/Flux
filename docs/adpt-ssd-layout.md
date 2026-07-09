# ADPT SSD Layout Optimization

This note covers task 7.1 for the 2T disk-resident adapter runtime. The goal is
to keep cold adapter activation predictable when most parameters live on SSD
and only the selected tensor ranges are faulted through mmap.

## Scope

Profile adapter tensor access order before changing the binary writer:

1. Parse the `.adpt` tensor index.
2. Sort tensors by the expected LoRA attach access order: layer, module,
   projection, and low-rank role.
3. Compare that access order with the current physical `tensor_data` offsets.
4. Emit a deterministic repack plan.

Repack tensor_data by access order in a later writer task. The current 7.1
artifact deliberately reports the exact offsets to write, but does not mutate
checked-in adapter packages.

## Report Command

```bash
python3 flux/tests/adapter_ssd_layout.py \
  flux/tests/fixtures/adapters/stable/security_stable_v1.adpt
```

The command prints one JSON object for a single adapter, or a JSON array for
multiple adapters.

## Report Fields

- `current.storage_order`: tensors sorted by current `data_offset`.
- `current.access_order`: tensors sorted by runtime access order.
- `current.random_reads`: read windows needed when runtime accesses tensors in
  access order against current offsets.
- `current.seek_bytes`: backward seeks or forward gaps beyond `max_gap_bytes`.
- `current.estimated_cold_load_ms`: deterministic SSD cost estimate using the
  read-window count and tensor bytes.
- `proposed.storage_order`: access-order physical layout for a future repack.
- `proposed.random_reads`: read windows after the proposed layout.
- `improvement.needs_repack`: true when any tensor would move.
- `repack_plan`: per-tensor old offset, new offset, byte length, layer, role,
  access rank, and storage rank.

## Repack Tool Design

A future writer can make the report actionable without changing parser
semantics:

1. Read and validate the source `.adpt`.
2. Build `repack_plan` with `adapter_ssd_layout_report_v1`.
3. Copy tensor payload bytes into a new `tensor_data` buffer by
   `new_data_offset`.
4. Rewrite tensor-index `data_offset` values to the new offsets.
5. Recompute header lengths, zero padding, and SHA-256 checksum.
6. Parse the new file with the strict ADPT parser.
7. Compare metadata, tensor names, shapes, byte lengths, dtype, and roles with
   the source package.

The writer must not reorder metadata fields for policy reasons; only tensor
index offsets and tensor payload placement should change.

## Validation Target

Validation uses two cases:

- Existing `security_stable_v1.adpt`, which is already access-local and should
  report no repack need.
- A temporary fragmented adapter with `lora_b` physically before `lora_a`.
  The layout report must reduce `random_reads` from 2 to 1 and lower
  `estimated_cold_load_ms`.

This is a locality proxy, not a wall-clock benchmark. Real cold-load timing
should be measured after an actual repack writer exists and the OS page cache
can be controlled between runs.
