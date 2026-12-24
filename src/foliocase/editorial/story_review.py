"""Deterministic story-logic review for original fiction, and the editor gate before paid artwork.

Hard blockers mean the story data cannot support the promised logic. Revisions and suggestions are creative
signals for the editor. Nothing here grades quality automatically; the editor decides.
"""

from difflib import SequenceMatcher
from hashlib import sha256
import json
import re

from foliocase.channel.story_profile import review_questions, uses_mystery_checks
from foliocase.drafting.story_bible import continuity_findings, phrase_hits
from foliocase.editorial.variation import compare_story
from foliocase.services.drive_utils import read_json

# 2: promised sounds start a word, clue blockers explain what the scene says. Not part of the approval key.
REVIEW_VERSION = 2
DECISION_FILE = "story_decision.json"
SIMILARITY_DECISIONS = {"distinct", "intentional_series"}
CLAIM_DECISIONS = {"fictional", "verified"}
QUESTION_ANSWERS = {"yes", "no", "unsure"}
MAX_CLAIMS = 12
# Sentences that read as statements about the real world: dates, statistics, attributions, "true story" framing.
CLAIM_MARKERS = re.compile(
    r"(?<!\d)(1[6-9]\d\d|20\d\d)(?!\d)|\d+(?:\.\d+)?\s*(?:%|प्रतिशत|percent)"
    r"|\d[\d,.]*\s*(?:करोड़|लाख|million|billion|crore|lakh)"
    r"|according to|research (?:shows|found)|studies show|scientists|a study|true story|based on real"
    r"|के अनुसार|शोध|अध्ययन|वैज्ञानिक|सच्ची घटना|असली घटना|हकीकत में|सरकार ने|रिपोर्ट के", re.IGNORECASE)
# Split on Hindi and English sentence ends, but keep decimals such as 40.5% inside their sentence.
SENTENCE = re.compile(r"[^।!?]+?(?:[।!?]|\.(?=\s|$)|$)")

# Sounds a listener expects to hear once the narration names them. A mention with no cue in the same sentence is a
# "promised but not heard" suggestion; figurative uses are the editor's call.
# Every stem must start a word: "ताली" (clap) is not heard in "सैंतालीस" (47), nor "सीटी" (whistle) in "सीसीटीवी".
WORD_START = r"(?<![\u0900-\u097F\w])"
PROMISED_SOUNDS = tuple((kind, re.compile(WORD_START + "(?:" + pattern + ")", re.IGNORECASE)) for kind, pattern in (
    ("laugh", r"हँस|हंस|ठहाक|laugh|giggl"),
    ("clap", r"ताली|तालियाँ|तालियां|थाप|clap"),
    ("bell", r"घंटी|घंटा\s*बज|घंटे\s*की\s*(?:आवाज़|आवाज|गूँज|गूंज)|bells?\b"),
    ("scream", r"चीख|चिल्ला|scream|shriek"),
    ("knock", r"दस्तक|खटखट|knock"),
    ("sob", r"सिसक|रोने\s*की\s*(?:आवाज़|आवाज)|sob"),
    ("footsteps", r"आहट|कदमों\s*की\s*(?:आवाज़|आवाज)|footstep"),
    ("blast", r"धमाक|गोली\s*चल|gunshot|explosion"),
    ("thunder", r"बादल\s*गरज|बिजली\s*कड़क|thunder"),
    ("whistle", r"सीटी|whistl"),
    ("creak", r"चरमरा|चर्र|creak"),
))
MAX_PROMISED_FINDINGS = 8


def _finding(severity, kind, issue, **data):
    return {"severity": severity, "kind": kind, "issue": issue, **data}


def evidence_gap(narration, evidence):
    """Why a clue's line is not heard as written, for the editor (never for logs: it quotes the narration)."""
    if not evidence:
        return "The clue has no spoken line. Add the exact words the listener hears."
    if evidence in narration:
        return "The line is there, but joined to a longer word. Put spaces around it in the narration."
    words, spoken = evidence.split(), narration.split()
    match = SequenceMatcher(None, words, spoken, autojunk=False).find_longest_match(0, len(words), 0, len(spoken))
    if not match.size:
        return "None of the line's words are spoken in this scene. Add the line, or move the clue to its scene."
    start = max(0, match.b - match.a)
    nearest = " ".join(spoken[start:start + len(words) + 2])
    return (f"Expected “{evidence}”. Closest words in the scene: “{nearest}”. Make the narration say the line "
            "exactly, or edit the clue to quote what is spoken.")


