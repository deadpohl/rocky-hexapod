# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
understand.py -- What your words ask for, read by code and not by the LLM.

Measured with Gemma 4 E4B (brain-mac/scenarios/comprehension.json, 33 replies): with
the camera image on every sentence it answered 16 of them, describing who is
in front of it for the others; without the image, 30. And it said "I remember"
without writing the memory. Hence:

- wants_view: does the sentence need the camera? (--vision asked)
- is_question: a direct question, whose answer must not be removed because it
  was already said ("What is your name?" twice).
- needs_thought: a sentence that deserves more than a quick reaction.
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
    r"webcam|décri(s|re|t)|j'ai l'air|air de quoi|(tu )?m'(as|avais|a) vue?|je (souris|pleure|bouge|lève|fais quoi|suis où|suis seule?)|"
    r"(j'ai|qu'est-ce que j'ai|j'ai quoi) (dans|sur|à) (la|le|les|ma|mon|mes) (main|mains|tête|visage|nez|yeux|cou|dos)|"
    r"qui (je suis|suis-je)|(quelqu'un|qui|seule?) avec moi|quel âge (j'ai|ai-je|tu me donnes)|tu me trouves (?!une?\b)|(une?|ma) barbe|chapeau|casquette|bonnet|"
    r"(mon|ma|mes) (tee-shirt|t-shirt|chemise|pull|veste|robe|pantalon|chaussures?|cheveux)|(il )?fait (jour ou nuit|nuit ou jour|sombre)|(il y a|vois) (quoi )?autour|"
    r"describe|am i (smiling|crying|alone|sitting|standing|moving)|who am i|seen me|do i look|my (shirt|t-shirt|hat|clothes)|hat|"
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


# After a question about the image: about the image again
_VIEW_AGAIN_RE = re.compile(r"^(et |and )?(maintenant|là|now|encore|tu es sûre?|t'es sûre?|vraiment|are you sure|really|again)\b[^.!?]{0,15}[?.! ]*$",
                            re.IGNORECASE)


def wants_view(text, before=False):
    """The answer needs what the camera sees. before: so did your last sentence."""
    t = _NOT_VIEW_RE.sub(" ", _clean(text))
    return bool((before and _VIEW_AGAIN_RE.search(t)) or _VIEW_RE.search(t) or _WHAT_RE.search(t) or moves.wants_teach(t) or moves.wants_whole_view(t) or moves.wants_point(t))


_QUESTION_RE = re.compile(
    r"^(et (toi|moi|lui|elle),? *)?(est-ce|qu'est-ce|qui|que|quoi|quel(le)?s?|où|quand|comment|combien|pourquoi|"
    r"c'est quoi|what|who|where|when|why|how|which|do|does|did|is|are|can|could|will|would)\b", re.IGNORECASE)


def is_question(text):
    t = _clean(text)
    return t.endswith("?") or bool(_QUESTION_RE.match(t))


_THOUGHT_RE = re.compile(
    r"\b(pourquoi|explique[sz]?|expliquer|comment (ça|ca|on|tu|je|se|est|sont|fait|font|fonctionne|marche|faire)|"
    r"c'est quoi,? (un|une|le|la|les|l'|des)|qu'est[- ]ce qu'(un|une)\b|que penses-tu|tu (en )?penses|qu'est-ce que tu penses|"
    r"à ton avis|selon toi|d'après toi|tu crois|crois-tu|imagine|invente|si (tu|je|on|un|une|le|la|les)|"
    r"(quelle est|c'est quoi) la différence|compare[rz]?|combien (font|fait|ça fait|de temps|coûte|j'en ai|en reste|il)|"
    r"quel âge|calcule[rz]?|devinette|aide[- ]moi à|conseil(le|les)?|raconte|parle[- ]moi de|"
    r"plus (grand|petit|vieux|vieille|loin|lourd|léger|rapide|jeune)e?s? que|triste|heureu(x|se)|peur|vexée?|"
    r"why|explain|how (does|do|is|can|would|to|come)|what do you think|in your opinion|do you (think|believe)|imagine|"
    r"what if|if (you|i|we|a|the)|the difference|compare|how (old|long|much)|riddle|help me|advice|tell me about|"
    r"sad|happy|afraid|scared|(bigger|smaller|older|heavier|faster) than)\b", re.IGNORECASE)
