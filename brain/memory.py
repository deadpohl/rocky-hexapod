# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
memory.py -- What Rocky remembers from one session to the next (your name,
the cat, objects it has been shown...).

The LLM adds a memory with a silent [remember: short fact] command; memories
are put back into its system prompt on the next startup. File:
memory/rocky_memory.json (never versioned, personal).

rocky_voice.py --forget: starts from scratch (the old file is set aside,
renamed with the date, not erased). Useful for filming a first encounter,
for example with the cat.
"""
import difflib
import json
import os
import re
import time

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
MEMORY_PATH = os.path.join(SCRIPT_DIR, "memory", "rocky_memory.json")
MAX_FACTS = 40   # the oldest drop out of the prompt (not the file) beyond this

# Tightened (the prompt was too close to the 4096 token limit), and added
# "nothing that is only true right now": the LLM had remembered things like
# "another human is in the room" or "the user changes appearance" (the user
# was misrecognized).
INSTRUCTIONS = """MEMORY
- To remember something for another day (a name, a pet, a person, what your friend likes, an object or place seen for the first time), add a silent [remember: short fact], e.g. [remember: Friend has a black cat named Pixel]. It does not count in the one-command limit. Never remember what is only true right now (who is in the room, what someone holds or wears).
- People: remember their name as soon as you hear it, and what does not change (hair, size, glasses).
- New things excite you; things in your memories are familiar, like old acquaintances. Never read your memories aloud as a list.
- A memory "Rocky calls X ..." is your own name for X: when X comes back, call it by that name again."""


# Facts that are only true right now, remembered despite the instruction above
# ("New human is here", "A new woman is here", "The user is near the white
# cabinet"): rejected by code. "New human" alone too, but not with a name
# ("New human named Alice" stays a real memory).
_NOW_RE = re.compile(r"\b(is here|is there|est là|est ici|in the room|dans la pièce|is near|est près|is next to|"
                     r"à côté d|right now|maintenant|en ce moment|today|aujourd'hui|is sitting|est assis|"
                     r"is standing|est debout|is holding|tient)\b", re.IGNORECASE)
_NEWCOMER_RE = re.compile(r"\b(new human|new person|nouvel humain|nouvelle humaine|nouvelle personne|"
                          r"nouvelle créature|new creature)\b", re.IGNORECASE)
_NAMED_RE = re.compile(r"\b(named|called|name is|nommée?|s'appelle|prénom)\b", re.IGNORECASE)


def only_now(fact):
    """Is the memory only true for this moment (who's here, where, what they're doing)?"""
    return bool(_NOW_RE.search(fact)) or (bool(_NEWCOMER_RE.search(fact)) and not _NAMED_RE.search(fact))


class RockyMemory:
    def __init__(self, path=MEMORY_PATH, clock=time.time):
        self.path = path
        self.clock = clock
        self.facts = []
        try:
            with open(path, encoding="utf-8") as f:
                self.facts = json.load(f)["facts"]
        except (OSError, ValueError, KeyError):
            pass

    def add(self, fact, asked=False):
        """Add a memory; False if empty or already known (roughly the same
        meaning). asked: you asked for it word for word (see understand.py),
        only the exact same fact is refused."""
        fact = " ".join(fact.split()).strip(" .")
        if len(fact) < 3 or (not asked and only_now(fact)):
            return False
        low = fact.lower()
        for f in self.facts:
            if difflib.SequenceMatcher(None, low, f["fact"].lower()).ratio() >= (1.0 if asked else 0.85):
                return False
        self.facts.append({"fact": fact, "date": time.strftime("%Y-%m-%d", time.localtime(self.clock()))})
        self._save()
        return True

    def remove(self, which):
        """Drops the facts for which which(fact) is true (a corrected name)."""
        self.facts = [f for f in self.facts if not which(f["fact"])]

    def _save(self):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"facts": self.facts}, f, ensure_ascii=False, indent=1)
        os.replace(tmp, self.path)

    def forget(self, keep=None):
        """Start from scratch; the old file is kept aside, dated. keep(fact):
        memories kept anyway (the user's name, see rocky_voice.fresh_start)."""
        kept = [f for f in self.facts if keep(f["fact"])] if keep else []
        # Nothing but what is kept: no copy otherwise (40 identical copies piled
        # up in one afternoon of takes)
        if os.path.exists(self.path) and len(kept) < len(self.facts):
            stamp = time.strftime("%Y%m%d-%H%M%S", time.localtime(self.clock()))
            os.replace(self.path, self.path.replace(".json", f".{stamp}.bak.json"))
        self.facts = kept
        if kept:
            self._save()

    def prompt_section(self):
        section = INSTRUCTIONS
        if self.facts:
            # Grouped by day: the date only once (~8 fewer tokens per memory)
            days = {}
            for f in self.facts[-MAX_FACTS:]:
                days.setdefault(f["date"], []).append(f["fact"])
            lines = "\n".join(f"{day}: " + "; ".join(facts) for day, facts in sorted(days.items()))
            section += "\n\nYOUR MEMORIES (from earlier days with your friend)\n" + lines
        else:
            section += "\n\nYOUR MEMORIES: none yet. Everything around you is new."
        return section