def clue_findings(bible, scenes):
    """Clue order, evidence and reveal support. Blockers here are sent back to the writer in brief mode."""
    mystery = bible.get("mystery")
    if not mystery:
        return []
    narration = {scene["scene_id"]: " ".join(scene["narration"].split()) for scene in scenes}
    clues = {clue["id"]: clue for clue in mystery["clues"]}
    reveal = mystery["reveal"]
    findings = []
    for clue in mystery["clues"]:
        evidence = clue.get("evidence", "")
        spoken, line = narration.get(clue["planted_scene_id"], ""), " ".join(evidence.split())
        if not evidence or not phrase_hits(spoken, line):
            # The issue text stays free of narration: writer retries may log it. The detail is for the Buffer only.
            findings.append(_finding("blocker", "clue_not_audible", f"Clue {clue['id']} is not heard in scene "
                                     f"{clue['planted_scene_id']}. Quote its exact spoken evidence.", clue_id=clue["id"],
                                     scene_id=clue["planted_scene_id"], detail=evidence_gap(spoken, line)))
        if clue.get("payoff_scene_id") and clue["payoff_scene_id"] < clue["planted_scene_id"]:
            findings.append(_finding("blocker", "payoff_before_clue", f"Clue {clue['id']} pays off before it is planted.",
                                     clue_id=clue["id"]))
        if clue["kind"] == "red_herring" and not clue.get("resolution_scene_id"):
            findings.append(_finding("revision", "unresolved_red_herring",
                                     f"Red herring {clue['id']} is never explained or set aside.", clue_id=clue["id"]))
    used = [clues[key] for key in reveal["clue_ids"]]
    if any(clue["kind"] == "red_herring" for clue in used):
        findings.append(_finding("blocker", "reveal_uses_red_herring", "The reveal relies on a red herring as proof."))
    earlier = [clue for clue in used if clue["kind"] == "clue" and clue["planted_scene_id"] < reveal["scene_id"]]
    late = [clue["id"] for clue in used if clue["planted_scene_id"] >= reveal["scene_id"]]
    if late:
        findings.append(_finding("blocker", "unearned_reveal", "The reveal uses clues the viewer has not received "
                                 "in an earlier scene: " + ", ".join(late) + ".", clue_ids=late))
    elif not earlier:
        findings.append(_finding("blocker", "unearned_reveal", "The reveal needs a real clue from an earlier scene."))
    elif len(earlier) < 2:
        findings.append(_finding("revision", "thin_clue_chain", "The reveal rests on one earlier clue. Add a second fair clue."))
    return findings


def spoiler_findings(script, bible):
    mystery = bible.get("mystery") or {}
    terms = mystery.get("spoiler_terms") or []
    if not terms or mystery.get("deliberate_hook"):
        return []
    places = {"title": script.get("youtube_title", ""), "short_title": script.get("short_title", ""),
              "thumbnail": script.get("thumbnail_prompt", ""),
              "opening": (script.get("scenes") or [{}])[0].get("narration", ""),
              "short": " ".join(beat.get("narration", "") for beat in script.get("short_story") or [])}
    findings = []
    for place, text in places.items():
        hits = [term for term in terms if term.casefold() in (text or "").casefold()]
        if hits:
            findings.append(_finding("revision", "early_reveal", f"The {place.replace('_', ' ')} mentions "
                                     f"{', '.join(hits)} before the reveal.", place=place, terms=hits))
    return findings


def tension_findings(bible):
    mystery = bible.get("mystery") or {}
    if mystery and not mystery.get("deadline"):
        return [_finding("suggestion", "no_deadline", "No deadline is set. A quiet psychological story may not need "
                         "one; check that pressure still rises through decisions or new information.")]
    return []


def question_evidence(profile, bible):
    mystery = bible.get("mystery") or {}
    lead = next((row for row in bible["characters"] if row["role"] == "protagonist"), {})
    evidence = {
        0: mystery.get("central_question"), 1: lead.get("goal"),
        2: [f"{c['id']} → scene {c['planted_scene_id']}" for c in mystery.get("clues", []) if c["kind"] == "clue"],
        5: (mystery.get("reveal") or {}).get("explanation"), 6: mystery.get("payoff"),
        8: [item for item in (mystery.get("stakes"), mystery.get("deadline")) if item], 10: mystery.get("stakes"),
    }
    return [{"question": question, "evidence": evidence.get(index), "decision": None, "observation": ""}
            for index, question in enumerate(review_questions(profile))]