# "Comment tu t'appelles ?", "comment ça va ?": quick answers
_QUICK_RE = re.compile(r"\b(comment (tu t'appelles|t'appelles|ça va|ca va|vas-tu|tu vas|je m'appelle|s'appelle)|"
                       r"how (are you|is it going))\b", re.IGNORECASE)
_FREE = ("3 to 5 complete sentences are allowed this time, simple words, still you. Give the true reason and link your "
         "ideas (because, so, if, but). No vague remark about engineering, no question at the end.)")
LONGER_NOTE = " (This deserves a real answer. " + _FREE
PLAN_NOTE = (" (This deserves a real answer. First think in silence, inside ONE command at the very start: [think: ...], never "
             "spoken: the numbers and facts you were given, then ONE operation per step with its result (\"3 bags of 5: "
             "3 x 5 = 15; 4 eaten: 15 - 4 = 11\"; \"deux fois mon âge\" = my age x 2, never + 2), then the answer. Then answer aloud, with that answer. "
             + _FREE)
# At 0.8, the usual one, the E4B sometimes added 2 for "deux fois" (1 try out of 12)
PLAN_TEMPERATURE = 0.2
# A calculation, ages, sizes, who is who: the small model gets them wrong when it
# answers straight away, and right after a short plan (about 2 s more on an M1 Pro)
_PLAN_RE = re.compile(
    r"\b(combien|calcule[rz]?|quel âge|(deux|trois|quatre|cinq|dix|\d+) (fois|ans)|le double|la moitié|le tiers|devinette|énigme|"
    r"(le|la)quel(le)?|plus (loin|près|grande?|petite?|vieux|vieille|jeune|lourde?|rapide)|"
    r"how (many|much|old)|calculate|years old|twice|half|times|riddle|which one|"
    r"(farther|further|closer|bigger|smaller|older|younger|heavier|faster))\b", re.IGNORECASE)


def needs_thought(text):
    """The sentence deserves more than a quick reaction: a reason, an opinion,
    a calculation, a feeling, or simply a real question or a long sentence. Not
    what asks for a movement, nor what the camera answers."""
    t = _QUICK_RE.sub(" ", _clean(text))
    if _THOUGHT_RE.search(t):
        return True
    words = len(t.split())
    return (words >= 8 or (words >= 5 and is_question(t))) and not wants_view(t) and not moves.move_from_words(t, False)


def thought_note(text, mode="auto"):
    """Instruction added to a sentence that deserves thought ("" otherwise).
    mode: longer, plan, or auto (a plan for calculations and comparisons only)."""
    if not needs_thought(text):
        return ""
    return PLAN_NOTE if mode == "plan" or (mode == "auto" and _PLAN_RE.search(_clean(text))) else LONGER_NOTE


_NAME = r"([A-ZÀ-ÖØ-Þ][\wà-öø-ÿ'-]+)\b(?! *\?)"   # (Whisper writes names with a capital)
_FRIEND_RE = re.compile(r"\b(?i:je m'appelle|moi,? c'est|c'est moi,?|mon prénom,? (?:c'est|est)|mon nom,? (?:c'est|est)|"
                        r"my name is|my name's|call me|appelle-moi) " + _NAME)
_KEEP_RE = re.compile(r"\b(?P<verb>retiens|retenir|souviens-toi|souviens toi|te souvenir|rappelle-toi|n'oublie pas|"
                      r"mémorise|garde en mémoire|remember|don't forget)(?: bien)?(?:,| :)? "
                      r"(?P<that>que |qu'|that )?(?:de |to )?", re.IGNORECASE)
# The verb alone is not a request ("I can't remember the word", "je retiens mal
# les noms"): what comes just before it decides.
# English: the start of a sentence, or words that ask it of him
_ASKED_EN_RE = re.compile(
    r"(?:(?:^|[,.;:!?]) *(?:(?:ok|okay|so|now|and|but|then|also|please|just|always|rocky|hey(?: \w+)?|try to|be sure to|make sure (?:to|you)),? +)*|"
    r"\b(?:please|rocky|you to|you (?:must|should|have to|need to)|(?:can|could|will|would) you(?: please| also| always)?) +)$", re.IGNORECASE)
