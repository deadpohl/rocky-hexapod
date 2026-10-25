# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
rocky_moves.py -- Rocky's behaviors that make it move: exploring the room,
coming to you, following you.

Pure logic (no I/O, tested without a robot, see tests/test_rocky_brain.py):
at each step, rocky_voice.py asks the LLM step_prompt() with the camera
image, then passes the tags of its reply ([path: clear], [friend: left]...)
to decide(), which returns the movements to make (run by rocky_body.py).

The LLM acts as the obstacle and person detector; the safety net is you
with the gamepad STOP button (A, see autonomy.py on the robot), plus the
robot's own safeguards (limited speed, walking in short bursts).

Movements: ("walk", seconds), ("turn", (direction, seconds)),
("tilt", 0..1 = nose up), ("wait", seconds).

Turn durations: ~38 deg per second at Rocky's speed (measured: 0.6 s =
20.8 deg, 1.3 s = ~47 deg); rocky_voice --turn-seconds defaults to 1.2
(~44 deg), so a full turn in 8 steps for LookAround.
"""
import random
import re
import time

# Without this, the LLM repeats the conversation tag it saw in its system
# prompt ([move: come]) instead of answering (measured).
_NOT_A_TURN = ("This is a piloting question, not a conversation turn: never use move, look, point or emote "
               "commands here, only the tag asked for (and remember, if something is truly new). ")

EXPLORE_PROMPT = (
    "(You are exploring the room on your own. The attached image is what your camera sees, straight ahead. "
    + _NOT_A_TURN +
    "Start your reply with [path: clear] if the floor straight ahead is free for about one meter, or "
    "[path: blocked] if anything is in the way (wall, furniture, object, feet, step). When unsure, blocked. "
    "But if a person shows you an open palm (the stop sign with the hand), reply [path: stop] instead. "
    "Then, only if you see something new and interesting, add one short sentence about it, in character. "
    "Most of the time, add nothing after the tag.)")
EXPLORE_DONE_PROMPT = ("(You explored the room for a while and you stop now. The attached image is what your "
                       "camera sees. Say one short sentence about your exploration, in character.)")
EXPLORE_STUCK_PROMPT = ("(You tried to explore, but every direction around you is blocked. Say so in one short "
                        "sentence, in character.)")

# Come / follow me: it does not speak during these steps, so its personality
# is not needed. With Rocky's prompt (and its movement instructions), the LLM
# often answered "[move: come]" instead of "[friend: ...]" -> no position ->
# it turned to search. With this neutral prompt: 14/14 correct answers on the
# images of a real session, the same from one run to the next.
VISION_SYSTEM = ("You are the vision module of a small six-legged robot. You only answer piloting questions about "
                 "the camera image, with exactly the tag asked for and nothing else. The camera is low, near the "
                 "floor: people often appear as legs and feet.")
_WHERE_IS_FRIEND = (
    "Where is the person (the robot owner) in this image? Reply with exactly one tag and nothing else: "
    "[friend: left], [friend: center] or [friend: right] for where the person is (use their legs if that is all "
    "you see); [friend: close] ONLY if their feet or legs are so near that they fill most of the image with "
    "almost no floor in front of them; [friend: none] if nobody is visible; [friend: stop] if the person shows "
    "an open palm (stop sign).")
# Your finger points to one side: a separate question to the neutral vision
# module, asked only when you ask it to look ("look around", "look over
# there"). In Rocky's reply, the LLM noticed the gesture but never sent the
# tag (0/16); here, 27/27 correct on photos (left, right, mirror, no finger).
FINGER_PROMPT = ("Is a person in this image pointing with a finger or an arm toward one side? Reply with exactly "
                 "one tag and nothing else: [finger: left] if it points toward the left side of the image, "
                 "[finger: right] if toward the right side of the image, [finger: none] if nobody points to a side.")
# Phrases where your finger says WHERE to look ("look around" is already a behavior).
LOOK_THERE_PHRASES = ("par là", "par la", "là-bas", "la-bas", "regarde là", "regarde la-bas", "de ce côté",
                      "de ce cote", "over there", "that way", "look there")


def finger_side(tags):
    side = tags.get("finger")
    return side if side in ("left", "right") else None


# Hand wave: in Rocky's prompt, 0 out of 4 recognized (chat_check coucou). A
# separate question to the vision module, like the finger, asked after its
# reply when you greet it (see GREETING_WORDS).
WAVE_PROMPT = ("Look at the hands of the people in this image. Is someone waving a hand in greeting (a raised open "
               "hand, as when saying hello or goodbye)? A thumbs up, a pointing finger or a hand holding something "
               "is not a wave. Reply with exactly one tag and nothing else: [wave: yes] or [wave: no]")
GREETING_WORDS = ("coucou", "salut", "bonjour", "bonsoir", "hello", "hi rocky", "hey")


def wants_wave_check(text):
    t = (text or "").lower()
    return any(w in t for w in GREETING_WORDS)


def parse_wave(text):
    return "[wave: yes]" in (text or "").lower().replace("  ", " ")


# Subject of a spontaneous comment: the phone tripod, in full view for
# filming, was commented on 5 times in 10 min with other words ("tripod",
# "metal stand", "metal structure") despite the IDLE_PROMPT instruction (and
# drop_stale does not see synonyms). A separate question on the image, with
# the explicit list of what it already talked about.
SUBJECT_PROMPT = ("This is what a small robot's camera sees. Pick the one most interesting thing in view for a "
                  "curious alien engineer to comment on: a living creature first, else an unusual object or a "
                  "mechanism. Never pick the robot's own black legs at the image edges. Walls, doors, door frames, "
                  "floors, cabinets, plain furniture and clothes are never worth a comment. Already talked about, "
                  "never pick them again, nor the same thing under another name (a stand, mount or pole holding "
                  "the same phone or microphone is the same thing): {done}. Reply with only a short English noun "
                  "phrase (2 to 4 words), or exactly NONE if nothing else in view is worth a comment.")


def subject_prompt(done):
    return SUBJECT_PROMPT.format(done="; ".join(done) if done else "nothing yet")


# [move: wait] (see rocky_voice.start_wait): the LLM understands the request
# whatever your words, but also used it on "attends... tu vois le chat ?"
# (4/4) or "tu as vu la porte ?": a question or "regarde" is not a request to
# wait, unless it has one of these words.
_WAIT_WORDS = ("attendre", "patiente", "reviens", "bouge pas", "bouge plus", "reste", "chut",
               "tais-toi", "tais toi", "silence", "telephone", "téléphone", "wait for", "be right back", "brb",
               "stay", "be quiet", "hold on", "one moment", "un moment", "un instant")
# "Rappelle-moi dans dix minutes..." (remind me in ten minutes): a timer, not a wait (bench: 1/3)
_NOT_WAIT_WORDS = ("rappelle", "rappel", "remind", "minuteur", "timer")


def wait_plausible(text):
    """Can your sentence be a request to wait? (a safeguard on the LLM's
    [move: wait], not the decision itself)."""
    t = re.sub(r"\s*\([^)]*\)", "", text or "").strip().lower()
    if not t or any(w in t for w in _NOT_WAIT_WORDS):
        return False   # spontaneous line (it does not decide to wait on its own), or a timer
    if any(w in t for w in _WAIT_WORDS):
        return True
    return not t.endswith("?") and "regarde" not in t and "look" not in t


_SUBJECT_FILLER = {"a", "an", "the", "some", "with", "of", "and", "on", "in", "holding", "small", "big", "large",
                   "tall", "little"}


def already_talked(thing, done):
    """Subject already in the list, ignoring filler words (the model gave "a
    man holding a device" 5 times despite the list): all its words are in a
    subject already said, or the other way round."""
    words = set(re.findall(r"[a-z]+", (thing or "").lower())) - _SUBJECT_FILLER
    for d in done:
        old = set(re.findall(r"[a-z]+", d.lower())) - _SUBJECT_FILLER
        if words and old and (words <= old or old <= words):
            return True
    return False


def parse_subject(text):
    """The chosen subject ("the blue lamp"), or None (NONE, empty, too long)."""
    t = re.sub(r"[\[\]\"'*.]", "", (text or "").strip().splitlines()[0] if (text or "").strip() else "").strip()
    if not t or t.upper().startswith("NONE") or len(t.split()) > 6:
        return None
    return t.lower()


# Where is the thing it points at ([point: the red box]): a "box_2d" box,
# gemma's detection output (6 photos from the robot: 1 to 10 px off on 640,
# under 2 deg of aim; with percentages: one gross error out of 6). A separate
# question to the vision module, like FINGER_PROMPT.
# The robot's black legs enter the image at the edges: they were taken for
# "the red box" during a search (purple reflections).
# "Only if it really is": otherwise it returned the closest thing of the same
# color (a grey water bottle for "the grey basket"). Offline, 9 real cases:
# 7 correct instead of 6 (it misses a box cut by the edge, seen at the next
# step).
LOCATE_PROMPT = ("Detect {thing}. Only if it really is {thing}: another object of the same color or shape does not "
                 "count. The black robot legs at the left and right edges of the image are part of the robot "
                 "itself: never answer with them.{not_worn} Answer only with its bounding box as [ymin, xmin, ymax, "
                 "xmax], coordinates normalized to 0-1000. If it is not in the image, answer exactly: NONE")
# A thing (not a person): what people wear and their body do not count ("the
# black shoe" was your feet in socks 3 times out of 3, it never turned to
# search for it). Bench of 8 images: 3/8 -> 7/8 (the only miss: a basket cut
# by the edge, it then turns to see it).
NOT_WORN = (" A shoe, sock or piece of clothing worn by a person, and any part of a person (feet, hands, knees), "
            "never count: only {thing} on its own.")
_PERSON_WORDS = ("human", "person", "people", "man", "woman", "child", "kid", "girl", "boy", "baby", "friend",
                 "face", "humain", "personne", "enfant", "fille", "garçon", "ami")


def is_person(thing):
    """A person ("the small human", "Alice") rather than a thing."""
    words = (thing or "").replace("'", " ").split()
    return any(w.lower().strip(".,") in _PERSON_WORDS for w in words) or any(w[:1].isupper() for w in words)


def locate_prompt(thing):
    return LOCATE_PROMPT.format(thing=thing, not_worn="" if is_person(thing) else NOT_WORN.format(thing=thing))


def parse_box_full(text):
    """First [ymin, xmin, ymax, xmax] box (0-1000) of the reply ->
    (x0, y0, x1, y1) between 0 and 1, or None (NONE, missing or inconsistent)."""
    import re
    nums = [float(n) for n in re.findall(r"-?\d+(?:\.\d+)?", text or "")]
    if len(nums) < 4:
        return None
    y0, x0, y1, x1 = nums[:4]
    if not (0 <= x0 < x1 <= 1000 and 0 <= y0 < y1 <= 1000):
        return None
    return x0 / 1000.0, y0 / 1000.0, x1 / 1000.0, y1 / 1000.0


def parse_box(text):
    """Center (x, y) between 0 and 1 of the first box of the reply, or None."""
    box = parse_box_full(text)
    return ((box[0] + box[2]) / 2, (box[1] + box[3]) / 2) if box else None


# A thing you showed it ("c'est ma gourde", see objects.py): its photo helps
# find it again. Offline (12 real cases, water bottle / grey basket): 9
# correct without the photo; with it, the camera image must come FIRST
# (otherwise it returns the box of the thing in the photo, centered), and
# each candidate is compared to the photo (SAME_PROMPT): 11 out of 12.
LOCATE_REF_PROMPT = ("The first image is what your camera sees now. The second image is a close-up photo of {thing}, "
                     "as your friend showed it to you. Detect this same object in the FIRST image. Only if it really "
                     "is that object: another object of the same color or shape does not count. The black robot legs "
                     "at the left and right edges of the first image are part of the robot itself. Answer only with "
                     "its bounding box in the FIRST image as [ymin, xmin, ymax, xmax], coordinates normalized to "
                     "0-1000. If it is not in the first image, answer exactly: NONE")
SAME_PROMPT = ("Two photos. The first is an object seen by your camera now, the second is {thing}, as your friend "
               "showed it to you. Is it the same object (same kind, color and shape, maybe seen from another side)? "
               "Answer YES or NO.")

# "C'est ma gourde" ("this is my water bottle"): what you show it, to keep its photo.
TEACH_PHRASES = ("c'est ma ", "c'est mon ", "c'est mes ", "ça c'est", "ca c'est", "voici ma ", "voici mon ",
                 "voilà ma ", "voilà mon ", "je te présente ma ", "je te présente mon ", "this is my ", "that's my ",
                 "here is my ")


# Eye expression from what it says ("rocky" skin): its vocabulary is limited
# enough for its words to be enough, with no extra tag in the prompt. In
# order: the first match wins.
EXPRESSION_WORDS = (
    ("puzzled", ("comprends pas", "comprend pas", "pas compris", "étrange", "etrange", "répète", "repete",
                 "understand", "strange word", "say again")),
    ("sad", ("triste", "mauvais", "dommage", "pas trouvé", "pas trouve", "perdu", "sad", "bad", "lost")),
    ("amazed", ("incroyable", "amaze", "fascinant", "fascinating", "wow")),
    ("curious", ("question",)),
    ("happy", ("bien bien", "bon bon", "good good", "content","bravo", "merci", "super", "happy", "nice", "thank")),
)


def expression_from_line(text):
    """Eye expression for this line, or None."""
    t = (text or "").lower()
    for name, words in EXPRESSION_WORDS:
        if any(w in t for w in words):
            return name
    return None


def wants_teach(text):
    return any(p in text.lower() for p in TEACH_PHRASES)


# You show it something: it leans its torso forward to examine it.
INSPECT_PHRASES = ("regarde ça", "regarde ca", "regarde ce ", "regarde cette", "regarde cet ", "regarde mon ",
                   "regarde ma ", "regarde mes ", "regarde ce que", "tu vois ça", "tu vois ca", "c'est quoi ça",
                   "c'est quoi ca", "qu'est-ce que c'est", "look at this", "look at that", "look at my",
                   "what is this")


def wants_inspect(text):
    t = (text or "").lower()
    return wants_teach(t) or any(p in t for p in INSPECT_PHRASES)


# What you feel from your words, while you speak: its eyes react before its
# reply. Order = priority; "pas genial" (not great) is not happy.
FEELING_WORDS = (
    ("sad", ("triste", "malheureusement", "dommage", "pas de chance", "c'est nul", "j'ai perdu", "cassé",
             "malade", "unfortunately", "sad")),
    ("amazed", ("incroyable", "waouh", "wouah", "ouah", "wow", "dingue", "impressionnant", "amazing")),
    ("puzzled", ("bizarre", "étrange", "etrange", "je comprends pas", "je comprends rien", "weird", "strange")),
    ("happy", ("génial", "genial", "super", "trop bien", "trop cool", "j'adore", "content", "heureux",
               "heureuse", "bravo", "magnifique", "great", "awesome", "love it")),
)
_NEGATIONS = ("pas ", "pas très ", "pas trop ", "not ", "plus ")


def feeling_from_words(text):
    """Eye expression from your words, or None."""
    t = (text or "").lower()
    for name, words in FEELING_WORDS:
        for w in words:
            i = t.find(w)
            if i >= 0 and not any(t[:i].endswith(n) for n in _NEGATIONS):
                return name
    return None


# Laughter as Whisper writes it: "Ha ha ha", "Hahaha", "(Rires)", "mdr"...
_LAUGH_RE = re.compile(r"\b(?:ha[ ,-]*){2,}|\b(?:hi[ ,-]*){3,}|\bmdr\b|\blol\b|[(\[*]\s*(?:rires?|laugh\w*)\s*[)\]*]"
                       r"|\brires\b|\blaughs?\b|\blaughter\b")


def is_laugh(text):
    return bool(_LAUGH_RE.search((text or "").lower()))


OBJECT_NAME_PROMPT = ("Your friend just said: \"{text}\" while showing something to the robot camera. If they show "
                      "or name an object or an animal, reply with exactly one tag: [object: its name in a few English "
                      "words, with its color if useful, for example the grey water bottle]. If it is a person, or "
                      "you cannot tell, reply exactly: [object: none]")


def parse_object(text):
    import re
    m = re.search(r"\[object:\s*([^\]]+)\]", text or "", re.IGNORECASE)
    name = m.group(1).strip().strip("\"'.") if m else ""
    return name if name and name.lower() not in ("none", "nothing", "unknown") else None


# You ask it to point: the gesture frequency limits do not apply (otherwise
# it did not point when asked).
POINT_ASK_PHRASES = ("montre-moi", "montre moi", "montre-le", "montre-la", "montre-les", "montre le", "montre la",
                     "le montrer", "la montrer", "les montrer", "me montrer",   # "tu peux le montrer ?"
                     "désigne", "designe", "pointe", "avec ta patte", "avec ta pâte", "avec ta jambe",
                     "show me", "point at", "point to", "with your leg")


def wants_point(text):
    return any(p in text.lower() for p in POINT_ASK_PHRASES)


# You ask what you are doing or how you look: it raises its nose to see all
# of you before looking (standing on one foot, seen with the nose level, it
# said you were sitting; see rocky_voice and gaze.py).
WHOLE_VIEW_PHRASES = ("qu'est-ce que je fais", "que je fais", "ce que je fais", "tu me vois",
                      "comment je suis", "je suis comment", "comment tu me trouves", "regarde-moi bien",
                      "regarde moi bien", "je suis debout", "je suis assis", "je suis assise", "ma position",
                      "what am i doing", "can you see me", "how do i look", "look at me carefully")


def wants_whole_view(text):
    return any(p in text.lower() for p in WHOLE_VIEW_PHRASES)


# You ask it to point: the thing is located from YOUR words, BEFORE its
# reply, so the leg moves before the voice (otherwise it described the thing
# and the gesture came at the end, which looked unnatural).
# "Show <your name> with your leg" gave NONE: it did not know that name was
# the person speaking. {friend}: your first name.
LOCATE_ASK_PROMPT = ("Your friend{friend} just said: \"{text}\". Detect the thing your friend wants you to point at "
                     "(what they show, hold or name; if they name themselves or say \"me\" or \"moi\", it is the "
                     "person in the image). The black robot legs at the edges of the image are part of the robot "
                     "itself. Answer only with its bounding box as [ymin, xmin, ymax, xmax], coordinates normalized "
                     "to 0-1000. If you cannot tell, answer exactly: NONE")


def wants_finger(text, move_kind):
    """Should it look for your pointing finger on the image?"""
    return move_kind == "look_around" or any(p in text.lower() for p in LOOK_THERE_PHRASES)


# Hand sign (open palm): the behavior stops, and it says so.
STOP_SIGN_PROMPT = ("(Your friend just showed you the stop sign with their open hand, so you stopped moving. "
                    "React in one short sentence, in character.)")
COME_PROMPT = _WHERE_IS_FRIEND
FOLLOW_PROMPT = _WHERE_IS_FRIEND
FOLLOW_LOST_PROMPT = ("(You were following your friend, but you lost them and could not find them again. Say so in "
                      "one short sentence, in character.)")
FOLLOW_DONE_PROMPT = ("(You followed your friend for a long time and you stop now, a little tired. Say so in one "
                      "short sentence, in character.)")
ARRIVED_PROMPT = ("(You walked to your friend and you are now right in front of them. The attached image is what "
                  "your camera sees. Say one short happy sentence, in character.)")
LOST_PROMPT = ("(Your friend asked you to come, but you turned all around and could not find them. Say so in one "
               "short sentence, in character.)")
TOO_FAR_PROMPT = ("(Your friend asked you to come. You walked a long way toward them but did not reach them yet, "
                  "so you stop. Say so in one short sentence, in character.)")

LOOK_AROUND_PROMPT = (
    "(You are turning slowly on the spot to look around the room. The attached image is what your camera "
    "sees now. No commands in square brackets at all in this reply.{said} "
    "If you see something interesting that you have not talked about yet, say one short sentence about it, "
    "in character. Otherwise reply with exactly one word: SILENT)")
# Same view another day, and something changed (see room.py): it gets both
# images. Without the location of the change, it answered SILENT almost
# every time (11/12 in tests, even for a cat pasted into the scene).
ROOM_CHANGE_PROMPT = (
    "(You are turning slowly on the spot to look around the room. There are TWO images: the FIRST one is this "
    "same part of the room {when}, the SECOND one is what your camera sees now. Your sensors detected a change "
    "in the {where} of the image. Compare the two images there: something appeared, disappeared or moved. React "
    "to it in one or two short sentences, in character, like an engineer who notices (\"New box! Yesterday, no "
    "box.\"). No commands in square brackets at all. Only if you truly see no difference, reply with exactly one "
    "word: SILENT)")


def when_text(age_s):
    days = int(age_s // 86400)
    if days >= 2:
        return f"{days} days ago"
    return "yesterday" if days == 1 else "earlier today"


LOOK_AROUND_DONE_PROMPT = ("(You just finished looking all around the room. The attached image is what your "
                           "camera sees. Say one short sentence about what you saw, in character.)")

# Fallback if the LLM did not send [move: ...]: phrases precise enough not to
# start on a "tu viens d'ou ?". "stop" is only used if Rocky is moving.
MOVE_PHRASES = {
    # Hide and seek: before "search" ("cherche-moi, on joue a cache-cache")
    "hide_seek": ("cache-cache", "cache cache", "cache-cash", "hide and seek", "hide-and-seek"),
    # Go to a thing: it searches for it, then walks to it (see GoTo). Before
    # "come": "approche-toi de la gourde" is not "approche-toi".
    "go_to": ("va vers ", "va jusqu'à", "va jusqu'au", "va jusqu'a", "approche-toi de", "approche toi de",
              "approche-toi du", "approche toi du", "rapproche-toi de", "rapproche-toi du", "va voir la ",
              "va voir le ", "va voir les ", "va voir ma ", "va voir mon ", "go to the", "walk to the",
              "go to my", "walk to my"),
    # Find a thing: it turns, and when it sees it, stops, points at it and
    # says it found it. Before "regarde autour": "regarde autour de toi pour
    # la trouver" is a search.
    # Not "cherche" alone ("qu'est-ce que tu cherches ?"). "Va chercher ma
    # gourde" is sometimes transcribed "Je vais chercher ma bouteille d'eau":
    # "chercher ma..." counts too.
    "search": ("cherche-la", "cherche-le", "cherche-les", "cherche la ", "cherche le ", "cherche les ",
               "cherche mon ", "cherche ma ", "cherche mes ", "cherche un", "cherche une ", "cherche-moi",
               "cherche-toi ", "cherche toi la ", "cherche toi le ",   # "cherche-toi la manette"
               "chercher la ", "chercher le ", "chercher les ", "chercher mon ", "chercher ma ", "chercher mes ",
               "chercher un", "trouve-la", "trouve-le", "trouve-les", "trouve la ",
               "trouve le ", "trouve les ",
               # "je veux que tu trouves le panier gris"
               "trouves le ", "trouves la ", "trouves les ", "trouves mon ", "trouves ma ", "trouver le ",
               "trouver la ", "trouver les ", "trouver mon ", "trouver ma ", "trouver mes ",
               "trouve-moi", "trouve moi", "pour la trouver", "pour le trouver", "pour les trouver",
               "tu peux trouver", "tu arrives à trouver", "tu arrives a trouver", "où est la ", "où est le ",
               "où est mon ", "où est ma ", "où sont ", "find the", "find my", "find it", "look for",
               "search for", "where is the", "where is my"),
    "follow": ("suis-moi", "suis moi", "follow me"),
    "look_around": ("regarde autour", "regarde tout autour", "jette un oeil autour", "jette un œil autour",
                    "look around"),
    "come": ("viens me voir", "viens ici", "viens vers moi", "viens là", "viens la", "approche",
             "come here", "come to me", "come see me"),
    "explore": ("explore", "va te promener", "promène-toi", "promene-toi", "balade-toi", "fais un tour",
                "walk around"),
    "stop": ("arrête", "arrete", "stop", "reste là", "reste la", "ne bouge plus", "stay"),
    # Small one-off movements: not a behavior, just a ~30 deg turn or two
    # steps (see SMALL_MOVES).
    # "Regarde-moi" (look at me): looks for a face and centers on it (see LookAtMe)
    "look_at_me": ("regarde-moi", "regarde moi", "tourne-toi vers moi", "tourne toi vers moi", "look at me"),
    # "Regarde un peu a gauche": it used to describe without moving.
    "turn_left": ("tourne à gauche", "tourne a gauche", "tourne-toi à gauche", "tourne toi à gauche",
                  "tourne un peu à gauche", "tourne un peu a gauche", "regarde à gauche", "regarde a gauche",
                  "regarde un peu à gauche", "regarde un peu a gauche", "regarde sur ta gauche", "turn left",
                  "regardes à gauche", "regardes a gauche",   # "il faut que tu regardes a gauche"
                  "look left", "look to the left",
                  # "have a look on your left please": nothing moved
                  "on your left", "to your left", "à ta gauche", "a ta gauche"),
    "turn_right": ("tourne à droite", "tourne a droite", "tourne-toi à droite", "tourne toi à droite",
                   "tourne un peu à droite", "tourne un peu a droite", "regarde à droite", "regarde a droite",
                   "regarde un peu à droite", "regarde un peu a droite", "regarde sur ta droite", "turn right",
                   "regardes à droite", "regardes a droite", "look right", "look to the right",
                   "on your right", "to your right", "à ta droite", "a ta droite"),
    "step_forward": ("avance un peu", "avance un pas", "avance de deux pas", "avance encore", "fais deux pas",
                     "fais un pas", "step forward", "move forward"),
    "step_back": ("recule", "step back", "move back", "back up"),
}
# Small movements: (body action, value). ~38 deg/s when turning (calibrated):
# 0.8 s ~ 30 deg; tripod walk at 1.2 Hz: 1 s ~ 2 steps.
SMALL_TURN_S = 0.8
SMALL_WALK_S = 1.0
SMALL_MOVES = {"turn_left": ("turn", ("left", SMALL_TURN_S)), "turn_right": ("turn", ("right", SMALL_TURN_S)),
               "step_forward": ("walk", SMALL_WALK_S), "step_back": ("walk", -SMALL_WALK_S)}


# HUD texts (French, checked by tests/test_rocky_brain.py)
_SAY_TAG = {"clear": "voie libre", "blocked": "voie bloquee", "left": "ami a gauche", "center": "ami au centre",
            "right": "ami a droite", "close": "ami tout pres", "none": "ami introuvable", "stop": "signe STOP"}


def stop_sign(tags):
    """Open palm seen: [path: stop] or [friend: stop]."""
    return tags.get("path") == "stop" or tags.get("friend") == "stop"
_SAY_SIDE = {"left": "a gauche", "right": "a droite"}


def describe(tags, actions, obstacle=False):
    """Readable decision for the overlay of the "Rocky's view" video."""
    seen = [_SAY_TAG.get(tags.get(k), "") for k in ("path", "friend") if tags.get(k)]
    if obstacle:
        seen.append("obstacle ToF")
    did = []
    for kind, value in actions:
        if kind == "walk":
            did.append(f"avance {value:.0f}s")
        elif kind == "turn":
            did.append(f"tourne {_SAY_SIDE.get(value[0], value[0])}")
        elif kind == "tilt":
            did.append("nez leve" if value > 0 else "nez a plat")
        elif kind == "wait":
            did.append("attend")
    return f"{', '.join(seen) or '?'} -> {', '.join(did) or 'fin'}"


def side_in_words(text):
    """"... a droite" / "... a gauche" (right / left) in your words: "right", "left" or None."""
    t = (text or "").lower()
    right = any(w in t for w in ("droite", "right"))
    left = any(w in t for w in ("gauche", "left"))
    return "right" if right and not left else "left" if left and not right else None


_DANCE_RE = re.compile(r"(?<!\bla )(?<!\bta )(?<!\bune )(?<!\bma )(?<!\bcette )(?<!\bthe )(?<!\byour )"
                       r"\b(danse|dance)\b(?!r)|fais[- ](nous |moi )?une danse|fais ta danse")
_DANCE_STOP_RE = re.compile(r"(arr[êe]t|stop)\w*( de| to| la| ta| the)? (dans|danc)\w*|ne danse plus")


def wants_dance(text):
    """"Rocky, danse !": during music it only nods its head, and really
    dances when you tell it to. True (dance), False ("arrete de danser") or
    None. Not "tu aimes danser ?" nor "ta danse"."""
    t = (text or "").lower()
    if _DANCE_STOP_RE.search(t):
        return False
    return True if _DANCE_RE.search(t) else None


def move_from_words(text, moving):
    t = text.lower()
    for kind in ("stop", "hide_seek", "go_to", "search", "follow", "come", "look_around", "look_at_me", "explore", "turn_left",
                 "turn_right", "step_forward", "step_back"):
        if kind == "stop" and not moving:
            continue
        if any(p in t for p in MOVE_PHRASES[kind]):
            return kind
    return None


# Face width (px on 640, wide angle camera): ~50 px at 1 m, ~60 at 80 cm.
CLOSE_FACE_PX = 60   # arrived
NEAR_FACE_PX = 45    # near: shorter steps


class LookAtMe:
    """"Regarde-moi" (look at me): looks for a face (face detection, no LLM)
    turning in small steps, then centers on it (see rocky_voice.look_at_me_loop)."""
    name = "look_at_me"
    speaks = False
    SEARCH_TURN_S = 0.8   # ~30 deg per search step
    MAX_STEPS = 13        # a bit more than one full turn

    def __init__(self, direction="left"):
        self.dir = direction

    def finish(self):
        return []


class LookAround:
    """"Regarde autour de toi" (look around): turns in place in small steps,
    nose slightly up, and only speaks if it sees something new (it knows what
    it already said during this turn). One closing sentence at the end."""
    name = "look_around"
    speaks = True

    def __init__(self, turn_seconds=0.8, steps=8, tilt=0.3, direction="left"):
        self.turn_seconds = turn_seconds
        self.steps = steps
        self.tilt = tilt
        self.dir = direction
        self.step = 0
        self.said = []
        self.done = False
        self.end_prompt = None

    def start(self):
        return [("tilt", self.tilt)]

    def step_prompt(self):
        said = (" You ALREADY talked about these things during this look around, never mention them or the "
                f"same objects again: \"{' / '.join(self.said[-4:])}\"." if self.said else "")
        return LOOK_AROUND_PROMPT.format(said=said)

    def note_said(self, text):
        self.said.append(text)

    def decide(self, tags, obstacle=False):
        if stop_sign(tags):
            self.done, self.end_prompt = True, STOP_SIGN_PROMPT
            return []
        self.step += 1
        if self.step >= self.steps:
            self.done, self.end_prompt = True, LOOK_AROUND_DONE_PROMPT
            return []
        return [("turn", (self.dir, self.turn_seconds))]

    def finish(self):
        return [("tilt", 0.0)]


# Searching for a thing. What to look for, in English words for
# LOCATE_PROMPT, from your words and the last exchanges ("cherche-la").
SEARCH_TARGET_PROMPT = ("Recent conversation between a person and their robot:\n{convo}\nThe person now says: "
                        "\"{text}\"\nThe person asks the robot to find something (speech recognition sometimes "
                        "writes \"je vais chercher\" for \"va chercher\": it is still a request to the robot). "
                        "Things the person showed the robot before: {known}. If the person means one of them, use "
                        "exactly its name. When the person names the thing, that name decides (\"la manette\" = the "
                        "game controller), even if the conversation was about something else; the conversation "
                        "only tells what \"it\" or \"cherche-la\" means, or adds a color said before. What is it? "
                        "Reply with exactly "
                        "one tag and nothing else: [find: the thing, in a few English words with its color if "
                        "known, for example the red box] or [find: none] if you cannot tell.")
SEARCH_FOUND_PROMPT = ("(Your friend asked you to find {thing}. You turned around looking for it, and you just found "
                       "it: you stopped, and your front leg points at it right now. Say in one or two short "
                       "sentences, in character, that you found it, happy. No commands in square brackets.)")
SEARCH_PHOTO_PROMPT = ("(Your friend asked you to find {thing} and take a picture of it. You turned around, found it "
                       "and took the picture with your camera: it is saved. Say so in one or two short happy "
                       "sentences, in character. No commands in square brackets.)")
SEARCH_LOST_PROMPT = ("(Your friend asked you to find {thing}. You turned all around looking for it, but you did not "
                      "see it anywhere. Say so in one short sentence, in character, and ask your friend where it "
                      "is. No commands in square brackets.)")


SELF_SPOT = 0.1   # same spot in the image (fraction of width/height): a part of the robot


def parse_find(text):
    """[find: the red box] -> "the red box"; None if missing or "none"."""
    import re
    m = re.search(r"\[find:\s*([^\]]+)\]", text or "", re.IGNORECASE)
    thing = m.group(1).strip().strip("\"'.") if m else ""
    return thing if thing and thing.lower() not in ("none", "nothing", "unknown") else None


class Search:
    """"Cherche la boite rouge" (find the red box): turns in place in steps
    of about 45 deg; at each step the vision module looks for the thing on
    the image (LOCATE_PROMPT). Found: it stops (found = (x, y) on the image),
    turns toward it, and points at it only if it sees it again on a fresh
    image (otherwise unconfirmed(), it goes on; see rocky_voice.search_loop).
    A full turn without seeing it: it says so."""
    name = "search"
    speaks = False

    def __init__(self, thing, turn_seconds=1.2, steps=9, direction="left"):
        self.thing = thing
        self.turn_seconds = turn_seconds
        self.steps = steps
        self.dir = direction
        self.step = 0
        self.found = None
        self.self_spots = []   # spots of the image where it saw itself (see unconfirmed)
        self.done = False
        self.end_prompt = None
        self.lost_prompt = SEARCH_LOST_PROMPT   # not found after a full turn (curious GoTo: its own)

    def start(self):
        return [("tilt", 0.0)]   # searched things are often on the floor: nose level

    def decide(self, pos):
        """pos: (x, y) of the thing on the step's image, or None."""
        if pos and any(abs(pos[0] - x) < SELF_SPOT and abs(pos[1] - y) < SELF_SPOT for x, y in self.self_spots):
            pos = None   # at the spot of a part of itself, already unmasked
        if pos:
            self.found = pos
            self.done, self.end_prompt = True, SEARCH_FOUND_PROMPT.format(thing=self.thing)
            return []
        return self._next()

    def unconfirmed(self, stuck=False):
        """Seen on one image, not seen again after turning toward it: not
        found, the search goes on. stuck: seen again at the SAME spot of the
        image although it turned, so it is a part of itself (its leg taken for
        the red box): that spot is ignored afterward."""
        if stuck and self.found:
            self.self_spots.append(self.found)
        self.found, self.done, self.end_prompt = None, False, None
        return self._next()

    def _next(self):
        self.step += 1
        if self.step >= self.steps:
            self.done, self.end_prompt = True, self.lost_prompt.format(thing=self.thing)
            return []
        return [("turn", (self.dir, self.turn_seconds))]

    def finish(self):
        return []


# Going to a thing. Box of the thing on the image, nose level: the closer it
# gets, the lower the bottom of the box and the wider it is.
ARRIVE_BOTTOM = 0.92     # box bottom beyond this (fraction of height): arrived
ARRIVE_WIDTH = 0.35      # or box wider than this
NEAR_BOTTOM = 0.75       # near: shorter steps; leaving the image at the bottom = arrived
APPROACH_CENTER_DEG = 12.0   # further from the center: it turns toward it before walking
MAX_WALKS = 10
GOTO_ARRIVED_PROMPT = ("(Your friend asked you to go to {thing}. You walked to it and you are right next to it now. "
                       "Say in one or two short sentences, in character, that you arrived, happy. No commands in "
                       "square brackets.)")
GOTO_LOST_PROMPT = ("(Your friend asked you to go to {thing}. You walked toward it but you lost sight of it. Say so "
                    "in one short sentence, in character, and ask your friend where it is. No commands in square "
                    "brackets.)")


# Curiosity: during a look around it does on its own, a view that changed
# since another day (room.py) with a new object: it goes to see it. It must
# reliably stop: fewer steps than "va vers", at most once per
# CURIOUS_EVERY_S (rocky_voice).
CURIOUS_MAX_WALKS = 6
NEW_THING_PROMPT = ("Two photos of the same place in the room: the first from an earlier day, the second now. Is there "
                    "a new object in the second photo that was not in the first? Not a person, not an animal, not the "
                    "black robot legs at the edges. Reply with exactly one tag: [object: its name in a few English "
                    "words with its color, for example the red box], or [object: none] if nothing new, or if only "
                    "the light or the position of the camera changed.")
CURIOUS_ARRIVED_PROMPT = ("(While looking around on your own, you noticed {thing}, new in the room, and you walked to "
                          "it out of curiosity. You are right next to it now. React in one or two short sentences, in "
                          "character: what is this new thing? No commands in square brackets.)")
CURIOUS_LOST_PROMPT = ("(While looking around on your own, you noticed {thing}, new in the room, and you wanted to see "
                       "it up close, but you lost sight of it. Say so in one short sentence, in character. No commands "
                       "in square brackets.)")


class GoTo(Search):
    """"Va vers la gourde" (go to the water bottle): searches for it like
    Search (turns until it sees it), then walks to it, re-centering at each
    step (approach), until it is very close (low or wide box, or ToF
    obstacle), and points at it."""
    name = "go_to"

    def __init__(self, thing, turn_seconds=1.2, walk_seconds=1.0, steps=9, direction="left", hfov_deg=113.0,
                 max_walks=MAX_WALKS, curious=False):
        super().__init__(thing, turn_seconds, steps, direction)
        self.walk_seconds = walk_seconds
        self.hfov_deg = hfov_deg
        self.max_walks = max_walks
        # Curiosity (it goes on its own, see CURIOUS_*): what it says changes
        self.prompts = (CURIOUS_ARRIVED_PROMPT, CURIOUS_LOST_PROMPT) if curious else \
            (GOTO_ARRIVED_PROMPT, GOTO_LOST_PROMPT)
        if curious:
            self.lost_prompt = CURIOUS_LOST_PROMPT
        self.walks = 0
        self.lost = 0
        self.last_box = None
        self.arrived = False

    def approach(self, box, obstacle=False):
        """One step toward the thing. box: its box (x0, y0, x1, y1) on the
        fresh image, or None. Actions: ("turn_by", degrees) or ("walk", s);
        done when it arrived or lost it."""
        if obstacle:
            return self._end(True)
        if box is None:
            self.lost += 1
            if self.last_box and self.last_box[3] >= NEAR_BOTTOM:
                return self._end(True)   # left the image at the bottom: it is on it
            if self.lost >= 2:
                return self._end(False)
            return []   # one bad image: look again
        self.lost, self.last_box = 0, box
        x0, y0, x1, y1 = box
        if y1 >= ARRIVE_BOTTOM or x1 - x0 >= ARRIVE_WIDTH:
            return self._end(True)
        off = round(((x0 + x1) / 2 - 0.5) * self.hfov_deg, 1)
        if abs(off) > APPROACH_CENTER_DEG:
            return [("turn_by", off)]
        self.walks += 1
        if self.walks > self.max_walks:
            return self._end(False)
        return [("walk", self.walk_seconds / 2 if y1 >= NEAR_BOTTOM else self.walk_seconds)]

    def _end(self, arrived):
        self.arrived, self.done = arrived, True
        self.end_prompt = self.prompts[0 if arrived else 1].format(thing=self.thing)
        return []


class Explore:
    """Walks if the path is clear, turns otherwise; now and then turns anyway
    to look around."""
    name = "explore"
    speaks = True

    def __init__(self, walk_seconds=2.0, turn_seconds=0.8, max_steps=40, walks_before_look=3, rng=random):
        self.walk_seconds = walk_seconds
        self.turn_seconds = turn_seconds
        self.max_steps = max_steps
        self.walks_before_look = walks_before_look
        self.rng = rng
        self.dir = rng.choice(("left", "right"))
        self.steps = 0
        self.blocked = 0
        self.walks_in_row = 0
        self.done = False
        self.end_prompt = None
        # ~a full turn of blocked turns = stuck
        self.max_blocked = max(4, round(9 * 0.8 / max(turn_seconds, 0.1)))

    def start(self):
        return [("tilt", 0.0)]

    def step_prompt(self):
        return EXPLORE_PROMPT

    def decide(self, tags, obstacle=False):
        """obstacle: the robot's ToF sees something ahead (overrides the LLM)."""
        if stop_sign(tags):
            self.done, self.end_prompt = True, STOP_SIGN_PROMPT
            return []
        self.steps += 1
        if self.steps >= self.max_steps:
            self.done, self.end_prompt = True, EXPLORE_DONE_PROMPT
            return []
        if tags.get("path") == "clear" and not obstacle:
            self.blocked = 0
            if self.walks_in_row >= self.walks_before_look:
                self.walks_in_row = 0
                return [("turn", (self.rng.choice(("left", "right")), self.turn_seconds))]
            self.walks_in_row += 1
            return [("walk", self.walk_seconds)]
        self.walks_in_row = 0
        self.blocked += 1
        if self.blocked >= self.max_blocked:
            self.done, self.end_prompt = True, EXPLORE_STUCK_PROMPT
            return []
        return [("turn", (self.dir, self.turn_seconds))]

    def finish(self):
        return []


# Hide and seek: it counts to ten with its eyes closed, nose down (see
# rocky_voice.hide_seek_loop), then searches for you like a thing (Search):
# any part of you that sticks out.
HIDDEN_PERSON = ("a real person or any visible part of a real person (head, hair, hand, arm, leg or foot), maybe "
                 "partly hidden behind furniture or a door; not a photo, a poster or a toy")
HIDE_SEEK_FOUND_PROMPT = ("(You are playing hide and seek with your friend: you counted to ten, then searched. You just "
                          "found your friend hiding: you stopped, and your front leg points at them. Shout that you "
                          "found them, in one or two short playful sentences, in character. No commands in square "
                          "brackets.)")
HIDE_SEEK_LOST_PROMPT = ("(You are playing hide and seek with your friend: you counted to ten, then turned all around "
                         "but did not find them. Say you give up in one short sentence, in character, and ask your "
                         "friend to come out. No commands in square brackets.)")
HIDE_SEEK_COUNT = 10


class HideSeek(Search):
    name = "hide_seek"

    def __init__(self, turn_seconds=1.2, direction="left"):
        super().__init__(HIDDEN_PERSON, turn_seconds, direction=direction)
        self.lost_prompt = HIDE_SEEK_LOST_PROMPT

    def start(self):
        return [("tilt", 0.15)]   # a head sticking out from a couch: nose slightly up

    def decide(self, pos):
        actions = super().decide(pos)
        if self.found:
            self.end_prompt = HIDE_SEEK_FOUND_PROMPT
        return actions


# Timer: "[timer: 10 min, take the cake out]"; "[timer: cancel]".
_TIMER_RE = re.compile(r"(\d+(?:[.,]\d+)?)\s*(h|hours?|heures?|min|mins|minutes?|mn|s|sec|secs|seconds?|secondes?)\b"
                       r"\W*(.*)", re.IGNORECASE)
TIMER_MAX_S = 6 * 3600


def parse_timer(value):
    """"10 min, take the cake out" -> (600, "take the cake out"); "cancel" ->
    ("cancel", None); None if unreadable."""
    v = (value or "").strip()
    if v.lower().startswith(("cancel", "stop", "none", "annul")):
        return "cancel", None
    m = _TIMER_RE.search(v)
    if not m:
        return None
    n, unit = float(m.group(1).replace(",", ".")), m.group(2).lower()
    seconds = n * (3600 if unit.startswith("h") else 60 if unit.startswith("m") else 1)
    if not 1 <= seconds <= TIMER_MAX_S:
        return None
    return seconds, m.group(3).strip(" .,") or "the timer"


_CANCEL_WORDS = ("annule", "laisse tomber", "oublie", "plus besoin", "arrête le", "arrete le", "stoppe", "cancel",
                 "forget", "never mind", "stop the")


def wants_timer_cancel(text):
    """"Laisse tomber le rappel du gateau" (forget the cake reminder): the LLM
    sent [timer: cancel] only once out of 3 ([move: stop], [move: cancel]
    otherwise)."""
    t = (text or "").lower()
    return any(w in t for w in _CANCEL_WORDS) and any(w in t for w in _NOT_WAIT_WORDS)


# "Regarde Alice", "dis bonjour a Alice": the LLM sent [look_at: Alice] only
# once out of 3 ([look: right], and even "Move: look" said out loud). For a
# face it knows, your words are enough.
_LOOK_AT_VERBS = ("regarde", "tourne-toi vers", "tourne toi vers", "tourne-toi face", "dis bonjour à", "dis bonjour a",
                  "salue", "dis salut à", "dis salut a", "look at", "turn to", "say hello to", "say hi to", "greet")


def look_at_from_words(text, names):
    """The known first name (names) you ask it to look at or greet, or None."""
    t = (text or "").lower()
    if not any(v in t for v in _LOOK_AT_VERBS):
        return None
    return next((n for n in names if re.search(r"\b" + re.escape(n.lower()) + r"\b", t)), None)


def say_duration(seconds):
    """Readable duration for the LLM: "4 min 10 s"."""
    seconds = max(0, int(round(seconds)))
    h, rest = divmod(seconds, 3600)
    m, s = divmod(rest, 60)
    return " ".join(p for p in (f"{h} h" if h else "", f"{m} min" if m else "", f"{s} s" if s and not h else "") if p) \
        or "0 s"


# Time and date: given only when you talk about them (a note on every message
# would change the start of the conversation that llama.cpp keeps cached).
_TIME_WORDS = ("heure", "quel jour", "quelle date", "on est le", "aujourd'hui", "date", "minuit", "midi", "ce soir",
               "ce matin", "demain", "hier", "semaine", "mois", "année", "annee", "tard", "time", "what day", "today",
               "tomorrow", "yesterday", "tonight", "o'clock", "month", "year")


def wants_time(text):
    """Are you talking about the time or date (your words, without the notes in parentheses)?"""
    t = re.sub(r"\s*\([^)]*\)", "", text or "").lower()
    return any(re.search(r"\b" + re.escape(w) + r"\b", t) for w in _TIME_WORDS)


_DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
_MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
           "November", "December")


