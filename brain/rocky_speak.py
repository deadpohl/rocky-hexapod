# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0 AND CC-BY-NC-4.0
#
# The speech rules (word lists and rewriting rules) are adapted from
# rocky_say.py, https://github.com/Kuberwastaken/rocky-tts, original script by
# Pedram Amini, CC BY-NC 4.0 (https://creativecommons.org/licenses/by-nc/4.0/).
# Changes: rewritten as a module, French version and more rules added.
"""
rocky_speak.py -- Rocky's speech style: rewrites the LLM's sentences
("Rocky-speak"), in English and in French. Pure module (re only).
"""
import re


# Rules taken from rocky_say.py (Kuberwastaken/rocky-tts, after Pedram
# Amini). The prompt already makes the LLM talk "like Rocky"; these rules
# keep the style consistent even when the model drifts away from it.

ARTICLES = {"a", "an", "the"}
AUXILIARIES = {"is", "are", "was", "were", "will", "would", "should", "could",
               "do", "does", "did", "has", "have", "had", "am", "been", "being"}
CONTRACTIONS = {
    "i'm": "I", "i've": "I", "i'll": "I", "i'd": "I",
    "you're": "you", "you've": "you", "you'll": "you",
    "we're": "we", "we've": "we", "we'll": "we",
    "they're": "they", "they've": "they", "they'll": "they",
    "he's": "he", "she's": "she", "it's": "it", "that's": "that", "there's": "there", "what's": "what",
    "don't": "no", "doesn't": "no", "didn't": "no",
    "can't": "no can", "cannot": "no can", "won't": "no will",
    "isn't": "is not", "aren't": "are not", "wasn't": "was not", "weren't": "were not",
    "haven't": "no have", "hasn't": "no have", "hadn't": "no have",
}
EMPHASIS_MAP = {
    "amazing": "amaze amaze amaze", "wonderful": "amaze amaze amaze",
    "incredible": "amaze amaze amaze", "fantastic": "amaze amaze amaze",
    "excellent": "good good good", "great": "good good good",
    "terrible": "bad bad bad", "awful": "bad bad bad", "horrible": "bad bad bad",
    "happy": "happy happy happy", "excited": "happy happy happy",
    "sad": "sad sad sad", "upset": "sad sad sad",
    "angry": "angry angry angry", "furious": "angry angry angry",
    "confused": "confuse confuse confuse",
    "scared": "scared scared scared", "afraid": "scared scared scared",
    "dangerous": "danger danger danger",
    "absolutely": "yes yes yes", "definitely": "yes yes yes", "certainly": "yes yes yes",
    "impossible": "no can. No no no", "unfortunately": "sad.",
}
# The original also has a "goodbye" rule quoting a line from the movie:
# left out (no spoiler).
PHRASE_MAP = [
    (r"i don'?t understand", "no understand"), (r"i do not understand", "no understand"),
    (r"i don'?t know", "I not know"),
    (r"what do you mean", "what mean"), (r"what does that mean", "what mean"), (r"what does .+ mean", "what mean"),
    (r"i need a word for", "need word."),
    (r"i'?m going to", "I"), (r"going to ", ""),
    (r"want to ", "want "), (r"need to ", "need "), (r"have to ", "must "), (r"try to ", "try "),
    (r"able to ", "can "), (r"in order to ", "to "), (r"because of ", "because "),
    (r"a lot of ", "many "), (r"lots of ", "many "), (r"kind of ", ""), (r"sort of ", ""),
    (r"right now", "now"), (r"at this point", "now"), (r"at the moment", "now"),
    (r"as well", "also"), (r"in addition", "also"), (r"however", "but"), (r"therefore", "so"),
    (r"nevertheless", "but"), (r"furthermore", "also"), (r"approximately", "about"),
    (r"regarding", "about"), (r"concerning", "about"),
    (r"it seems like", "maybe"), (r"it appears that", "maybe"),
    (r"i think that", "I think"), (r"i believe that", "I think"),
    (r"you know what", ""), (r"to be honest", ""), (r"basically", ""), (r"actually", ""), (r"literally", ""),
    (r"really", "very"), (r"extremely", "very very"), (r"incredibly", "very very"),
]


