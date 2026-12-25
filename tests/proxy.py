"""Run the private manager flow through a local Caddy TLS reverse proxy."""

import argparse
import json
import os
import socket
import ssl
import subprocess
import tempfile
import time
import urllib.request
from contextlib import contextmanager
from pathlib import Path

from shiftpin.models import ROOT

from . import private_browser
from .browser import local_server, test_tls


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("caddy", type=Path, help="Path to a verified Caddy 2 executable")
    binary = parser.parse_args().caddy.resolve(strict=True)

    @contextmanager
    def proxy(vision, *, mode):
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        with (
            tempfile.TemporaryDirectory() as tmp,
            local_server(vision, mode=mode, proxy_port=port) as (upstream, app),
        ):
            folder = Path(tmp)
            _, cert = test_tls(folder)
            origin = app.state.db.config.origin
            env = dict(
                os.environ,
                SITE_DOMAIN=origin,
                HOME=tmp,
                APPDATA=tmp,
                LOCALAPPDATA=tmp,
                XDG_CONFIG_HOME=tmp,
                XDG_DATA_HOME=tmp,
            )
            template = (ROOT / "deploy/Caddyfile").read_text()
            template = template.replace("admin off", "admin off\n    auto_https off")
            template = template.replace(
                "{$SITE_DOMAIN} {", "{$SITE_DOMAIN} {\n    bind 127.0.0.1\n    tls server.pem server.key"
            )
            template = template.replace("reverse_proxy app:8765", f"reverse_proxy {upstream}")
            assert "bind 127.0.0.1" in template and "auto_https off" in template and upstream in template
            (folder / "Caddyfile").write_text(template)
            process = subprocess.Popen(
                [str(binary), "run", "--config", "Caddyfile", "--adapter", "caddyfile"],
                cwd=tmp,
                env=env,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            try:
                trust = ssl.create_default_context(cafile=cert)
                for _ in range(70):
                    if process.poll() is not None:
                        raise RuntimeError("Test proxy stopped during startup")
                    try:
                        with urllib.request.urlopen(
                            origin + "/healthz", context=trust, timeout=2
                        ) as response:
                            assert json.load(response)["ok"] is True
                        break
                    except OSError:
                        time.sleep(0.12)
                else:
                    raise RuntimeError("Proxy did not start")
                yield origin, app
            finally:
                if process.poll() is None:
                    process.terminate()
                    process.wait(timeout=12)

    private_browser.main(proxy)


if __name__ == "__main__":
    main()
