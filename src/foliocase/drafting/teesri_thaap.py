"""Optional production direction for the exact Teesri Thaap cast submission only."""
from hashlib import sha256

from foliocase.drafting import cinematic, story_writer

TEXT_SHA = '42215ea2842d220588184da9e4ccdfc2c97834b6a7993e9fe1a96f953dc5345b'
SHORT = {'title': 'इस घर में तीसरी ताली किसने बजाई?', 'connection': 'नींद में हाथ पहचानते हैं। जागकर माँ भी नहीं पहचानती।', 'beats': [{'role': 'hook', 'scene_id': 1, 'narration': 'आधी रात को रेवा ने अपनी रसोई में एक चोर पकड़ा।', 'visual_prompt': 'An indigo-clad woman holds coiled rope below an intruder’s raised hands. Vertical lamp-lit kitchen, faces central.', 'character_ids': ['reva', 'neel']}, {'role': 'context', 'scene_id': 1, 'narration': 'उसने दो तालियाँ बजाईं। दूसरे कमरे में सोती हुई माँ ने तीसरी बजा दी।', 'visual_prompt': 'A sleeping woman claps, eyes closed. A young man waits beyond the arch, blurred. Portrait orientation.', 'character_ids': ['neel', 'sona']}, {'role': 'conflict', 'scene_id': 2, 'narration': 'रेवा ने पूछा, कितनी बार आया है तू यहाँ? वो बोला, आज सातवीं बार।', 'visual_prompt': 'Over the young man’s shoulder, a wary sister drops a coil of rope. Vertical silhouette, figures grouped centrally.', 'character_ids': ['reva', 'neel']}, {'role': 'turn', 'scene_id': 2, 'narration': 'माँ आई। रोटी के चार टुकड़े किए। सबसे छोटे में गुड़ लपेटकर उसके मुँह में रख दिया।', 'visual_prompt': 'Tight vertical close-up of a small jaggery parcel at the young man’s lips. Three pieces on a bronze plate below.', 'character_ids': ['sona', 'neel']}, {'role': 'payoff', 'scene_id': 3, 'narration': 'फिर पूछा, ये किसका बच्चा है? उसने कहा, तेरा, अम्मा। वही जो रोटी के तीन टुकड़े छोड़ देता था।', 'visual_prompt': 'Sona pushes the remaining pieces to Neel. Hands touch for the first time. Keep eyes and hands clear of captions.', 'character_ids': ['neel', 'sona']}]}
CUES = [(1, 'thaap_call', 'और दो बार ताली', 430, 0.78), (1, 'thaap_reply', 'उसने नींद में ही', 640, 0.45), (2, 'footsteps', 'माँ उठकर आई', 50, 1), (3, 'door_close', 'दरवाज़ा रेवा ने', 650, 0.6), (5, 'page_rustle', 'काग़ज़ सरसराया', 70, 0.81), (6, 'paper_flip', 'रेवा ने अपनी', 40, 0.28), (9, 'heartbeat_low', 'पानी लौटने में', 80, 1.7), (10, 'stairs_wood', 'घाट की लकड़ी', 50, 1.6), (11, 'thaap_call', 'रेवा ने रोज़', 640, 0.78), (11, 'thaap_reply', 'अंदर से तीसरी', 360, 0.45), (11, 'thaap_rungs', 'रस्सी की सीढ़ी', 110, 1.02), (14, 'footsteps', 'कदमों की धमक', 0, 1.16), (17, 'coins_clink', 'ताँबे के सैकड़ों', 80, 0.61), (18, 'coins_clink', 'नीचे बाक़ी सारे', 0, 0.56), (19, 'door_creak', 'रेवा ने दोनों हाथों', 510, 0.72), (20, 'thaap_bell', 'खारागढ़ का घंटा बजा', 35, 3.96), (21, 'thaap_run', 'नावों की पीठ पर', 0, 3.22), (21, 'thaap_surf', 'पीछे से समंदर', -410, 3.85), (22, 'thaap_call', 'उसने दो तालियाँ', 300, 0.78), (22, 'thaap_reply', 'उसने तीसरी बजाई', 400, 0.45), (22, 'thaap_rungs', 'कुंडी खोल दी', 360, 1.02), (23, 'thaap_bowls', 'गली में नमक', 260, 1.77), (24, 'footsteps', 'रेवा बाहर गई', 15, 0.99), (24, 'thaap_call', 'उसने दो तालियाँ', 310, 0.78), (24, 'thaap_home', 'तीसरी ताली बजाने', 455, 0.45)]
PAUSES = [(1, 'और दो बार ताली बजाई।', 525), (1, 'बगल के कमरे में माँ गहरी नींद में थी।', 290), (2, 'एक छोटा।', 360), (4, 'एक चोट।', 510), (6, 'खिड़की से समंदर की तरफ़ देखा।', 340), (11, 'दो तालियाँ बजाईं।', 440), (11, 'अंदर से तीसरी आई।', 300), (13, 'और उसका ख़र्चा भी राव से लिया।', 320), (15, 'गाँठ में दो उँगलियों की जगह छोड़ी।', 410), (19, 'मिलते देखे।', 520), (20, 'खारागढ़ का घंटा बजा।', 700), (22, 'उसने दो तालियाँ बजाईं।', 470), (22, 'उसने तीसरी बजाई।', 350), (23, 'भोंदू।', 420), (24, 'उसने दो तालियाँ बजाईं।', 560), (24, 'नील ने धीरे से उन्हें थाम लिया।', 485)]
MOODS = ['quiet', 'investigative', 'reflective', 'tension', 'investigative', 'tension', 'momentum', 'reflective', 'tension', 'steady', 'investigative', 'reflective', 'steady', 'momentum', 'quiet', 'tension', 'investigative', 'tension', 'quiet', 'quiet', 'momentum', 'triumph', 'steady', 'quiet']


def direct_episode(script):
    scenes = script["scenes"]
    if (not cinematic.enabled(script) or len(scenes) != len(MOODS)
            or sha256("\n".join(s["narration"] for s in scenes).encode()).hexdigest() != TEXT_SHA):
        return
    story_writer.compose_story_short(script, SHORT, "hi")
    ids = {s["scene_id"] for s in scenes}
    for i, scene in enumerate(scenes, 1):
        scene["music_mood"] = MOODS[i-1]
        if i in (1, 15, 20, 24):
            scene["beats"][0 if i != 24 else -1]["mood"] = "quiet"
        if i in (1, 8, 15, 19, 20, 24):
            scene["beats"][-1]["pause_after_ms"] = 640
        for number, phrase, pause in PAUSES:
            if number != i:
                continue
            for beat in scene["beats"]:
                if phrase in beat["text"]:
                    if beat["text"].rstrip("”").endswith(phrase):
                        beat["pause_after_ms"] = max(beat["pause_after_ms"], pause)
                    elif len(beat["inline_cues"]) < 2:
                        beat["inline_cues"].append({"after": phrase, "tag": "hold", "duration_ms": pause})
                    break
        for number, kind, anchor, offset, length in CUES:
            if number != i:
                continue
            for beat in scene["beats"]:
                if cinematic.phrase_span(beat["text"], anchor):
                    beat["sfx_triggers"].append({"kind": kind, "anchor": anchor, "offset_ms": offset,
                                                 "duration_seconds": length,
                                                 "priority": "reveal" if kind.startswith("thaap_") else "action"})
                    break
        cinematic.reconcile_scene(script, scene, ids)
