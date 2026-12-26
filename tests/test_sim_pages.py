# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""Pages of the extended simulator: every text in both languages."""
import os
import re

import pytest

SIM = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "sim")


@pytest.mark.parametrize("page", ["index.html", "studio.html", "emotes.html"])
def test_extended_pages_have_both_languages(page):
    web = os.path.join(SIM, "extended", "web")
    with open(os.path.join(web, page), encoding="utf-8") as f:
        html = f.read()
    with open(os.path.join(web, re.search(r'src="/sim/web/(\w+\.js)"', html)[1]), encoding="utf-8") as f:
        text = f.read().split("const TEXT = {")[1].split("\n};")[0]
    en, fr = text.split("\n  fr: {")
    keys = [set(re.findall(r"(?:^|[{,])\s*(\w+): (?:['\"]|\(?[\w, ]+\)? =>)", part)) for part in (en.replace("  en: {", ""), fr)]
    assert keys[0] == keys[1]
    assert set(re.findall(r'data-(?:t|title)="(\w+)"', html)) <= keys[0]