def rocky_transform(text):
    sentences = re.split(r"(?<=[.!?])\s+", text.strip())
    result = []
    for sentence in sentences:
        s = sentence.strip()
        if not s:
            continue
        is_question = s.endswith("?")
        for pattern, replacement in PHRASE_MAP:
            s = re.sub(pattern, replacement, s, flags=re.IGNORECASE)
        new_words = []
        for w in s.split():
            lower = w.lower().rstrip(".,!?;:")
            punct = w[len(lower):] if len(w) > len(lower) else ""
            if lower in CONTRACTIONS:
                new_words.append(CONTRACTIONS[lower] + punct)
            elif lower in EMPHASIS_MAP:
                new_words.append(EMPHASIS_MAP[lower] + punct)
            elif lower in ARTICLES or (lower in AUXILIARIES and new_words):
                # Word removed: its punctuation stays ("what that is." -> "what that.")
                if punct and new_words:
                    new_words[-1] += punct
                continue
            else:
                new_words.append(w)
        s = re.sub(r"\s+", " ", " ".join(new_words)).strip()
        if is_question and "question" not in s.lower():
            s = s.rstrip("?").strip() + ", question?"
        elif is_question:
            s = s.rstrip("?").strip() + "?"
        if s:
            result.append(s[0].upper() + s[1:])
    output = re.sub(r"\s+", " ", " ".join(result))
    output = re.sub(r"\s+([.,!?])", r"\1", output)
    return re.sub(r"\.\.+", ".", output).strip()


# Rocky in French (--mode fr): the prompt does most of the style; here only
# emphasis by repetition and the question form, as in English. No mechanical
# removal of articles: in French it breaks XTTS pronunciation more than it
# adds to the character.
FR_EMPHASIS_MAP = {
    # "super" is not mapped to "bien bien bien": "super" comes up all the time
    # and he said "bien bien bien" far too often.
    "incroyable": "incroyable incroyable", "génial": "bien bien bien",
    "excellent": "bien bien bien", "horrible": "mauvais mauvais mauvais", "affreux": "mauvais mauvais mauvais",
    "content": "content content content", "heureux": "content content content",
    "triste": "triste triste triste", "dangereux": "danger danger danger",
    # Rocky's English words leaking into French
    "amaze": "incroyable", "amazing": "incroyable",
}
FRENCH_OVERRIDE = """LANGUAGE (overrides the speech style rules above)
- In this session, ALWAYS reply in French: the translation computer now outputs French.
- Keep exactly the same Rocky style, in French: very short sentences, simple words, few articles, and the rare question in the form "[sujet], question ?", never an empty one ("Ami, question ?").
- Exclamations in French too: "Incroyable !", never "Amaze".
- Repeated words for emphasis ("Bien bien bien !", "Mauvais mauvais mauvais !") only for a real emotion, and rarely: not in every reply, never twice in a row."""


def rocky_transform_fr(text):
    out = []
    for s in re.split(r"(?<=[.!?])\s+", text.strip()):
        s = s.strip()
        if not s:
            continue
        is_question = s.endswith("?")
        # Emphasis is an exclamation ("Je suis content !"), not the middle of an
        # explanation ("un robot ne peut pas être triste triste triste parce que")
        exclaims = len(s.split()) <= 5
        words = []
        for w in s.split():
            lower = w.lower().rstrip(".,!?;:")
            to = FR_EMPHASIS_MAP.get(lower) if exclaims or lower in ("amaze", "amazing") else None
            words.append(to + w[len(lower):] if to else w)
        s = " ".join(words)
        if is_question and "question" not in s.lower():
            s = s.rstrip("? ").strip() + ", question ?"
        out.append(s[0].upper() + s[1:])
    # "Je arrive": the LLM imitates Rocky's broken speech so far that it drops
    # the elision, which sounds like a mistake rather than his style.
    text = re.sub(r"\b([Jj])e ([aeiouyéèêàâîïôû])", r"\1'\2", " ".join(out))
    return re.sub(r"\.\.+", ".", re.sub(r"\s+", " ", text)).strip()


# Same word repeated in a row: 3 at most ("good good good"), 2 for
# "incroyable". Without this cap, a word already repeated by the LLM was
# multiplied again by the emphasis rule.
MAX_REPEAT = 3
MAX_REPEAT_WORD = {"incroyable": 2}


def _bare(word):
    return re.sub(r"[^\w']", "", word.lower())