def now_words(t=None):
    """"Monday 12 October 2026, 17:42" (in English whatever the Windows language)."""
    lt = time.localtime(t)
    return f"{_DAYS[lt.tm_wday]} {lt.tm_mday} {_MONTHS[lt.tm_mon - 1]} {lt.tm_year}, {lt.tm_hour:02d}:{lt.tm_min:02d}"


# "Parle plus fort / moins vite" (louder / slower): [voice: louder] etc. (factor, bounds)
VOICE_STEPS = {"louder": ("gain", 1.4), "softer": ("gain", 1 / 1.4), "faster": ("speed", 1.12),
               "slower": ("speed", 1 / 1.12)}
VOICE_BOUNDS = {"gain": (0.35, 2.0), "speed": (0.8, 1.4)}
# The LLM repeated [voice: slower] on the next turn ("laisse tomber le
# rappel", bench 2/3): only if your sentence is about its voice.
_VOICE_WORDS = ("fort", "bas", "vite", "lent", "doucement", "entends", "volume", "voix", "parle", "articule", "crie",
                "chuchote", "loud", "soft", "quiet", "fast", "slow", "speak", "hear", "voice")


def _own_words(text):
    return re.sub(r"\s*\([^)]*\)", "", text or "").lower()


# It sometimes stacked the previous tags ("[voice: louder] [move:
# hide_and_seek] [timer: 10 min...]" on "on joue a cache-cache ?", bench):
# timer, photo and looking at someone only if your words mention them.
_TIMER_WORDS = ("rappel", "remind", "minuteur", "timer", "préviens", "previens", "alarme", "alarm")
_TIMER_DELAY_RE = re.compile(r"\b(dans|in)\b.*\b(min|minutes?|heures?|hours?|secondes?|seconds?|h)\b")
_PHOTO_WORDS = ("photo", "picture", "selfie", "cliché", "cliche", "image de moi")


