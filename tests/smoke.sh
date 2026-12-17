#!/usr/bin/env bash
set -euo pipefail
host="$(cd "${1:?Pass the npm prefix containing the DSH installation}" && pwd)"
python="${2:?Pass the absolute path to the WebRouter virtual environment interpreter}"
dsh="$host/node_modules/.bin/dsh"
test -x "$dsh"
test -x "$python"
root="$(mktemp -d)"
trap 'rm -rf "$root"' EXIT
export DSH_HOME="$root/home" DSH_AGENTS_HOME="$root/agents" HOME="$root/user"
mkdir -p "$DSH_HOME" "$DSH_AGENTS_HOME" "$HOME"
unset DEEPSEEK_API_KEY NIMBLE_API_KEY TAVILY_API_KEY PARALLEL_API_KEY HTTP_PROXY HTTPS_PROXY ALL_PROXY http_proxy https_proxy all_proxy
"$dsh" --version
"$dsh" --profile headless --dump-config > "$root/before-default.yml"
"$dsh" --profile webrouter-check --from-default-profile headless --dump-config > "$root/before-isolated.yml"
npm pack --pack-destination "$root" --quiet
tar tzf "$root/dsh-webrouter-0.1.0.tgz" | tee "$root/tar-files.txt"
if rg '__pycache__|\.verify|test_runtime' "$root/tar-files.txt"; then exit 1; fi
"$dsh" plugin --profile webrouter-check add "$root/dsh-webrouter-0.1.0.tgz"
cp tests/harness-probe.* "$root/"
ln -s "$host/node_modules" "$root/node_modules"
printf '#!%s\n' "$python" > "$root/fixture-python"
cat tests/harness-runtime-fixture.py >> "$root/fixture-python"
chmod +x "$root/fixture-python"
patch="$DSH_HOME/profiles/webrouter-check/cordis.patch.yml"
cp "$patch" "$root/empty-patch.yml"
cat > "$patch" <<YAML
- id: webrouter
  config:
    python: "$root/fixture-python"
- id: web
  config:
    searchProvider: webrouter
    fetchProvider: webrouter
YAML
NIMBLE_API_KEY=synthetic-never-forwarded TAVILY_API_KEY=synthetic-never-forwarded \
  "$dsh" --profile webrouter-check --patch "$root/harness-probe.yml" > "$root/offline-probe.log" 2>&1 || {
  cat "$root/offline-probe.log"
  exit 1
}
rg '^(ABORTED|BLOCKED|FETCH|SEARCH) ' "$root/offline-probe.log"
printf '%s\n' '- id: web' '  config:' '    searchProvider: deepseek-official' '    fetchProvider: http' > "$root/preference.yml"
"$dsh" --profile webrouter-check --patch "$root/preference.yml" --dump-config > "$root/overridden.yml"
rg 'searchProvider: deepseek-official' "$root/overridden.yml"
rg 'fetchProvider: http' "$root/overridden.yml"
"$dsh" --profile headless --dump-config > "$root/after-default.yml"
cmp "$root/before-default.yml" "$root/after-default.yml"
cp "$root/empty-patch.yml" "$patch"
"$dsh" plugin --profile webrouter-check remove dsh-webrouter
"$dsh" --profile webrouter-check --dump-config > "$root/after-isolated.yml"
cmp "$root/before-isolated.yml" "$root/after-isolated.yml"
test ! -e "$DSH_HOME/profiles/webrouter-check/node_modules/dsh-webrouter"
printf 'PROFILE_SMOKE_OK\n'