def limit_repeats(text):
    out = []
    run_word, run_len = None, 0
    for w in text.split():
        bare = _bare(w)
        run_len = run_len + 1 if bare and bare == run_word else 1
        run_word = bare
        if run_len > MAX_REPEAT_WORD.get(bare, MAX_REPEAT):
            tail = w[len(w.rstrip(".,!?;:")):]
            if tail and out:   # punctuation of the removed word: moved to the previous one
                out[-1] = out[-1].rstrip(".,!?;:") + tail
            continue
        out.append(w)
    return " ".join(out)


# Emphasis by repetition ("Bien bien bien !"): at most one every
# EMPHASIS_EVERY replies (it came too often, sometimes as "Je t'entends bien,
# bien bien."). The others are reduced to the single word ("Bien !"). The
# prompt alone was not enough.
EMPHASIS_EVERY = 4
_REPEAT_RE = re.compile(r"\b(\w+)\b(?:[ ,]+\1\b)+", re.IGNORECASE)
# "Fabien, bien bien bien": the echo of "Fa-bien" sounds odd; with that name
# in the reply, the emphasis becomes "bon bon bon". The sentence may go to the
# voice before the name is written ("Bien bien bien ! Je suis bien. Fabien, tu
# es la."), so when the friend's name ends in "...bien" (rhyme), it is
# "bon bon bon" every time.
_BIEN_RE = re.compile(r"\b(b)ien(?:[ ,]+bien\b)+", re.IGNORECASE)


def has_emphasis(text):
    return bool(_REPEAT_RE.search(text or ""))


def rhymes_with_bien(name):
    """A first name ending in "-bien" (Fabien): "bien bien bien" would echo it."""
    return bool(name) and name.strip().lower().endswith("bien")


def limit_emphasis(text, recent, said=(), rhyme=False):
    """recent: recent replies (most recent last); said: sentences already
    said in this one. Keeps the first emphasis if there was none in the last
    EMPHASIS_EVERY - 1 replies nor earlier in this one, reduces all the others
    to the single word. rhyme (see rhymes_with_bien): "bien bien bien" always
    becomes "bon bon bon"."""
    allowed = [not any(has_emphasis(r) for r in list(recent)[-(EMPHASIS_EVERY - 1):] + list(said))]

    def one(m):
        if allowed[0]:
            allowed[0] = False
            return m.group(0)
        return m.group(1)
    out = _REPEAT_RE.sub(one, text or "")
    if rhyme or "fabien" in " ".join([out, *said]).lower():
        out = _BIEN_RE.sub(lambda m: m.group(1) + "on bon bon", out)
    return out


# He described the same thing again every turn, barely changing the words
# ("Creature poilue. Elle dort." x6, "Long fils blancs" x4); neither the
# prompt nor reminding him of his own replies helped (the reminder made it
# worse). A sentence whose important words were almost all said in the last
# STALE_REPLIES replies is dropped.
STALE_REPLIES = 4
STALE_SHARE = 0.66   # share of important words already said from which the sentence is dropped
_STOP_WORDS = set("""le la les un une des de du d l et ou mais donc il elle ils elles je tu nous vous on ce cet cette
ces c est sont suis es a ai as avec pour par sur sous dans en au aux ne pas plus tres très bien oui non ami fabien
question the a an and or is are am i you he she it they we of to in on at for with very not yes no friend
creature créature creatures créatures humain humaine humains human humans petit petite petits petites grand grande
grands grandes nouveau nouvelle nouvel new small big little""".split())
# (generic words: without them, "Petite creature humaine." was dropped and only
# "Elle est petite !" remained, with no subject)


def _content_words(text):
    """Stems (first 4 letters) of the important words: "poils" = "poilue"."""
    words = re.findall(r"[a-zA-Zà-ÿ]+", (text or "").lower())
    return {w[:4] for w in words if len(w) > 2 and w not in _STOP_WORDS}


def drop_stale(text, recent, said=()):
    """Drops the sentences that only repeat (important words already said,
    see STALE_SHARE) his last replies or the current one (said)."""
    seen = set()
    for r in list(recent)[-STALE_REPLIES:] + list(said):
        seen |= _content_words(r)
    kept = []
    for s in re.split(r"(?<=[.!?])\s+", (text or "").strip()):
        words = _content_words(s)
        if words and len(words & seen) / len(words) >= STALE_SHARE:
            continue
        kept.append(s)
        seen |= words
    return " ".join(k for k in kept if k)


def _norm_sentence(s):
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", "", s.lower())).strip()


SHORT_SENTENCE_WORDS = 3


