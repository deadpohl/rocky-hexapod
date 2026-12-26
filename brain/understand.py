# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
understand.py -- What your words ask for, read by code and not by the LLM.

Measured with Gemma 4 E4B (chat_scenarios/comprehension.json, 33 replies): with
the camera image on every sentence it answered 16 of them, describing who is
in front of it for the others; without the image, 30. And it said "I remember"
without writing the memory. Hence:

- wants_view: does the sentence need the camera? (--vision asked)
- is_question: a direct question, whose answer must not be removed because it
  was already said ("What is your name?" twice).
- facts: your name and "remember that...", written to memory word for word.

French and English.
"""
import re

import rocky_moves as moves

_VIEW_RE = re.compile(
    r"\b(regarde[sz]?|regarder|vois|voir|voyez|observe[sz]?|montre|montrer|tiens|voil[àa]|aperçois|"
    r"cam[ée]ra|image|pouce|bravo|coucou|par là|là-bas|devant (toi|moi)|derrière (toi|moi)|autour de (toi|moi)|"
    r"à côté de (toi|moi)|sur la table|dans la pièce|dans ma main|dans mes mains|je tiens|je porte|porté?-je|lunettes|"
    r"habillée?|vêtements?|couleur|combien de (doigts|personnes)|on est combien|je ressemble|mon visage|"
    r"mes cheveux|ma barbe|reconnais|reconna[iî]tre|c'est qui|présenter?|au-dessus|en dessous|(quoi|qui|il y a.*) à (gauche|droite)|où (est|sont|suis)|qui est (là|avec|devant)|"
    r"et (ça|ca|là|celui-là|celle-là)(?= *[?.!]|$)|"
    r"look|see|watch this|show|camera|picture|thumbs|over there|in front of|behind (you|me)|around (you|me)|"
    r"on the table|in the room|in my hands?|am i holding|wearing|glasses|colou?r|how many (fingers|people)|my (face|hair|beard)|"
    r"recogni[sz]e|where (is|are|am)|who is (here|there|with)|what about this)\b", re.IGNORECASE)
# "What is it?" with nothing named: about what you show ("c'est quoi une étoile ?" is not)
_WHAT_RE = re.compile(r"\b(c'est quoi|qu'est[- ]ce que c'est|what is|what's|what are)"
                      r"( (que )?(ça|ca|ce|cet|cette|ces|this|that|these|those|it)\b|,? *(ça|ca|là)?[ ?.!]*$)", re.IGNORECASE)
# "see" and "voir" that do not ask to look
_NOT_VIEW_RE = re.compile(r"\b(tu veux qu.on te présente|tu vois ce que je veux dire|rien à voir|on verra|à voir avec|you see what i mean|"
                          r"i see|see you|let's see|nothing to see|look forward)\b", re.IGNORECASE)


def _clean(text):
    return " ".join((text or "").replace("’", "'").split())


def wants_view(text):
    """The answer needs what the camera sees."""
    t = _NOT_VIEW_RE.sub(" ", _clean(text))
    return bool(_VIEW_RE.search(t) or _WHAT_RE.search(t) or moves.wants_teach(t) or moves.wants_whole_view(t) or moves.wants_point(t))


_QUESTION_RE = re.compile(
    r"^(et (toi|moi|lui|elle),? *)?(est-ce|qu'est-ce|qui|que|quoi|quel(le)?s?|où|quand|comment|combien|pourquoi|"
    r"c'est quoi|what|who|where|when|why|how|which|do|does|did|is|are|can|could|will|would)\b", re.IGNORECASE)


def is_question(text):
    t = _clean(text)
    return t.endswith("?") or bool(_QUESTION_RE.match(t))


_NAME = r"([A-ZÀ-ÖØ-Þ][\wà-öø-ÿ'-]+)(?! *\?)\b"   # (Whisper writes names with a capital)
_FRIEND_RE = re.compile(r"\b(?i:je m'appelle|moi,? c'est|c'est moi,?|mon prénom,? (?:c'est|est)|mon nom,? (?:c'est|est)|"
                        r"my name is|my name's|call me|appelle-moi) " + _NAME)
_KEEP_RE = re.compile(r"\b(?:retiens|retenir|souviens-toi|souviens toi|te souvenir|rappelle-toi|n'oublie pas|"
                      r"mémorise|garde en mémoire|remember|don't forget)(?: bien)?(?:,| :)? "
                      r"(?:que |qu'|that |de |to )?(.{4,})", re.IGNORECASE)
_POLITE_RE = re.compile(r"\b(tu (peux|pourrais|veux bien)|(peux|pourrais|veux)-tu|(can|could|will) you)\b", re.IGNORECASE)
_FIX_RE = re.compile(r"^(?:mais )?(non|pas|no|not)\b|\bpas\b.*\bmais\b|\b(corrige|en fait|actually)\b", re.IGNORECASE)
_NOT_NAMES = ("rocky", "moi", "toi", "bien", "bon", "ok", "oui", "non", "pareil", "super", "bravo", "merci")
FRIEND_FACT = "Friend's name is "


def friend_name(text):
    """The name you give yourself, or None."""
    m = _FRIEND_RE.search(_clean(text))
    return m.group(1) if m and m.group(1).lower() not in _NOT_NAMES else None


_KNOWN_RE = re.compile(r"\b(?:name is|named|called|new name:|s'appelle|s'appellent) " + _NAME)


def hotwords(first, mem, limit=6):
    """Words for Whisper to favor: his name, then the names in memory (names
    are what it mishears most)."""
    names = [first] if first else []
    for f in reversed(mem.facts if mem else []):
        for n in _KNOWN_RE.findall(_clean(f["fact"])):
            if n not in names and len(names) <= limit:
                names.append(n)
    return ", ".join(names)


def store(mem, text):
    """Writes to memory what your words ask to keep. Returns the facts added.
    A question ("tu te souviens que... ?") writes nothing, a polite request
    ("tu peux retenir que... ?") does."""
    t = _clean(text)
    added = []

    def add(fact):
        if mem.add(fact, asked=True):
            added.append(fact)

    name = friend_name(t)
    if name:
        known = [f["fact"] for f in mem.facts if f["fact"].startswith(FRIEND_FACT)]
        if known and known[-1] == FRIEND_FACT + name:
            pass
        elif known and not _FIX_RE.search(t):
            add(f"Someone else is named {name}")   # a visitor introduces themselves
        else:
            mem.remove(lambda fact: fact.startswith(FRIEND_FACT))   # misheard the first time
            add(FRIEND_FACT + name)
    m = _KEEP_RE.search(t)
    if m and (not is_question(t) or _POLITE_RE.search(t)) and not friend_name(m.group(1)):
        add(f"Friend asked to remember: {m.group(1).strip(' .!?')}")
    return added
