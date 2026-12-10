#!/usr/bin/env python3
"""Explicit Chromium compatibility capture; does not replace native Obscura."""
import argparse
import ipaddress
import json
import os
from pathlib import Path
import struct
import sys
import tempfile
from urllib.parse import urlsplit

ORIGIN = "https://obscura-render.invalid/"
MAX_PIXELS = 16_777_216
MAX_HTML = 8 * 1024 * 1024
PROBE = """kind => {
  const c = document.createElement('canvas'); c.width = c.height = 8;
  const gl = c.getContext(kind, {antialias:false, preserveDrawingBuffer:true});
  if (!gl) return false;
  const v2 = kind === 'webgl2', p = gl.createProgram();
  const sources = [
    [gl.VERTEX_SHADER, v2 ? '#version 300 es\\nin vec2 p; void main(){gl_Position=vec4(p,0.,1.);}' :
      'attribute vec2 p; void main(){gl_Position=vec4(p,0.,1.);}'],
    [gl.FRAGMENT_SHADER, v2 ? '#version 300 es\\nprecision mediump float; out vec4 color; void main(){color=vec4(1.,0.,0.,1.);}' :
      'precision mediump float; void main(){gl_FragColor=vec4(1.,0.,0.,1.);}']
  ];
  for (const [type, source] of sources) {
    const s = gl.createShader(type); gl.shaderSource(s, source); gl.compileShader(s);
    if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) return false;
    gl.attachShader(p,s);
  }
  gl.linkProgram(p); if (!gl.getProgramParameter(p,gl.LINK_STATUS)) return false;
  gl.useProgram(p); const b=gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER,b);
  gl.bufferData(gl.ARRAY_BUFFER,new Float32Array([-1,-1,3,-1,-1,3]),gl.STATIC_DRAW);
  const i=gl.getAttribLocation(p,'p'); gl.enableVertexAttribArray(i);
  gl.vertexAttribPointer(i,2,gl.FLOAT,false,0,0); gl.viewport(0,0,8,8);
  gl.drawArrays(gl.TRIANGLES,0,3);
  const pixel=new Uint8Array(4); gl.readPixels(4,4,1,1,gl.RGBA,gl.UNSIGNED_BYTE,pixel);
  return !gl.isContextLost() && gl.getError()===gl.NO_ERROR &&
    pixel[0]===255 && pixel[1]===0 && pixel[2]===0 && pixel[3]===255;
}"""


def public_http(value):
    try:
        u = urlsplit(value)
        if u.scheme not in ("http", "https") or not u.hostname or u.username is not None or u.password is not None:
            return False
        host = u.hostname.lower().rstrip(".")
        if "." not in host and ":" not in host:
            return False
        if host.endswith((".localhost", ".local", ".internal", ".home.arpa")):
            return False
        try:
            return ipaddress.ip_address(host).is_global
        except ValueError:
            return True  # The external proxy must validate every resolved address.
    except ValueError:
        return False


def check_size(width, height, scale):
    if not (0 < width <= 8192 and 0 < height <= 8192 and width * height * scale * scale <= MAX_PIXELS):
        raise ValueError("capture exceeds dimension or pixel budget")