def timer_plausible(text):
    t = _own_words(text)
    return any(w in t for w in _TIMER_WORDS) or bool(_TIMER_DELAY_RE.search(t))


def photo_plausible(text):
    t = _own_words(text)
    return any(w in t for w in _PHOTO_WORDS)


# Unambiguous photo request: taken even if the LLM forgets [photo: now]
# ("Take a photo please." was ignored twice, it described the room).
_PHOTO_ASK_RE = re.compile(r"\b(take|snap|prends|prend|fais|fait)\b.{0,12}\b(photo|picture|selfie|pic)\b"
                           r"|\bphoto (de moi|of me)\b|\bpicture of me\b", re.IGNORECASE)


def wants_photo(text):
    return bool(_PHOTO_ASK_RE.search(_own_words(text)))


def name_in_words(name, text):
    """Is the first name in your words? ([look_at: Alice] was made up on
    "regarde qui est la !", bench)"""
    return bool(name) and bool(re.search(r"\b" + re.escape(name.lower()) + r"\b", _own_words(text)))


def voice_plausible(text):
    t = re.sub(r"\s*\([^)]*\)", "", text or "").lower()
    return any(w in t for w in _VOICE_WORDS)


class ComeToMe:
    """Nose up, turns in place until it sees you, turns toward you and walks
    in bursts until it is very close."""
    name = "come"
    speaks = False
    system = VISION_SYSTEM   # see VISION_SYSTEM; the other behaviors keep Rocky

    def __init__(self, walk_seconds=2.0, turn_seconds=0.8, tilt=0.6, max_walks=15):
        self.walk_seconds = walk_seconds
        self.turn_seconds = turn_seconds
        self.tilt = tilt
        self.max_walks = max_walks
        self.max_search = max(4, round(12 * 0.8 / max(turn_seconds, 0.1)))
        self.dir = "left"
        self.search = 0
        self.walks = 0
        self.done = False
        self.end_prompt = None

    def start(self):
        return [("tilt", self.tilt)]

    def step_prompt(self):
        return COME_PROMPT

    def face_says(self, where, face_px):
        """Size of your face (width in px, face detection): with the wide
        angle lens, the LLM never said "close" and it walked into the chair
        legs. Face big enough -> arrived; it was already near and the face
        leaves the view while it sees you straight ahead -> too close to see
        it: arrived too. Returns (where, near)."""
        last, self.last_face_px = getattr(self, "last_face_px", None), face_px
        if face_px is not None and face_px >= CLOSE_FACE_PX:
            return "close", True
        if where == "center" and face_px is None and last is not None and last >= NEAR_FACE_PX:
            return "close", True
        return where, face_px is not None and face_px >= NEAR_FACE_PX

    def decide(self, tags, obstacle=False, face_px=None):
        """obstacle: the ToF sees something very close ahead; if it sees you
        straight ahead, it is you (your feet): arrived."""
        if stop_sign(tags):
            self.done, self.end_prompt = True, STOP_SIGN_PROMPT
            return []
        where, near = self.face_says(tags.get("friend", "none"), face_px)
        if where == "center" and obstacle:
            where = "close"
        if where == "close":
            self.done, self.end_prompt = True, ARRIVED_PROMPT
            return []
        if where == "center":
            self.search = 0
            self.walks += 1
            if self.walks > self.max_walks:
                self.done, self.end_prompt = True, TOO_FAR_PROMPT
                return []
            return [("walk", self.walk_seconds / 2 if near else self.walk_seconds)]
        if where in ("left", "right"):
            self.search = 0
            self.dir = where   # if it loses you next, it searches on this side
            return [("turn", (where, self.turn_seconds / 2))]
        self.search += 1
        if self.search > self.max_search:
            self.done, self.end_prompt = True, LOST_PROMPT
            return []
        return [("turn", (self.dir, self.turn_seconds))]

    def finish(self):
        return [("tilt", 0.0)]


