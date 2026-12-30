# Locked dependency review

Both locks have the same 70 Python pins, including NumPy. The npm lock has 104 package entries. Scope includes development tools and optional platform binaries. Python uses installed distribution metadata matching requirements.lock. The dashboard uses package-lock.json. These are declarations, not a file-level audit of vendored components. Model weights are not bundled. Review model terms separately before distribution.

Keep applicable notices and license texts with any redistributed code or binaries. Check the MPL packages below for covered files and source availability before shipping bundles. Resolve dual license choices and bundled notices against the original distributions. The project uses [Apache-2.0](../LICENSE).

| Ecosystem | Package | Version | Declared license |
|---|---|---|---|
| Python | annotated-doc | 0.0.7 | MIT |
| Python | annotated-types | 0.9.0 | MIT |
| Python | anyio | 4.16.0 | MIT |
| Python | ast_serialize | 0.13.1 | MIT |
| Python | certifi | 2026.11.20 | Mozilla Public License 2.0 (MPL 2.0) |
| Python | cffi | 2.1.1 | MIT-0 |
| Python | charset-normalizer | 3.5.3 | MIT |
| Python | click | 8.5.1 | BSD-3-Clause |
| Python | colorama | 0.4.6 | BSD License |
| Python | coverage | 7.18.1 | Apache-2.0 |
| Python | cryptography | 51.0.1 | Apache-2.0 OR BSD-3-Clause |
| Python | distro | 1.9.0 | Apache Software License |
| Python | fastapi | 0.170.3 | MIT |
| Python | h11 | 0.16.0 | MIT License |
| Python | httpcore | 1.0.9 | BSD-3-Clause |
| Python | httpcore2 | 2.18.4 | BSD-3-Clause |
| Python | httpx | 0.29.0 | BSD-3-Clause |
| Python | httpx2 | 2.18.4 | BSD-3-Clause AND MIT |
| Python | idna | 3.22 | BSD-3-Clause |
| Python | iniconfig | 2.3.1 | MIT |
| Python | jsonpatch | 1.49 | BSD-3-Clause |
| Python | jsonpointer | 3.13 | BSD-3-Clause |
| Python | langchain-core | 1.9.8 | MIT License |
| Python | langchain-protocol | 0.0.22 | MIT License |
| Python | langgraph | 1.3.6 | MIT |
| Python | langgraph-checkpoint | 4.4.2 | MIT |
| Python | langgraph-prebuilt | 1.2.0 | MIT |
| Python | langgraph-sdk | 0.4.17 | MIT |
| Python | langsmith | 0.18.4 | MIT |
| Python | librt | 0.17.0 | MIT |
| Python | markdown-it-py | 4.4.0 | MIT License |
| Python | mdurl | 0.1.2 | MIT License |
| Python | meteorjson | 3.13.0 | MPL-2.0 AND (Apache-2.0 OR MIT) |
| Python | mypy | 2.5.0 | MIT |
| Python | mypy_extensions | 1.2.0 | MIT |
| Python | numpy | 2.6.0 | BSD-3-Clause AND 0BSD AND MIT AND CC0-1.0 |
| Python | opentelemetry-api | 1.46.2 | Apache-2.0 |
| Python | ormsgpack | 1.13.1 | Apache-2.0 OR MIT |
| Python | packaging | 26.4 | Apache-2.0 OR BSD-2-Clause |
| Python | pathspec | 1.1.1 | Mozilla Public License 2.0 (MPL 2.0) |
| Python | pluggy | 1.7.0 | MIT License |
| Python | pycparser | 3.12 | BSD-3-Clause |
| Python | pydantic | 2.14.4 | MIT |
| Python | pydantic_core | 2.50.5 | MIT |
| Python | Pygments | 2.21.1 | BSD-2-Clause |
| Python | PyJWT | 2.15.1 | MIT |
| Python | pytest | 9.2.0 | MIT |
| Python | pytest-cov | 7.1.0 | MIT |
| Python | PyYAML | 6.0.5 | MIT License |
| Python | requests | 2.34.2 | Apache Software License |
| Python | requests-toolbelt | 1.0.0 | Apache Software License |
| Python | rich | 15.0.0 | MIT License |
| Python | ruff | 0.17.8 | MIT |
| Python | shellingham | 1.5.4 | ISC License (ISCL) |
| Python | sniffio | 1.3.1 | MIT License |
| Python | starlette | 1.11.2 | BSD-3-Clause |
| Python | tenacity | 9.2.1 | Apache-2.0 |
| Python | tree-sitter | 0.27.0 | MIT License |
| Python | tree-sitter-python | 0.25.0 | MIT |
| Python | truststore | 0.10.5 | MIT |
| Python | typer | 0.31.0 | MIT |
| Python | types-PyYAML | 6.0.12.20261229 | Apache-2.0 |
| Python | typing-inspection | 0.4.5 | MIT |
| Python | typing_extensions | 4.16.0 | PSF-2.0 |
| Python | urllib3 | 2.8.1 | MIT |
| Python | uuid_utils | 1.3.0 | BSD-3-Clause |
| Python | uvicorn | 0.58.0 | BSD-3-Clause |
| Python | websockets | 17.4 | BSD-3-Clause |
| Python | xxhash | 4.1.0 | BSD-2-Clause |
| Python | zstandard | 0.26.0 | BSD-3-Clause |
| npm | @jridgewell/gen-mapping | 0.3.13 | MIT |
| npm | @jridgewell/remapping | 2.3.5 | MIT |
| npm | @jridgewell/resolve-uri | 3.1.3 | MIT |
| npm | @jridgewell/sourcemap-codec | 1.6.0 | MIT |
| npm | @jridgewell/trace-mapping | 0.3.31 | MIT |
| npm | @oxc-project/types | 0.164.0 | MIT |
| npm | @rolldown/binding-android-arm-eabi | 1.6.0 | MIT |
| npm | @rolldown/binding-android-arm64 | 1.6.0 | MIT |
| npm | @rolldown/binding-darwin-arm64 | 1.6.0 | MIT |
| npm | @rolldown/binding-darwin-x64 | 1.6.0 | MIT |
| npm | @rolldown/binding-freebsd-x64 | 1.6.0 | MIT |
| npm | @rolldown/binding-linux-arm-gnueabihf | 1.6.0 | MIT |
| npm | @rolldown/binding-linux-arm64-gnu | 1.6.0 | MIT |
| npm | @rolldown/binding-linux-arm64-musl | 1.6.0 | MIT |
| npm | @rolldown/binding-linux-ppc64-gnu | 1.6.0 | MIT |
| npm | @rolldown/binding-linux-s390x-gnu | 1.6.0 | MIT |
| npm | @rolldown/binding-linux-x64-gnu | 1.6.0 | MIT |
| npm | @rolldown/binding-linux-x64-musl | 1.6.0 | MIT |
| npm | @rolldown/binding-openharmony-arm64 | 1.6.0 | MIT |
| npm | @rolldown/binding-wasm32-wasi | 1.6.0 | MIT |
| npm | @rolldown/binding-win32-arm64-msvc | 1.6.0 | MIT |
| npm | @rolldown/binding-win32-x64-msvc | 1.6.0 | MIT |
| npm | @rolldown/pluginutils | 1.1.2 | MIT |
| npm | @tailwindcss/node | 4.3.5 | MIT |
| npm | @tailwindcss/oxide | 4.3.5 | MIT |
| npm | @tailwindcss/oxide-android-arm64 | 4.3.5 | MIT |
| npm | @tailwindcss/oxide-darwin-arm64 | 4.3.5 | MIT |
| npm | @tailwindcss/oxide-darwin-x64 | 4.3.5 | MIT |
| npm | @tailwindcss/oxide-freebsd-x64 | 4.3.5 | MIT |
| npm | @tailwindcss/oxide-linux-arm-gnueabihf | 4.3.5 | MIT |
| npm | @tailwindcss/oxide-linux-arm64-gnu | 4.3.5 | MIT |
| npm | @tailwindcss/oxide-linux-arm64-musl | 4.3.5 | MIT |
| npm | @tailwindcss/oxide-linux-x64-gnu | 4.3.5 | MIT |
| npm | @tailwindcss/oxide-linux-x64-musl | 4.3.5 | MIT |
| npm | @tailwindcss/oxide-wasm32-wasi | 4.3.5 | MIT |
| npm | @emnapi/core | 1.11.3 | MIT |
| npm | @emnapi/runtime | 1.11.3 | MIT |
| npm | @emnapi/wasi-threads | 1.2.3 | MIT |
| npm | @napi-rs/wasm-runtime | 1.2.2 | MIT |
| npm | @tybys/wasm-util | 0.10.3 | MIT |
| npm | tslib | 2.8.1 | 0BSD |
| npm | @tailwindcss/oxide-win32-arm64-msvc | 4.3.5 | MIT |
| npm | @tailwindcss/oxide-win32-x64-msvc | 4.3.5 | MIT |
| npm | @tailwindcss/vite | 4.3.5 | MIT |
| npm | @types/react | 19.3.4 | MIT |
| npm | @types/react-dom | 19.3.0 | MIT |
| npm | @typescript/typescript-aix-ppc64 | 7.1.2 | Apache-2.0 |
| npm | @typescript/typescript-android-arm64 | 7.1.2 | Apache-2.0 |
| npm | @typescript/typescript-darwin-arm64 | 7.1.2 | Apache-2.0 |
| npm | @typescript/typescript-darwin-x64 | 7.1.2 | Apache-2.0 |
| npm | @typescript/typescript-freebsd-arm64 | 7.1.2 | Apache-2.0 |
| npm | @typescript/typescript-freebsd-x64 | 7.1.2 | Apache-2.0 |
| npm | @typescript/typescript-linux-arm | 7.1.2 | Apache-2.0 |
| npm | @typescript/typescript-linux-arm64 | 7.1.2 | Apache-2.0 |
| npm | @typescript/typescript-linux-loong64 | 7.1.2 | Apache-2.0 |
| npm | @typescript/typescript-linux-mips64el | 7.1.2 | Apache-2.0 |
| npm | @typescript/typescript-linux-ppc64 | 7.1.2 | Apache-2.0 |
| npm | @typescript/typescript-linux-riscv64 | 7.1.2 | Apache-2.0 |
| npm | @typescript/typescript-linux-s390x | 7.1.2 | Apache-2.0 |
| npm | @typescript/typescript-linux-x64 | 7.1.2 | Apache-2.0 |
| npm | @typescript/typescript-netbsd-arm64 | 7.1.2 | Apache-2.0 |
| npm | @typescript/typescript-netbsd-x64 | 7.1.2 | Apache-2.0 |
| npm | @typescript/typescript-openbsd-arm64 | 7.1.2 | Apache-2.0 |
| npm | @typescript/typescript-openbsd-x64 | 7.1.2 | Apache-2.0 |
| npm | @typescript/typescript-sunos-x64 | 7.1.2 | Apache-2.0 |
| npm | @typescript/typescript-win32-arm64 | 7.1.2 | Apache-2.0 |
| npm | @typescript/typescript-win32-x64 | 7.1.2 | Apache-2.0 |
| npm | csstype | 3.2.4 | MIT |
| npm | detect-libc | 2.1.2 | Apache-2.0 |
| npm | enhanced-resolve | 5.27.3 | MIT |
| npm | fdir | 6.5.0 | MIT |
| npm | fsevents | 2.3.3 | MIT |
| npm | graceful-fs | 4.2.12 | BlueOak-1.0.0 |
| npm | jiti | 2.7.0 | MIT |
| npm | lightningcss | 1.33.0 | MPL-2.0 |
| npm | lightningcss-android-arm64 | 1.33.0 | MPL-2.0 |
| npm | lightningcss-darwin-arm64 | 1.33.0 | MPL-2.0 |
| npm | lightningcss-darwin-x64 | 1.33.0 | MPL-2.0 |
| npm | lightningcss-freebsd-x64 | 1.33.0 | MPL-2.0 |
| npm | lightningcss-linux-arm-gnueabihf | 1.33.0 | MPL-2.0 |
| npm | lightningcss-linux-arm64-gnu | 1.33.0 | MPL-2.0 |
| npm | lightningcss-linux-arm64-musl | 1.33.0 | MPL-2.0 |
| npm | lightningcss-linux-x64-gnu | 1.33.0 | MPL-2.0 |
| npm | lightningcss-linux-x64-musl | 1.33.0 | MPL-2.0 |
| npm | lightningcss-win32-arm64-msvc | 1.33.0 | MPL-2.0 |
| npm | lightningcss-win32-x64-msvc | 1.33.0 | MPL-2.0 |
| npm | magic-string | 1.5.4 | MIT |
| npm | nanoid | 3.3.20 | MIT |
| npm | napi-windows-process-start-time | 0.1.0 | MIT |
| npm | picocolors | 1.1.1 | ISC |
| npm | picomatch | 4.0.7 | MIT |
| npm | playwright-core | 1.66.1 | Apache-2.0 |
| npm | postcss | 8.5.35 | MIT |
| npm | prettier | 3.10.3 | MIT |
| npm | react | 19.3.1 | MIT |
| npm | react-dom | 19.3.1 | MIT |
| npm | rolldown | 1.6.0 | MIT |
| npm | scheduler | 0.28.0 | MIT |
| npm | source-map-js | 1.3.0 | BSD-3-Clause |
| npm | tailwindcss | 4.3.5 | MIT |
| npm | tapable | 2.3.6 | MIT |
| npm | tinyglobby | 0.2.17 | MIT |
| npm | typescript | 7.1.2 | Apache-2.0 |
| npm | vite | 8.4.6 | MIT |