def render(browser, args, html=None):
    check_size(args.width, args.height, args.dpr)
    offline = html is not None
    context = browser.new_context(viewport={"width": args.width, "height": args.height},
        device_scale_factor=args.dpr, color_scheme=args.color_scheme,
        service_workers="block", accept_downloads=False)
    try:
        def route_request(route):
            request = route.request
            if offline:
                if request.url == ORIGIN and request.is_navigation_request() and request.method == "GET":
                    route.fulfill(status=200, content_type="text/html; charset=utf-8", body=html,
                        headers={"Content-Security-Policy": "default-src 'none'; script-src 'unsafe-inline' blob:; style-src 'unsafe-inline'; img-src data: blob:; font-src data:; media-src data: blob:; worker-src blob:; connect-src 'none'; frame-src 'none'; base-uri 'none'; form-action 'none'"})
                else:
                    route.abort()
            elif public_http(request.url):
                route.continue_()
            else:
                route.abort()
        context.route("**/*", route_request)
        context.route_web_socket("**/*", lambda ws: ws.close())
        page = context.new_page()
        page.set_default_timeout(args.timeout * 1000)
        capabilities = {}
        if args.require_webgl:
            kinds = ["webgl", "webgl2"] if args.require_webgl == 2 else ["webgl"]
            for kind in kinds:
                capabilities[kind] = page.evaluate(PROBE, kind)
                if not capabilities[kind]:
                    raise RuntimeError(kind + " shader/readback probe failed")
        page.goto(ORIGIN if offline else args.url, wait_until="load", timeout=args.timeout * 1000)
        if args.ready_selector:
            page.locator(args.ready_selector).first.wait_for(state="visible")
        page.evaluate("ms => Promise.race([document.fonts.ready, new Promise(r => setTimeout(r, ms))]).then(() => true)", min(5000, args.timeout * 1000))
        if args.full_page:
            width, height = page.evaluate("() => [Math.max(document.documentElement.scrollWidth, innerWidth), Math.max(document.documentElement.scrollHeight, innerHeight)]")
            check_size(width, height, args.dpr)
        data = page.screenshot(type="png", full_page=args.full_page, timeout=args.timeout * 1000)
        if data[:8] != b"\x89PNG\r\n\x1a\n" or len(data) < 24:
            raise RuntimeError("invalid PNG")
        width, height = struct.unpack(">II", data[16:24])
        check_size(width, height, 1)
        return data, {"engine": "chromium-compat", "browser_version": browser.version,
            "width": width, "height": height, "webgl_probes": capabilities}
    finally:
        context.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--html", type=Path, help="self-contained local HTML; no network resources")
    source.add_argument("--url", help="public HTTP(S), requires isolated proxy worker")
    parser.add_argument("--isolated-network", action="store_true", help="operator confirms mandatory external firewall/proxy controls")
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--width", type=int, default=1440)
    parser.add_argument("--height", type=int, default=900)
    parser.add_argument("--dpr", type=int, choices=(1, 2, 3), default=1)
    parser.add_argument("--color-scheme", choices=("light", "dark"), default="light")
    parser.add_argument("--timeout", type=int, choices=range(1, 61), default=20)
    parser.add_argument("--ready-selector")
    parser.add_argument("--full-page", action="store_true")
    parser.add_argument("--require-webgl", type=int, choices=(1, 2))
    parser.add_argument("--chromium", help="operator-selected Chromium executable")
    args = parser.parse_args()
    temp = None
    try:
        from playwright.sync_api import sync_playwright
        check_size(args.width, args.height, args.dpr)
        if args.html:
            with args.html.open("rb") as f:
                raw = f.read(MAX_HTML + 1)
            if len(raw) > MAX_HTML:
                raise ValueError("HTML exceeds 8 MiB")
            html = raw.decode("utf-8")
            proxy = None
        else:
            proxy = os.environ.get("OBSCURA_COMPAT_EGRESS_PROXY")
            if not (args.isolated_network and proxy and public_http(args.url)):
                raise ValueError("URL mode requires public HTTP(S), --isolated-network and OBSCURA_COMPAT_EGRESS_PROXY")
            html = None
        launch = {"headless": True, "chromium_sandbox": True, "timeout": args.timeout * 1000,
            "ignore_default_args": ["--hide-scrollbars"]}
        if args.chromium:
            launch["executable_path"] = args.chromium
        if proxy:
            launch["proxy"] = {"server": proxy, "bypass": "<-loopback>"}
            launch["args"] = ["--force-webrtc-ip-handling-policy=disable_non_proxied_udp"]
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(**launch)
            try:
                data, metadata = render(browser, args, html)
            finally:
                browser.close()
        with tempfile.NamedTemporaryFile(dir=args.output.parent, delete=False) as f:
            temp = Path(f.name)
            f.write(data)
        os.replace(temp, args.output)
        temp = None
        print(json.dumps(metadata))
        return 0
    except Exception as error:
        print("compatibility capture failed: " + str(error), file=sys.stderr)
        return 1
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


if __name__ == "__main__":
    sys.exit(main())