# French: not with another subject, and an infinitive only when asked of him
_OWN_FR_RE = re.compile(r"\b(?:je|on|nous|il|elle|ils|elles|qui|ça)(?: (?:ne|me|te|le|la|les|y))* *$|\bj'$", re.IGNORECASE)
_ASKED_FR_RE = re.compile(r"\b(?:tu (?:peux|pourrais|dois|devrais|vas|veux bien)|(?:peux|pourrais|veux)-tu|il (?:faut|faudrait)(?: que tu)?|faut|"
                          r"(?:essaie|essaye|tâche|te demande) (?:de|à)|pense à)"
                          r"(?: (?:bien|aussi|me|le|la|te|s'il te plaît))* *$", re.IGNORECASE)
_POLITE_RE = re.compile(r"\b(tu (peux|pourrais|veux bien)|(peux|pourrais|veux)-tu|(can|could|will) you)\b", re.IGNORECASE)
_FIX_RE = re.compile(r"^(?:mais )?(non|pas|no|not)\b|\bpas\b.*\bmais\b|\b(corrige|en fait|actually)\b", re.IGNORECASE)
_NOT_NAMES = ("rocky", "moi", "toi", "bien", "bon", "ok", "oui", "non", "pareil", "super", "bravo", "merci")
FRIEND_FACT = "Friend's name is "


def friend_name(text):
    """The name you give yourself, or None."""
    m = _FRIEND_RE.search(_clean(text))
    return m.group(1) if m and m.group(1).lower() not in _NOT_NAMES else None


_KNOWN_RE = re.compile(r"\b(?:name is|named|is called|called|new name:|s'appelle|s'appellent) " + _NAME)


# "Voici Paul", "ma fille s'appelle Léa": he used to answer "I note" without noting
_OTHER_RE = re.compile(r"\b((?i:mon|ma|notre|my|our) (?:[\w-]+ ){1,3}?(?i:s'appelle|is named|is called)) " + _NAME)
_MEET_RE = re.compile(r"\b(?i:voici|je te présente|(?:il|elle) s'appelle|this is|meet|(?:his|her) name is) "
                      r"(?:(?i:mon|ma|notre|my|our) (?:[\w-]+ ){1,2}?)?" + _NAME)


def others(text):
    """The people and animals you name for him, as facts to remember."""
    t = _clean(text)
    if is_question(t):
        return []
    m = _OTHER_RE.search(t)
    if m:
        return [f"Friend said: {m.group(1)} {m.group(2)}"]
    m = _MEET_RE.search(t)
    return [f"Friend introduced someone named {m.group(1)}"] if m and m.group(1).lower() not in _NOT_NAMES else []


def hotwords(first, mem, limit=6):
    """Words for Whisper to favor: his name, then the names in memory (names
    are what it mishears most)."""
    names = [first] if first else []
    for f in reversed(mem.facts if mem else []):
        for n in _KNOWN_RE.findall(_clean(f["fact"])):
            if n not in names and len(names) <= limit:
                names.append(n)
    return ", ".join(names)


def to_keep(text):
    """What your words ask him to remember, word for word, or None."""
    for m in _KEEP_RE.finditer(text):
        verb, before, rest = m.group("verb").lower(), text[:m.start()], text[m.end():]
        if len(rest) < 4:
            continue
        if verb in ("remember", "don't forget"):
            asked = (_ASKED_EN_RE.search(before) or (m.group("that") and re.search(r"\b(?<!try )(and|but|so) $", before, re.IGNORECASE)))
            if re.match(r"(when|the (time|day)s?)\b", rest, re.IGNORECASE) and not m.group("that"):
                asked = None   # "Remember when we...": a memory shared, not a request
        elif verb in ("retenir", "te souvenir"):
            asked = _ASKED_FR_RE.search(before)
        else:
            asked = not _OWN_FR_RE.search(before)
        if asked:
            return rest
    return None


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
    keep = to_keep(t)
    if keep and (not is_question(t) or _POLITE_RE.search(t)) and not friend_name(keep):
        add(f"Friend asked to remember: {keep.strip(' .!?')}")
    else:
        for fact in others(t):
            add(fact)
    return added
