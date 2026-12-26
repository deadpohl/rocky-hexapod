# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""Pages of the extended simulator: every text in both languages."""
import os
import re

import pytest

WEB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "sim", "extended", "web")


def read(name):
    with open(os.path.join(WEB, name), encoding="utf-8") as f:
        return f.read()


def keys(script):
    """Names of the texts of this script, the same in both languages."""
    en, fr = script.split("const TEXT = {")[1].split("\n};")[0].split("\n  fr: {")
    en, fr = (set(re.findall(r"(?:^|[{,])\s*(\w+): (?:['\"]|\(?[\w, ]+\)? =>)", part)) for part in (en.replace("  en: {", ""), fr))
    assert en == fr
    return en


@pytest.mark.parametrize("page", ["index.html", "studio.html", "emotes.html"])
def test_extended_pages_have_both_languages(page):
    html = read(page)
    script = read(re.search(r'src="/sim/web/(\w+\.js)"', html)[1])
    known = keys(script)
    if "weight.js" in script:                # the test with his real weight has its own texts
        shared = read("weight.js")
        assert not known & keys(shared)
        known |= keys(shared)
        html += shared
    assert set(re.findall(r'data-(?:t|title)="(\w+)"', html)) <= known