def _is_short(n):
    """Short sentence ("Petite creature.", "Six legs.") but not an emphasis
    ("bien bien bien": that one is not wanted in every reply)."""
    words = n.split()
    return len(words) <= SHORT_SENTENCE_WORDS and len(set(words)) > 1


def drop_repeats(text, recent, threshold=0.85):
    """Drops the sentences nearly identical to one said recently (recent: list
    of replies, oldest to newest), e.g. "Friend! I here." two replies in a row.
    A short sentence is only compared to the last reply: otherwise "Petite
    creature." disappeared once he had said it, and the reply lost its subject
    ("Six legs."). Returns the remaining text (possibly empty)."""
    import difflib
    split = lambda t: re.split(r"(?<=[.!?])\s+", t.strip())   # noqa: E731

    def norms(replies):
        # Sentences said AND whole replies ("Friend! I here." == "Friend, I here!")
        return [n for r in replies for n in [_norm_sentence(r)] + [_norm_sentence(x) for x in split(r)] if n]

    seen, seen_last = norms(recent), norms(recent[-1:])
    kept = []
    for s in split(text):
        n = _norm_sentence(s)
        if not n:
            continue
        if any(difflib.SequenceMatcher(None, n, r).ratio() >= threshold
               for r in (seen_last if _is_short(n) else seen)):
            continue
        kept.append(s)
        seen.append(n)
        seen_last.append(n)
    return " ".join(kept)


RETAKE_MIN_WORDS = 4
RETAKE_SIMILARITY = 0.8


def is_retake(text, earlier):
    """Your sentence repeats a recent one almost word for word (earlier: your
    previous sentences): a new take for a video (the same question asked ten
    times; his repeat filter threw his answer away and he described the room
    instead). Short sentences ("oui", "ok") do not count."""
    import difflib
    n = _norm_sentence(text)
    if len(n.split()) < RETAKE_MIN_WORDS:
        return False
    return any(difflib.SequenceMatcher(None, n, _norm_sentence(e)).ratio() >= RETAKE_SIMILARITY for e in earlier)


# What you hold, what you show (see rocky_voice HOLD_NOTE, WTF_NOTE)
HOLD_WORDS = ("dans ma main", "dans la main", "dans mes mains", "je tiens", "que je tiens", "qu'est-ce que c'est",
              "qu'est ce que c'est", "c'est quoi", "what am i holding", "in my hand", "what is this", "what's this")
SHOW_WORDS = ("regarde", "tiens", "montre", "vois", "voilà", "voila", "look", "see", "this is", "check")


def asks_what_held(text):
    """You ask him what you are holding or what it is."""
    t = text.lower().replace("’", "'")
    return any(w in t for w in HOLD_WORDS)


def wants_wtf(text):
    """Your words invite him to describe something new: you show it or ask him to look."""
    t = text.lower().replace("’", "'")
    return asks_what_held(t) or any(re.search(rf"\b{re.escape(w)}\b", t) for w in SHOW_WORDS)


_PERSON_WORDS = {"i", "you", "je", "tu", "moi", "toi", "fabien", "friend", "ami", "we", "nous", "my", "mon", "ma"}


def looks_like_wtf(sentences):
    """Reply that looks like an offbeat description when he forgot the
    [coin: ...] tag: after a one-word call ("Fabien.", "Amaze!"), a short label
    with no "I", "you" or your name ("Furry creature.", "Lower limbs.").
    Otherwise "I take image now." was taken for a gem."""
    words = [re.findall(r"[a-zà-ÿ']+", s.lower()) for s in sentences]
    words = [w for w in words if w]
    while len(words) > 1 and len(words[0]) == 1:
        words.pop(0)
    return bool(words) and len(words[0]) <= 5 and not (set(words[0]) & _PERSON_WORDS)


def parse_coin(value):
    """[coin: the cat = machine biologique poilue] -> ("the cat", "machine biologique poilue"), or None."""
    earth, sep, alien = value.partition("=")
    earth, alien = earth.strip(" \"'"), alien.strip(" \"'.")
    return (earth, alien) if sep and earth and alien else None