def claim_checks(script):
    """Sentences that may state real-world facts. Fiction can still mislead, so each needs an editor decision."""
    claims, seen = [], set()
    for scene in script.get("scenes", []):
        for sentence in SENTENCE.findall(" ".join(scene.get("narration", "").split())):
            sentence = sentence.strip()
            marker = CLAIM_MARKERS.search(sentence)
            if not marker or sentence in seen:
                continue
            seen.add(sentence)
            key = f"s{scene['scene_id']}-{sha256(sentence.encode('utf-8')).hexdigest()[:12]}"
            claims.append({"key": key, "scene_id": scene["scene_id"], "sentence": sentence[:300],
                           "marker": marker.group(0)[:40]})
            if len(claims) == MAX_CLAIMS:
                return claims
    return claims


def part_questions(plan):
    """For an auto-split story: did this part follow its plan and end as planned?"""
    if not plan:
        return []
    this = plan["parts"][plan["part"] - 1]
    last = plan["part"] == plan["of"]
    rows = [("Does this part cover its planned events?", this["summary"]),
            ("Does it plant what later parts need?", this["plants"] or None),
            ("Does it end on the final payoff?" if last else "Does it end on the planned cliffhanger without answering the big question?",
             plan["final_payoff"] if last else this["ends_on"])]
    return [{"question": f"Part {plan['part']} of {plan['of']}: {question}", "evidence": evidence, "decision": None,
             "observation": ""} for question, evidence in rows if evidence is not None or "plant" not in question]


def scene_sound_anchors(scene, plan=None):
    """Spoken anchors of every sound planned for a scene: authored cues and cinematic triggers."""
    anchors = []
    for anchor, direction in zip((plan or {}).get("anchors", ()), (plan or {}).get("directions", ())):
        if isinstance(anchor, dict) and anchor.get("scene_id") == scene.get("scene_id") and isinstance(direction, dict):
            anchors.extend(cue.get("anchor") for cue in direction.get("cues", ()) if isinstance(cue, dict))
    for beat in scene.get("beats") or ():
        if isinstance(beat, dict):
            anchors.extend(cue.get("anchor") for cue in beat.get("sfx_triggers") or () if isinstance(cue, dict))
    return [anchor for anchor in anchors if isinstance(anchor, str) and anchor.strip()]


def promised_sound_findings(scenes, plan=None):
    """Narration that names a key sound (a laugh, a clap, a bell) where nothing is heard."""
    findings = []
    for scene in scenes:
        anchors = scene_sound_anchors(scene, plan)
        reported = set()
        for sentence in SENTENCE.findall(scene.get("narration", "")):
            for kind, pattern in PROMISED_SOUNDS:
                match = pattern.search(sentence)
                if not match or kind in reported or any(anchor in sentence for anchor in anchors):
                    continue
                reported.add(kind)
                word = next((token for token in sentence.split() if pattern.search(token)), match.group(0))
                findings.append(_finding(
                    "suggestion", "promised_sound", f"Scene {scene['scene_id']} names a sound (“{word.strip('।,.!?')}”) "
                    "that the listener never hears. Add a sound cue on that word, or rephrase.",
                    scene_id=scene["scene_id"], sound=kind))
                if len(findings) >= MAX_PROMISED_FINDINGS:
                    return findings
    return findings


