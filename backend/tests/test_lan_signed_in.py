# Copyright (C) 2026 Vinay Chittora. See LICENSE and ADDITIONAL-TERMS.md.
# This program is free software: you can redistribute it and/or modify it under the terms of the
# GNU Affero General Public License as published by the Free Software Foundation, version 3 of
# the License, with the additional terms in ADDITIONAL-TERMS.md that section 7 of the License permits.
"""A signed-in phone is never left on the access-code form (12 Dec 2026)."""

import base64
import hashlib
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.lan_access import COOKIE, GO_ON_KEY
from app.main import create_app

PHONE = {"host": "falcon.lan"}


def signed_in_phone(data: Path) -> tuple[TestClient, str]:
    app = create_app(Settings(data_dir=data))
    app.state.lan.update(enabled=True)
    test = TestClient(app, client=("198.51.100.1", 50000))
    right = test.post("/lan-login", data={"code": app.state.lan.status()["code"]}, headers=PHONE,
                      follow_redirects=False)
    assert right.status_code == 303
    return test, test.cookies[COOKIE]


def test_a_restart_keeps_the_phone_signed_in(tmp_path: Path) -> None:
    # (a) The cookie is derived from the code and the secret, both kept in data/private:
    # a new FALCON process with the same data folder accepts it at once.
    _, cookie = signed_in_phone(tmp_path / "data")
    again = TestClient(create_app(Settings(data_dir=tmp_path / "data")), client=("198.51.100.1", 50000))
    again.cookies.set(COOKIE, cookie)
    assert again.get("/api/health", headers=PHONE).status_code == 200
    page = again.get("/", headers=PHONE, follow_redirects=False)
    assert page.status_code != 303  # no detour to the form


def test_the_form_forwards_a_signed_in_phone(tmp_path: Path) -> None:
    # (b) Opening /lan-login with a valid cookie goes on to the page.
    test, _ = signed_in_phone(tmp_path / "data")
    page = test.get("/lan-login", headers=PHONE, follow_redirects=False)
    assert page.status_code == 303 and page.headers["location"] == "/"
    assert test.get("/lan-login/status", headers=PHONE).json() == {"signed_in": True}


def test_a_visit_from_another_app_lands_on_the_form_then_goes_on(tmp_path: Path) -> None:
    # (c) A link in another app: the Strict cookie is not sent, so the server sends the visit
    # to the form. The form's own same-site check then finds the sign-in and goes on.
    test, cookie = signed_in_phone(tmp_path / "data")
    test.cookies.clear()
    cross = {**PHONE, "sec-fetch-site": "cross-site"}
    first = test.get("/", headers=cross, follow_redirects=False)
    assert first.status_code == 303 and first.headers["location"] == "/lan-login"
    form = test.get("/lan-login", headers=PHONE)
    assert form.status_code == 200 and "Access code" in form.text
    script = re.search(r"<script>(.*?)</script>", form.text, re.S)
    assert script and "/lan-login/status" in script.group(1) and "location.replace('/'+location.hash)" in script.group(1)
    digest = "sha256-" + base64.b64encode(hashlib.sha256(script.group(1).encode()).digest()).decode()
    assert f"script-src '{digest}'" in form.headers["content-security-policy"]
    assert "connect-src 'self'" in form.headers["content-security-policy"]
    # The page's own request is same-site, so the browser sends the cookie with it.
    test.cookies.set(COOKIE, cookie)
    assert test.get("/lan-login/status", headers={**PHONE, "sec-fetch-site": "same-origin"}).json() == {"signed_in": True}


def test_the_status_says_nothing_to_others_and_a_new_code_still_signs_out(tmp_path: Path) -> None:
    test, cookie = signed_in_phone(tmp_path / "data")
    assert test.get("/lan-login/status", headers={**PHONE, "origin": "http://evil.example"}).json() == {"signed_in": False}
    assert test.post("/lan-login/status", headers=PHONE).json() == {"signed_in": False}
    stranger = TestClient(test.app, client=("198.51.100.1", 50000))
    status = stranger.get("/lan-login/status", headers=PHONE)
    assert status.json() == {"signed_in": False} and status.headers["cache-control"] == "no-store"
    test.app.state.lan.update(renew_code=True)
    assert test.get("/lan-login/status", headers=PHONE).json() == {"signed_in": False}
    assert test.get("/lan-login", headers=PHONE, follow_redirects=False).status_code == 200
    assert test.get("/api/health", headers=PHONE).status_code == 403
    test.app.state.lan.update(enabled=False)
    assert test.get("/lan-login/status", headers=PHONE).status_code == 403

GO_ON_RUNNER = r"""
const script = process.argv[1];
const store = new Map();
let storageBroken = false, now = 1000000, signedIn = true, went = [];
globalThis.sessionStorage = {
  getItem: (k) => { if (storageBroken) throw new Error("blocked"); return store.has(k) ? store.get(k) : null; },
  setItem: (k, v) => { if (storageBroken) throw new Error("blocked"); store.set(k, v); },
};
Date.now = () => now;
globalThis.location = { hash: "#/review", replace: (to) => went.push(to) };
globalThis.fetch = async () => ({ ok: true, json: async () => ({ signed_in: signedIn }) });
const run = async () => { new Function(script)(); await new Promise((r) => setTimeout(r, 20)); };
(async () => {
  const out = {};
  await run(); out.first = went.slice(); went = [];
  now += 5000; await run(); out.within10s = went.slice(); went = [];
  now += 6000; await run(); out.after11s = went.slice(); went = [];
  signedIn = false; now += 20000; await run(); out.notSignedIn = went.slice(); went = [];
  store.clear(); storageBroken = true; signedIn = true; await run(); out.noStorage = went.slice();
  console.log(JSON.stringify(out));
})();
"""


def test_the_form_forwards_at_most_once_in_10_seconds(tmp_path: Path) -> None:
    # The form's script, run as written in a JavaScript engine: it forwards a signed-in phone
    # with the hash kept, never twice within 10 s, never a phone that is not signed in, and
    # not at all where it cannot keep its time stamp: no browser can loop.
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed")
    test, _ = signed_in_phone(tmp_path / "data")
    test.cookies.clear()
    form = test.get("/lan-login", headers=PHONE)
    script = re.search(r"<script>(.*?)</script>", form.text, re.S)
    assert script and GO_ON_KEY in script.group(1)
    done = subprocess.run([node, "-e", GO_ON_RUNNER, script.group(1)], capture_output=True, text=True,
                          timeout=30, check=True)
    assert json.loads(done.stdout) == {
        "first": ["/#/review"], "within10s": [], "after11s": ["/#/review"], "notSignedIn": [], "noStorage": [],
    }
