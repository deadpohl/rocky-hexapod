# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
naming.py -- Another name than Rocky.

ROCKY_NAME in settings.conf (see brain_settings.robot_name), or said out loud:
"Rocky, maintenant tu t'appelles Caillou". The name is used for listening
(wake.set_name, by its sound), as a hint for Whisper, and in the prompts, all
written for "Rocky". Without ROCKY_NAME, nothing changes.
"""
import re

import brain_settings

_WORD = r"([A-ZÀ-ÖØ-Þ][\wà-öø-ÿ'-]+)\b"   # (Whisper writes names with a capital)
_CALL_RE = re.compile(r"\b(?i:t'appeler|appelle-toi|tu t'appelles(?: maintenant)?|ton (?:nouveau )?(?:nom|prénom),? (?:c'est|est|sera)|"
                      r"your (?:new )?name is(?: now)?|call you) " + _WORD)
_QUESTION_RE = re.compile(r"\?$|^(est-ce|qu'est-ce|qui|pourquoi|comment|what|who|why|is|do|did)\b", re.IGNORECASE)
# "Je peux t'appeler Max ?" is a request, "Tu t'appelles Max ?" a question
_MAY_I_RE = re.compile(r"\b(tu (peux|pourrais|veux bien)|(peux|pourrais|veux)-tu|je (peux|pourrais)|puis-je|"
                       r"(can|could|will) you|(can|may|could) i)\b", re.IGNORECASE)
_NEGATED_RE = re.compile(r"\b(t'appelles|t'appeler|appelle-toi)\b.{0,3}\b(pas|plus|jamais)\b|\b(don't|not) call you\b",
                         re.IGNORECASE)
_NOT_NAMES = {"moi", "toi", "bien", "bon", "ok", "oui", "non", "pareil", "super", "merci", "comment", "comme",
              "tomorrow", "later", "back", "tonight"}
# "I'll call you Monday" says when, not who ("je vais t'appeler lundi" too)
_CALL_YOU_RE = re.compile(r"(call you|t'appeler) $", re.IGNORECASE)
_DATES = set("monday tuesday wednesday thursday friday saturday sunday january february march april may june july august "
             "september october november december christmas easter halloween thanksgiving "
             "lundi mardi mercredi jeudi vendredi samedi dimanche janvier février mars avril mai juin juillet août "
             "septembre octobre novembre décembre noël pâques".split())
# ...unless the sentence is clear: "I'll call you Friday from now on"
_FROM_NOW_RE = re.compile(r"\b(from now on|désormais|dorénavant|à partir de maintenant)\b", re.IGNORECASE)

NAME_NOTE = ("\n\nYOUR NAME: {name}. Your friend chose it for you. It is your only name: when asked, say you are {name}, "
             "and never call yourself Rocky.")
RENAME_NOTE = (" (Your friend just gave you a new name: from now on you are {name}, and only {name}. "
               "React to your new name in one short sentence.)")


def new_name(text):
    """The name your words give him, or None."""
    t = " ".join((text or "").replace("’", "'").split())
    m = _CALL_RE.search(t)
    if not m or _NEGATED_RE.search(t) or (_QUESTION_RE.search(t) and not _MAY_I_RE.search(t)):
        return None
    if m.group(1).lower() in _DATES and _CALL_YOU_RE.search(t[:m.start(1)]) and not _FROM_NOW_RE.search(t):
        return None
    name = brain_settings.valid_name(m.group(1))
    return name if name and name.lower() not in _NOT_NAMES else None


def renamed(text, name):
    """Instructions written for "Rocky", for the name he goes by."""
    return text if name == brain_settings.DEFAULT_NAME else re.sub(r"\bRocky\b", name, text)


def named_prompt(prompt, name):
    """The system prompt, for the name he goes by (unchanged for Rocky)."""
    return prompt if name == brain_settings.DEFAULT_NAME else renamed(prompt, name) + NAME_NOTE.format(name=name)
