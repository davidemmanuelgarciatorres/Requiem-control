#!/usr/bin/env bash
# Compila el núcleo. Uso: bash core/build.sh [test|wasm|lib|all]
set -euo pipefail
cd "$(dirname "$0")"
out="${EU_BUILD_DIR:-build}"; mkdir -p "$out"
what="${1:-all}"
W="-std=c++17 -Wall -Wextra -Werror -fno-exceptions -fno-rtti"
if [[ $what == test || $what == all ]]; then
  ${CXX:-g++} $W -O1 -g -fsanitize=address,undefined -fno-sanitize-recover=all eu_core.cpp test_core.cpp -o "$out/test"
  "$out/test"
fi
if [[ $what == lib || $what == all ]]; then
  ${CXX:-g++} $W -O2 -shared -fPIC eu_core.cpp -o "$out/libeucore.so"
fi
if [[ $what == wasm || $what == all ]]; then
  # WebAssembly sin emscripten: basta clang + lld porque el núcleo no usa ninguna biblioteca.
  clang++ $W --target=wasm32 -Os -nostdlib -ffreestanding -fno-builtin -mno-bulk-memory \
    -Wl,--no-entry -Wl,--export-dynamic -Wl,--strip-all -Wl,-z,stack-size=8192 -fvisibility=default \
    $(sed -n 's/.*\b\(eu_[a-z_]*\)(.*/-Wl,--export=\1/p' eu_core.h | sort -u) eu_core.cpp -o "$out/eu_core.wasm"
  printf '// Generado por core/build.sh a partir de eu_core.cpp. No editar.\nexport const CORE_WASM =\n  "%s";\n' \
    "$(base64 -w0 "$out/eu_core.wasm")" > ../simulator/src/core-wasm.ts
  echo "wasm: $(stat -c%s "$out/eu_core.wasm") bytes"
fi