class Follow(ComeToMe):
    """Like ComeToMe, but once near you it stays and keeps following you: you
    move, it turns and joins you. Stops on STOP, if it loses you, or after
    max_steps decisions (~5 min)."""
    name = "follow"

    def __init__(self, walk_seconds=2.0, turn_seconds=0.8, tilt=0.6, max_steps=200, wait_seconds=1.0):
        super().__init__(walk_seconds, turn_seconds, tilt)
        self.max_steps = max_steps
        self.wait_seconds = wait_seconds
        self.steps = 0

    def step_prompt(self):
        return FOLLOW_PROMPT

    def decide(self, tags, obstacle=False, face_px=None):
        if stop_sign(tags):
            self.done, self.end_prompt = True, STOP_SIGN_PROMPT
            return []
        self.steps += 1
        if self.steps >= self.max_steps:
            self.done, self.end_prompt = True, FOLLOW_DONE_PROMPT
            return []
        where, near = self.face_says(tags.get("friend", "none"), face_px)
        if where == "close" or (where == "center" and obstacle):
            self.search = 0
            return [("wait", self.wait_seconds)]
        if where == "center":
            self.search = 0
            return [("walk", self.walk_seconds / 2 if near else self.walk_seconds)]
        actions = super().decide(tags, obstacle)
        if self.done:
            self.end_prompt = FOLLOW_LOST_PROMPT
        return actions