# Question form: "[subject], question ?" -- comma before "question", question
# mark right after, and that ends the sentence. The LLM sometimes forgot the
# comma or ended with a period ("Nourriture question."), and then the voice
# did not take the questioning tone.
_QUESTION = re.compile(r"[\s,;:]*\bquestion\b[\s.!?,;:]*", re.IGNORECASE)
# "question" used as a noun ("Bonne question !", "Good question."): not a
# Rocky question.
_QUESTION_NOUN = {"good", "great", "bad", "big", "small", "one", "a", "the", "my", "your", "this", "that", "no",
                  "bonne", "mauvaise", "grande", "une", "la", "ta", "ma", "cette", "quelle", "de", "des", "les"}


def _split_sentences(text):
    return [s for s in re.split(r"(?<=[.!?])\s+", text.strip()) if s.strip()]


def fix_questions(text, lang="en"):
    mark = ", question ?" if lang == "fr" else ", question?"
    out = []
    pending = _split_sentences(text)
    while pending:
        s = pending.pop(0)
        m = _QUESTION.search(s)
        before = s[:m.start()] if m else ""
        words = before.split()
        if not m or not words or words[-1].lower().strip(",;:") in _QUESTION_NOUN:
            out.append(s)
            continue
        out.append(before.rstrip(" ,;:") + mark)
        after = s[m.end():].strip()
        if after:   # "question" in the middle: the rest becomes another sentence
            pending.insert(0, after[0].upper() + after[1:])
    return " ".join(out)


_EMPTY_QUESTION_WORDS = {"ami", "amie", "mon", "friend", "my", "question"}


def empty_question(sentence):
    """"Ami, question ?": a question that asks nothing. The prompt alone is
    not enough (3 out of 24 replies in the gesture test bench)."""
    words = re.findall(r"\w+", sentence.lower())
    return all(w in _EMPTY_QUESTION_WORDS for w in words)


def one_question(text, asked, allow=True, said=False):
    """Only one question per reply, and it ends it: after it, Rocky stops and
    waits for the answer (he used to fire questions one after another).
    Applied to each piece of the stream; the reply state carries from one call
    to the next: asked (a question was already said), said (something was
    already said). allow=False: no question at all, unless it is the only
    content (otherwise he would say nothing).
    Returns (kept text, asked)."""
    kept = []
    for s in _split_sentences(text):
        if asked:
            break
        if s.endswith("?") and (not allow or empty_question(s)) and (kept or said):
            continue
        kept.append(s)
        asked = s.endswith("?")
    return " ".join(kept), asked


OLD_PROMPT_NOTE = "(You spoke on your own.)"   # internal instruction already answered (see history_text)


def history_text(content):
    """Already answered message, in the history (rocky_voice.trim_history):
    without the internal notes describing his image (view, faces, light...
    60 to 150 tokens each). With a 3169-token system prompt out of 4096, those
    notes made the request overflow from 8 history messages (error 400,
    history cut). Your words stay; a whole internal instruction becomes one
    line."""
    if content.startswith("("):
        return OLD_PROMPT_NOTE if len(content) > len(OLD_PROMPT_NOTE) else content
    cut = content.find(" (")
    return content[:cut] if cut > 0 else content


_BARE_COMMAND = re.compile(r"^\s*(?:move|look|emote|photo|voice)\s*:\s*(?:look|left|right|wait|stop|come|follow|explore|"
                           r"search|go_to|look_around|look_at_me|hide_and_seek|turn_left|turn_right|step_forward|"
                           r"step_back|cancel|now|louder|softer|faster|slower|normal|hello|impatient|alarmed|tough)"
                           r"\b[.!]?\s*", re.IGNORECASE)


def rocky_line(sentence, allow_question=True, lang="en"):
    """LLM sentence -> sentence spoken by Rocky. The word SILENT (the answer
    to spontaneous turns when nothing is interesting) is never said.

    allow_question=False drops questions, unless nothing else is left: even
    with an explicit prompt, gemma3:4b ends 5 replies out of 8 with
    "You ... question?" (measured), the prompt alone is not enough."""
    sentence = re.sub(r"\bSILENT\b\.?", "", sentence).strip()
    # Command written without brackets ("Move: look"): never said
    sentence = _BARE_COMMAND.sub("", sentence).strip()
    if not sentence:
        return ""
    out = limit_repeats(rocky_transform_fr(sentence) if lang == "fr" else rocky_transform(sentence))
    out = fix_questions(out, lang)
    if not allow_question:
        statements = [s for s in re.split(r"(?<=[.!?])\s+", out) if s and not s.endswith("?")]
        if statements:
            out = " ".join(statements)
    return out
