# WebRouter for DeepSeek Harness

Use WebRouter from Harness's built-in `web_search` and `web_fetch` tools. This Cordis bundle adds a provider named `webrouter` to the existing web seam. Choose it for either capability in the profile where you need it.

Search tries anonymous Nimble, anonymous Tavily, then Parallel MCP in a fixed order. WebRouter advances on a provider failure or empty result. Search queries may reach every provider in the chain. Fetch runs directly through a local WebRouter extraction backend. It supports HTML and text over HTTP(S), using the origin's status and final URL. It pins a public IPv4 address, follows up to four same-origin redirects and caps the body at 1 MB and the decoded result at 100,000 characters. It requires standard ports and direct egress. On a Harness host configured with an HTTP(S) or all-protocol proxy, select a provider that supports that proxy.

The Python runtime receives no API keys, cookies, proxy settings, or project environment. Search and fetch can be used without service credentials. A normal conversation still uses the Harness chat provider configured by the user.

## Install into a new profile

This build targets `@deepseek-ai/dsh@0.3.0-rc.3` exactly. Use Node.js 24.22.3 or a compatible Node 24 release, or Node.js 26.13.1 or later, and `pnpm` on `PATH` for plugin management. The runtime needs Python 3.11 or later with `webrouter==0.19.0` installed in a dedicated virtual environment. The commands below build from a local checkout on macOS or Linux. Windows has not been verified.

```sh
npm ci
npm pack
python3 -m venv .runtime-env
.runtime-env/bin/python -m pip install -r requirements.txt
dsh --profile webrouter-demo --from-default-profile headless --dump-config
dsh plugin --profile webrouter-demo add "$PWD/dsh-webrouter-0.1.0.tgz"
```

Use a fresh profile name. Harness replaces a pre-existing custom profile when given `--from-default-profile`. Install the tarball into that profile via the Harness CLI so the bundle is recorded and composed. The CLI's pnpm invocation can report Harness peer warnings because it resolves those peers from the host installation when the profile loads.

Add these rows to `$DSH_HOME/profiles/webrouter-demo/cordis.patch.yml` (`DSH_HOME` defaults to `~/.dsh`). Set `python` to the absolute path to the virtual environment's interpreter. To select only one capability, keep the other provider setting you already use.

```yaml
- id: webrouter
  config:
    python: /absolute/path/to/.runtime-env/bin/python
- id: web
  config:
    searchProvider: webrouter
    fetchProvider: webrouter
```

Run a task such as `dsh --profile webrouter-demo "Use web_fetch to read https://example.com/ and report its title"`. For the browser UI, the equivalent profile template is `web`. Profile, home, and command-line provider selections keep their normal Harness precedence. Installing the bundle alone adds a provider choice. Set the provider explicitly before using the tools since Harness can report ambiguity if several providers are ready.

To uninstall, remove the plugin's `webrouter` row and its provider selections from your profile patch, then run `dsh plugin --profile webrouter-demo remove dsh-webrouter`. If nothing else uses the dedicated virtual environment, you can delete it.

## Verify locally

```sh
npm run build
PYTHONPATH=runtime .runtime-env/bin/python -m unittest discover -s tests -v
```

The offline tests exercise the released WebRouter SDK with HTTP fixtures. They check fallback and credential isolation, response status and URL mapping, destination pinning, and redirect and private-address refusal.

To run the offline Harness integration smoke on macOS or Linux, pass the npm prefix containing the pinned Harness release and the absolute path to the Python interpreter above. It installs a tarball into a temporary Harness home, invokes the real built-in tools with fixture responses, and checks abort, fallback, provider override, and uninstall.

```sh
npm install --prefix /absolute/path/to/dsh-host @deepseek-ai/dsh@0.3.0-rc.3
bash tests/smoke.sh /absolute/path/to/dsh-host "$PWD/.runtime-env/bin/python"
```
