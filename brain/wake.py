# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""Wake word and conversation session.

Two states: standby (only listens for his name) and session (answers
everything). Each exchange extends the session; with no speech for `timeout`
seconds, back to standby. When Rocky speaks on his own, a shorter window lets
you answer him without saying his name again.

No wake word engine: in standby, Whisper transcribes every utterance and we
look for the name (with the variants Whisper writes)."""
import difflib
import re
import time
import unicodedata

WAKE_NAME = "rocky"
# Variants seen (or plausible) in Whisper's output, accents removed.
_VARIANTS = {"rocky", "rocki", "rockie", "rocke", "rockey", "roky", "roki", "rokie", "rokki",
             "roqui", "roquie", "rocqui", "rocquie", "rocquy", "rocy",
             # seen in the logs with the real mic: 8 calls out of 18 were missed without them
             "roquis", "rokis", "rokik", "roquet", "roque", "rockis", "rokky", "rookie"}
# Name split in two words by Whisper ("Ron Kee, qu'est-ce que tu vois ?")
_SPLIT_VARIANTS = {"ronkee", "rokee", "rockee", "rokey", "roki"}
# Words spelled close to "rocky" but real: never a call.
_NOT_THE_NAME = {"rock", "rocks", "rocker", "ricky", "rocket", "rocco", "rocca"}
_HEAD_WORDS = 5   # the name counts if it is in the first 5 words...
_TAIL_WORDS = 3   # ... or the last 3 ("Qu'est-ce que tu vois, Rocky ?")


# End of sentence (latency): a last word announcing more ("et", "parce
# que"...) means you have not finished, even with a period.
_OPEN_ENDINGS = {"et", "mais", "ou", "donc", "alors", "parce", "que", "qui", "quoi", "euh", "hum", "le", "la",
                 "les", "un", "une", "des", "du", "de", "a", "au", "aux", "en", "pour", "avec", "sur", "dans",
                 "si", "comme", "quand", "mon", "ma", "mes", "ton", "ta", "tes", "ce", "cette", "cest",
                 "and", "but", "or", "so", "the", "an", "to", "of", "because", "with", "my", "your", "uh", "um"}


# Start of a sentence followed by a pause: "Hey... Rocky, stop" was
# transcribed "Aie !" from the "Hey" alone, seen as finished, and the "stop"
# was lost. So a single word, or only the name and interjections, is not a
# finished sentence, except these answers that are complete on their own.
_INTERJECTIONS = {"hey", "he", "eh", "oh", "ah", "aie", "bon", "hep", "hello", "hi", "dis", "tiens", "ecoute",
                  "regarde", "look", "ok", "okay", "alors", "salut", "coucou", "bonjour"}
_COMPLETE_ALONE = {"stop", "oui", "non", "merci", "bravo", "super", "genial", "parfait", "daccord", "exactement",
                   "yes", "no", "thanks", "great"}


def sentence_finished(text):
    """Does the transcription (Whisper adds punctuation) look like a finished
    sentence? Used to skip waiting for the whole end silence when it does.
    Only on a real final period (not "..."), and not on a word announcing
    more. An empty sentence is never "finished"."""
    t = text.strip()
    if len(t) < 2 or t.endswith(("...", "…", ",", "-")) or t[-1] not in ".?!":
        return False
    words = [w for w in (_plain(x) for x in t.split()) if w]
    if len(words) == 1 and words[0] not in _COMPLETE_ALONE:
        return False
    if all(w in _INTERJECTIONS or is_name(w) for w in words):
        return False   # "Hey Rocky !": the rest often comes after a pause
    return words[-1] not in _OPEN_ENDINGS


# Hesitations alone ("Euh..." while he was turning, and Rocky answered
# "Nouveau humain. Grand. Tres etrange."): nothing to answer.
_FILLERS = {"euh", "heu", "hum", "hmm", "mmh", "mh", "ben", "bah", "beh", "uh", "um", "erm", "hm"}


def is_filler(text):
    """Is the transcription only a hesitation ("Euh...", "Hum.", "...")?"""
    words = [w for w in (_plain(x) for x in text.split()) if w]
    return all(w in _FILLERS for w in words)


# Sentence said to another assistant ("OK Google, mets la musique" -> "Google
# fait de la musique. Incroyable !"; "OK Google stop" -> he talked about the
# tripod): not for Rocky.
_OTHER_ASSISTANT = re.compile(r"^\W*(?:(?:ok|okay|hey|he|eh|dis)\W+(?:google|gogol|siri)|alexa)\b", re.I)


def for_other_assistant(text):
    """"OK Google...", "Hey Siri...", "Alexa..." at the start of the sentence?"""
    return bool(_OTHER_ASSISTANT.search(text))


def _plain(word):
    s = unicodedata.normalize("NFD", word.lower())
    return "".join(c for c in s if c.isalpha())


def is_name(word, name=WAKE_NAME):
    w = _plain(word)
    if not w or w in _NOT_THE_NAME:
        return False
    if w == name or (name == WAKE_NAME and w in _VARIANTS):
        return True
    return difflib.SequenceMatcher(None, w, name).ratio() >= 0.8


def split_wake(text, name=WAKE_NAME):
    """(called, rest): called is True if the name is said at the start or
    the end of the sentence; rest is the sentence without the name."""
    words = list(re.finditer(r"[^\W\d_]+(?:'[^\W\d_]+)?", text))
    spots = list(range(min(_HEAD_WORDS, len(words)))) + list(range(max(0, len(words) - _TAIL_WORDS), len(words)))
    for i in dict.fromkeys(spots):
        start = end = None
        if is_name(words[i].group(), name):
            start, end = words[i].start(), words[i].end()
        elif name == WAKE_NAME and i + 1 < len(words) and \
                _plain(words[i].group() + words[i + 1].group()) in _SPLIT_VARIANTS:
            start, end = words[i].start(), words[i + 1].end()
        if start is not None:
            rest = text[:start] + " " + text[end:]
            rest = re.sub(r"\s+", " ", rest)
            rest = re.sub(r"\s+([,.!?;:])", r"\1", rest)
            rest = re.sub(r"^[\s,.!?;:\-]+", "", rest).strip()
            rest = re.sub(r"[,;:]+\s*([.!?]*)$", r"\1", rest)
            return True, rest
    return False, text.strip()


class Session:
    """always=True: never in standby (Rocky answers everything)."""

    def __init__(self, timeout=30.0, always=False, clock=time.time):
        self.timeout = timeout
        self.always = always
        self.clock = clock
        self.open_until = 0.0
        self._announced_end = True

    def is_open(self):
        return self.always or self.clock() < self.open_until

    def start(self):
        self.open_until = self.clock() + self.timeout
        self._announced_end = False

    touch = start  # each exchange resets the timer

    def extend(self, seconds):
        """Answer window after Rocky spoke on his own: never shortens a
        session already open."""
        until = self.clock() + seconds
        if until > self.open_until:
            self.open_until = until
            self._announced_end = False

    def ended(self):
        """True only once, right after expiry (to display it)."""
        if self.always or self._announced_end or self.clock() < self.open_until:
            return False
        self._announced_end = True
        return True