def review_story(script, recent=(), *, profile=None, plan=None):
    """Return the editor-facing story review for a draft carrying a Story Bible."""
    bible = script["story_bible"]
    findings = [*continuity_findings(bible, script["scenes"]), *promised_sound_findings(script["scenes"], plan)]
    if uses_mystery_checks(profile):
        findings += clue_findings(bible, script["scenes"]) + spoiler_findings(script, bible) + tension_findings(bible)
    for scene in script["scenes"]:
        if scene.get("unvoiced_line_ids"):
            findings.append(_finding("suggestion", "dialogue_with_narrator", f"Scene {scene['scene_id']} keeps "
                                     f"{len(scene['unvoiced_line_ids'])} dialogue line(s) with the narrator because "
                                     "narrator words are joined to them.", scene_id=scene["scene_id"]))
        if scene.get("unplaced_shot_ids"):
            findings.append(_finding("suggestion", "unplaced_shot", f"Scene {scene['scene_id']} shots "
                                     f"{', '.join(scene['unplaced_shot_ids'])} cross a speaker turn and were not placed.",
                                     scene_id=scene["scene_id"]))
    if script.get("dialogue_voice_note"):
        findings.append(_finding("suggestion", "narrator_reads_dialogue", script["dialogue_voice_note"]))
    similarity = compare_story(script, recent, series_id=bible.get("series_id") or (profile or {}).get("series_id", ""))
    severities = {row["severity"] for row in findings}
    report = {
        "version": REVIEW_VERSION,
        "status": "blocked" if "blocker" in severities else "revise" if "revision" in severities else "pass",
        "findings": findings, "similarity": similarity,
        "questions": question_evidence(profile, bible) + part_questions(script.get("part_plan")),
    }
    claims = claim_checks(script)
    if claims:
        report["claims"] = claims
    report["review_sha256"] = review_fingerprint(report, script)
    return report


def review_fingerprint(report, script):
    """The approval key: the review's findings and the exact Story Bible and narration they were made from."""
    fingerprint = [report["findings"], report["similarity"], script["story_bible"],
                   [scene["narration"] for scene in script["scenes"]]]
    if report.get("claims"):
        fingerprint.append(report["claims"])
    return sha256(json.dumps(fingerprint, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def review_outdated(package):
    """True when the narration or Story Bible changed after the story review, for example after a Buffer edit.

    The saved review's own findings are fingerprinted against the current script, so any edit shows up, and so does
    the Buffer's explicit flag. M1 then reviews the edited story again before anything else happens.
    """
    review = package.get("story_review")
    script = package.get("script") or {}
    if package.get("status") != "awaiting_visuals" or not isinstance(review, dict) or not script.get("story_bible"):
        return False
    if package.get("story_review_outdated"):
        return True
    if review.get("status") == "blocked" and review.get("version") != REVIEW_VERSION:
        return True  # A blocked review from older checks can never be approved; refresh it. Approved ones are kept.
    try:
        return review_fingerprint(review, script) != review.get("review_sha256")
    except (KeyError, TypeError):
        return True


def blocking_issues(script, profile):
    """Writer-correctable logic failures. Brief mode raises these so the writer revises the draft."""
    if not uses_mystery_checks(profile):
        return []
    return [row["issue"] for row in clue_findings(script["story_bible"], script["scenes"]) if row["severity"] == "blocker"]


def valid_decision(review, decision):
    if (not isinstance(decision, dict) or decision.get("approved") is not True
            or decision.get("review_sha256") != review.get("review_sha256") or review.get("status") == "blocked"):
        return False
    choices = decision.get("similarity_decisions")
    if not isinstance(choices, dict):
        return False
    for flag in review.get("similarity", []):
        choice = choices.get(flag["key"])
        if choice not in SIMILARITY_DECISIONS or (choice == "intentional_series" and not flag["series_exception_available"]):
            return False
    claims = decision.get("claim_decisions") or {}
    for claim in review.get("claims", []):
        # A real-world claim is a hard gate: fictional framing or a verified source, never left undecided.
        choice = claims.get(claim["key"]) if isinstance(claims, dict) else None
        if not isinstance(choice, dict) or choice.get("decision") not in CLAIM_DECISIONS:
            return False
        if choice["decision"] == "verified" and not (isinstance(choice.get("source"), str) and choice["source"].strip()):
            return False
    return True


def story_waiting(package, decision):
    """True while a story draft is held before paid artwork for an editor decision."""
    review = package.get("story_review")
    return package.get("status") == "awaiting_visuals" and bool(review) and not valid_decision(review, decision)


def story_gate(service, folder_id, package):
    """Hold paid artwork until an editor approves the exact reviewed story."""
    review = package.get("story_review")
    if not review:
        return True
    try:
        decision = read_json(service, DECISION_FILE, folder_id)
    except FileNotFoundError:
        decision = None
    if valid_decision(review, decision):
        return True
    reason = ("Resolve the blocking story findings and resubmit the episode." if review["status"] == "blocked"
              else "Approve the story in Buffer → Story review: decide each similarity flag and real-world statement.")
    print(f"Story review for {package['episode_id']} is {review['status']}. {reason}", flush=True)
    return False
