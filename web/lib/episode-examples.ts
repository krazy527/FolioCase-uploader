// Keep the downloads and the examples embedded in the prompts identical.
export const example = {
  preset: "original_story", input_kind: "authored", thumbnail_text: "किसने बनाया ये डिब्बा?",
  title: "बंद दुकान की आखिरी घंटी", category: "Mystery",
  author: "मीरा शर्मा", rights_reference: "Original fiction by Meera Sharma (sample)",
  editorial_notes: "पिता की घड़ी की दुकान खाली करते वक्त दो भाई-बहनों को एक अनजान आवाज़ सुनाई देती है।",
  story_profile: {
    schema_version: 1, genre: "mystery_thriller_suspense", subgenre: "detective_mystery",
    tone: "grounded_cinematic", mood: "suspenseful", audience_profile: "general_hindi_adult",
    intensity: "moderate", visual_style: "cinematic_illustrated", ending_type: "resolved",
    delivery: { long: true, short: true, duration_mode: "story_decides" },
    originality_declared: true
  },
  story_bible: {
    schema_version: 1, story_id: "last_bell",
    premise: "A bell rings in a clock shop after the last clock has been packed.",
    world: {
      summary: "Two siblings must hand over their late father's clock shop tonight.", period: "Present day",
      locations: [{ id: "shop", name: "Clock shop", visual_anchor: "Teal shutters, bare brass hooks, walnut workbench under an amber lamp.",
        rules: ["All clocks are packed. Keep the shutter down."] }]
    },
    characters: [
      { id: "ira", name: "इरा", role: "protagonist", age_band: "adult",
        appearance_lock: "Indian woman with a short black bob and round brass glasses.",
        wardrobe_rules: ["Indigo kurta with rolled sleeves"], personality: ["observant", "practical"],
        goal: "Find the sound before handing over the keys.", fear_or_flaw: "Leaving a part of her father behind.",
        knowledge_boundaries: ["Does not know what is inside the bench until the reveal."],
        arc: "From rushing the sale to taking time to listen.",
        voice: { voice_role: "female", perceived_age: "adult", style: "calm" } },
      { id: "dev", name: "देव", role: "ally", age_band: "young_adult",
        appearance_lock: "Young Indian man with curly black hair in a rust cotton shirt.",
        voice: { voice_role: "male", perceived_age: "young_adult", style: "conversational" } }
    ],
    relationships: [{ from: "dev", to: "ira", kind: "younger brother" }],
    timeline: [{ id: "evening", label: "Ten minutes before the 7 pm handover" }],
    props: [
      { id: "bench", name: "Workbench", description: "Walnut bench with a shallow drawer and a loose back panel." },
      { id: "key", name: "Key", description: "Small brass key on red thread." },
      { id: "box", name: "Music box", description: "Palm-sized brass wind-up box with a tiny silver bell." }
    ],
    continuity_rules: ["Keep the music box hidden until scene 3."],
    setups: [{ id: "keepsake", description: "The key has no matching lock.", setup_scene_id: 1, payoff_scene_id: 3 }],
    mystery: {
      central_question: "What rings when all the clocks are packed?", stakes: "The bench stays with the buyer.",
      deadline: "Keys change hands at seven.",
      known_facts: ["The shop has been emptied."], unknown_facts: ["The source of the bell."],
      clues: [
        { id: "vibration", kind: "clue", description: "The sound comes from inside the bench.",
          planted_scene_id: 1, evidence: "मेज़ के भीतर कुछ काँपा", payoff_scene_id: 3 },
        { id: "spring", kind: "clue", description: "A wound spring is unwinding.",
          planted_scene_id: 2, evidence: "हर बार सुर थोड़ा धीमा हो रहा है", payoff_scene_id: 3 }
      ],
      reveal: { scene_id: 3, clue_ids: ["vibration", "spring"],
        explanation: "A wind-up music box is running down behind the drawer. The loose panel carries its vibrations." },
      payoff: "The key winds the music box and the siblings recognise their childhood lullaby.",
      spoiler_terms: ["संगीत का डिब्बा"]
    }
  },
  scenes: [
    {
      chapter: "दस मिनट", location_id: "shop", time_id: "evening", mood: "suspenseful",
      narration: "आखिरी घड़ी पैक हो चुकी थी। फिर भी घंटी बजी। सात बजे दुकान और मेज़ दोनों नए मालिक की हो जातीं। बस दस मिनट थे। इरा ने लाल धागे वाली चाबी मेज़ पर रखी। इसका ताला कहाँ है? तभी मेज़ के भीतर कुछ काँपा।",
      visual_prompt: "Wide view of Ira in indigo at the bare walnut bench. Dev seals the last carton beneath empty clock hooks.",
      character_ids: ["ira", "dev"], prop_ids: ["key", "bench"],
      character_states: [{ character_id: "ira", emotion: "puzzled", wardrobe: "Indigo sleeves rolled up" }],
      dialogue_turns: [{ character_id: "ira", text: "इसका ताला कहाँ है?", intent: "Ask Dev about the key", performance_tag: "curious" }],
      shot_plan: [
        { shot_id: "hooks", purpose: "new_information", framing: "wide", anchor: "आखिरी घड़ी",
          action: "Dev seals the last carton.", character_ids: ["dev"], camera: "Slow push in",
          visual_prompt: "Dev seals a cardboard box under rows of empty brass hooks in the amber shop." },
        { shot_id: "key_moves", purpose: "action", framing: "detail", anchor: "मेज़ के भीतर",
          action: "The key trembles.", prop_ids: ["key", "bench"], camera: "Static macro",
          visual_prompt: "Brass key on red thread trembling on the walnut surface, shallow focus." }
      ],
      setup_ids: ["keepsake", "vibration"], payoff_ids: [], continue_frame: false
    },
    {
      chapter: "दस मिनट", location_id: "shop", time_id: "evening", mood: "tense", continue_frame: true,
      narration: "देव ने मेज़ पर कान लगाया। दीदी, फिर बजा। इरा ने उसकी कलाई थाम ली। ज़रा ठहरो। दोनों ने साँस रोक ली। हर बार सुर थोड़ा धीमा हो रहा है। देव ने दराज़ खींची। पीछे की लकड़ी हिल रही थी।",
      visual_prompt: "Dev leans down to listen at the walnut bench as Ira grips his wrist under the same amber lamp.",
      character_ids: ["ira", "dev"], prop_ids: ["bench", "key"],
      character_states: [
        { character_id: "dev", condition: "Ear against the wood", emotion: "startled" },
        { character_id: "ira", wardrobe: "Indigo sleeves rolled up", emotion: "concentrating" }
      ],
      dialogue_turns: [
        { character_id: "dev", text: "दीदी, फिर बजा।", intent: "Alert Ira", performance_tag: "whisper" },
        { character_id: "ira", text: "ज़रा ठहरो।", intent: "Ask for silence", performance_tag: "calm" },
        { character_id: "dev", text: "हर बार सुर थोड़ा धीमा हो रहा है।", intent: "Compare the notes", performance_tag: "curious" }
      ],
      visual_pool: [
        { visual_id: "s2_shop", role: "establishing", framing: "wide", character_ids: ["dev", "ira"],
          visual_prompt: "Wide view of Dev leaning over the walnut bench while Ira stands by the amber lamp." },
        { visual_id: "s2_dev", role: "speaker", speaker: "dev", framing: "close_up", character_ids: ["dev"],
          visual_prompt: "Close on Dev's startled eyes just above the polished walnut surface." },
        { visual_id: "s2_ira", role: "speaker", speaker: "ira", framing: "interaction", character_ids: ["ira", "dev"],
          visual_prompt: "Ira in round brass glasses holds Dev's wrist, both listening in warm lamplight." },
        { visual_id: "s2_drawer", role: "action_insert", framing: "detail", character_ids: [],
          visual_prompt: "A thin line of light appears behind the open walnut drawer as its back panel moves." }
      ],
      shot_plan: [
        { shot_id: "shop", purpose: "action", visual_id: "s2_shop", anchor: "देव ने मेज़ पर कान लगाया", action: "Dev listens." },
        { shot_id: "listen", purpose: "reaction", visual_id: "s2_dev", anchor: "दीदी, फिर बजा", action: "Dev looks up." },
        { shot_id: "wait", purpose: "intentional_hold", visual_id: "s2_ira", anchor: "ज़रा ठहरो", action: "Ira holds Dev still." },
        { shot_id: "return", purpose: "reaction", visual_id: "s2_dev", anchor: "हर बार सुर", action: "Dev recognises the pattern." },
        { shot_id: "panel", purpose: "new_information", visual_id: "s2_drawer", anchor: "देव ने दराज़ खींची",
          action: "The panel shifts.", prop_ids: ["bench"], camera: "Low angle" }
      ],
      setup_ids: ["spring"], payoff_ids: []
    },
    {
      chapter: "चाबी", location_id: "shop", time_id: "evening", mood: "relieved", continue_frame: false,
      narration: "पट्टी हटाते ही इरा की हथेली में पीतल का एक छोटा सा संगीत का डिब्बा आ गिरा। उसकी कमानी खुलते ही घंटी थम गई। चाबी किसी ताले की नहीं थी। इरा ने उसे डिब्बे में लगाकर घुमाया। वही धुन! पापा हमें इसी से सुलाते थे। सात बजे दोनों ने दुकान सौंप दी। धुन उनके साथ घर गई।",
      visual_prompt: "Ira winds a small brass music box while Dev smiles beside the open drawer, amber light on the silver bell.",
      character_ids: ["ira", "dev"], prop_ids: ["bench", "key", "box"],
      character_states: [{ character_id: "dev", emotion: "relieved smile" }],
      dialogue_turns: [{ character_id: "dev", text: "वही धुन! पापा हमें इसी से सुलाते थे।", intent: "Recognise the lullaby", performance_tag: "tender" }],
      shot_plan: [{ shot_id: "wind", purpose: "action", framing: "detail", anchor: "डिब्बे में लगाकर",
        action: "Ira winds the mechanism.", character_ids: ["ira"], prop_ids: ["key", "box"], camera: "Overhead",
        visual_prompt: "Ira's hand turns the red-threaded key in the brass music box beside its tiny silver bell." }],
      setup_ids: [], payoff_ids: ["vibration", "spring", "keepsake"]
    }
  ],
  directions: [
    { silent: false, protect: [], cues: [
      { kind: "shop_bell", prompt: "A single small brass shop bell ringing once in an empty room", source: "auto",
        anchor: "बजी", occurrence: 1, offset_ms: 0, duration_ms: 1200, gain_percent: 85, room: true }
    ] },
    { silent: false, protect: ["दीदी"], cues: [
      { kind: "drawer_slide", anchor: "देव", occurrence: 2, offset_ms: 250, duration_ms: 600, gain_percent: 70, allow_trim: true }
    ] },
    { silent: false, protect: ["धुन"], cues: [
      { kind: "shop_bell", prompt: "A single small brass shop bell ringing once in an empty room", source: "auto",
        anchor: "घंटी", occurrence: 1, offset_ms: 0, duration_ms: 900, gain_percent: 60, echo: true },
      { kind: "music_box", prompt: "A tiny brass music box playing a slow gentle lullaby", source: "auto",
        anchor: "घुमाया", occurrence: 1, offset_ms: 0, duration_ms: 3000, gain_percent: 85, room: true, moment: "climax" }
    ] }
  ]
};

const continuity = "Yellow house, green gate, brass letterbox, evening light. Ramu wears a khaki uniform.";
export const soundExample = {
  preset: "original_story", input_kind: "authored", title: "आखिरी चिट्ठी", thumbnail_text: "आख़िरी डिलीवरी",
  author: "मीरा शर्मा", category: "Drama", rights_reference: "Original fiction by Meera Sharma (sample)",
  editorial_notes: "एक डाकिए की आखिरी डिलीवरी।",
  scenes: [
    { chapter: "घर वापसी", continuity, continue_frame: false,
      narration: "रामू काका के कदम अपने घर के सामने थम गए। थैले में एक नीला लिफाफा बचा था। उस पर पता था उन्हीं के घर का।",
      visual_prompt: "An elderly postman in khaki stops by a green gate and studies a blue envelope." },
    { chapter: "घर वापसी", continuity, continue_frame: true,
      narration: "उन्होंने पहला पन्ना खोला। उस पर पूरे मोहल्ले के दस्तख़त थे। दूसरा पन्ना पलटा तो बस एक लाइन थी। काका, कल से चाय पीने आना। खाली हाथ भी आ सकते हो।",
      visual_prompt: "The same postman unfolds a second page by the green gate, his eyes wet with tears." },
    { chapter: "पहली छुट्टी", continuity: "Same yellow house and green gate in morning sunlight.", continue_frame: false,
      narration: "अगली सुबह काका ने पहली बार थैला घर पर छोड़ा। बाहर पूरा मोहल्ला दो केतलियाँ लिए खड़ा था।",
      visual_prompt: "The elderly postman opens the green gate to neighbours holding two tea kettles in soft morning light." }
  ],
  directions: [
    { silent: false, protect: ["पता"], cues: [
      { kind: "footsteps", anchor: "कदम", occurrence: 1, offset_ms: -120, duration_ms: 700, gain_percent: 75, allow_trim: true },
      { kind: "gate_creak", prompt: "An old iron garden gate creaking slowly", source: "auto",
        anchor: "थम", occurrence: 1, offset_ms: 250, duration_ms: 900, gain_percent: 70, allow_trim: true }
    ] },
    { silent: false, protect: ["काका", "चाय"], cues: [
      { kind: "page_rustle", anchor: "पन्ना", occurrence: 1, offset_ms: 0, duration_ms: 450, gain_percent: 65, allow_trim: false },
      { kind: "paper_flip", anchor: "पन्ना", occurrence: 2, offset_ms: 80, duration_ms: 300, gain_percent: 70, allow_trim: true }
    ] },
    { silent: true, protect: [], cues: [] }
  ]
};

const instructions = `Meri story ko FolioCase ke authored episode mein convert karo. Neeche ka JSON sirf format ka example hai. Uski kahani, credits, IDs ya rights meri story mein copy mat karna.
Pehle missing author ya rights_reference poochho. Agar final script mili hai to uske spoken words aur order bachao. Agar sirf idea mila hai to usse poori bolne layak kahani likho. Output ek valid JSON object ho, bina Markdown, comments, ellipses ya trailing commas ke.

preset original_story aur input_kind authored rakho. Character limits: title 160, author 120, category 60, rights_reference 1000, optional editorial_notes 2000. 2-24 scenes banao. Har scene mein chapter (50), narration (4000) aur English visual_prompt (600) required hain. Narration mein speaker labels, camera instructions ya sound tags mat likho. thumbnail_text optional hai: 2-6 shabd (34 characters tak) ki ek curiosity wali line, episode ki language mein (Hindi channel ke liye Devanagari); title ya tagline mat dohraao. Visual mein visible action, light aur consistent cast/setting dikhao. visual_prompt narration se kabhi na takraye: wahi jagah (andar/bahar), wahi action, wahi props (narration mein mombatti ka tukda hai to dhaaga nahi), wahi log aur unki umar, kahani ke daur ki cheezein (purani kahani mein phone ya screen nahi). Poora compact JSON 130000 characters ke andar rakho.
Fiction episode ke end mein ek silent title card (kahani ka title, kaala parda) apne-aap aata hai. Band karna ho to top level par ending_card: false do.
Sirf example ke supported fields use karo. beats, beat_id, shots, image_file aur scene_id mat bhejo. Ye system khud banata hai.`;

const cinema = `Hindi original mystery ke liye ye format use karo. Agar originality confirm nahi hai to pehle poochho. Sirf confirmation par originality_declared true likho. Made for Kids channel ke liye ye profile available nahi hai. Genre aur delivery format example jaisa rakho. Agar story mystery nahi hai to mystery invent mat karo, narrator template maango.

1. story_bible (max 40000 characters) mein world, characters, props, timeline aur mystery define karo. IDs unique hon, lowercase letter se shuru, phir a-z, 0-9 ya underscore, max 32. narrator reserved hai. 1-6 locations, 1-8 characters (ek protagonist), max 5 voices, 12 props, 12 timeline entries. appearance_lock stable rakho. voice_role female, male ya male_firm ho.
2. Scene numbers array order se 1 se shuru hote hain. location_id, time_id, character_ids aur prop_ids Bible se lo. character_states mein sirf us scene mein maujood logon ki emotion, wardrobe ya condition likho. Frame mein dikhne wale har kirdaar ki emotion zaroor likho: picture mein chehre ka expression isi se banta hai (tender line par dard ya muskaan ki jagah dar mat aane do). mood suspenseful, eerie, tense, melancholic, warm, hopeful, reflective ya relieved ho. Narrator ki acting isi mood se aati hai (suspenseful dheema rahasya, eerie lagbhag phusphusahat, tense chhoti urgent lines, melancholic thaki hui lambi chuppi), isliye har scene ka mood sahi chuno. continue_frame true tabhi jab pichhle scene ka chapter, location_id aur time_id same ho aur action continue ho. Free-text continuity mat jodo.
3. Pehle narration final karo. Single spaces rakho, line breaks nahi. dialogue_turns mein 0-3 non-overlapping lines, har text (max 400) narration mein exactly ek baar aaye. Bolne wale ka voice aur character_ids mein entry zaroor ho. intent motivation hai, performance_tag ke liye whisper, calm, tender, curious, shocked ya suspense use kar sakte ho.
4. shot_plan mein 0-6 shots narration order mein. Har shot_id unique ho. anchor (max 120) us scene ke ek hi speaker ki exact unique phrase ho. purpose new_information, action, reaction ya intentional_hold ho. framing wide, interaction, close_up ya detail ho. action (200), camera (60), English visual_prompt (12-420) do. IDs usi scene se lo. Scene 2 mein Dev ki pehli line par close-up aur Ira ki line par two-shot dekho. Ye shot requests hain, guaranteed separate images nahi.
5. Reveal se pehle kam se kam do alag clues lagao. Har evidence (max 200) planted_scene_id ki narration se exactly quote karo. Scene ke setup_ids mein planted clue/setup aur payoff_ids mein resolved IDs likho. reveal.clue_ids mein sirf pehle ke real clues rakho. Red herring ho to resolution_scene_id do. Opening ya title mein reveal mat batao.
6. Multiple frames chahiye to scene 2 jaisa visual_pool banao. Har frame ka visual_id poore episode mein unique rakho. role establishing, speaker, action_insert ya reaction ho. Pehle establishing frame do. Speaker frame mein speaker aur character_ids mein uska cast ID zaroor ho. Pool wale scene mein framing aur visual_prompt frame par rakho. Har shot_plan entry ko usi pool ke visual_id se jodo. Dev → Ira → Dev ke liye s2_dev ko dobara reference karo. Har cut ko lagbhag 1.8 seconds ya zyada time do. Bina pool ke scenes mein scene 1 jaisa shot_plan use karo.
7. Manual effects aur dialogue voices saath chal sakte hain. directions optional hai. Agar do to har scene ka ek object same order mein do. Scene 1 mein बजी par shop_bell ek story sound (room true) hai, scene 2 mein doosre देव par drawer_slide hai, scene 3 mein घंटी par wahi shop_bell yaad ki tarah (echo true) aur घुमाया par music_box climax hai. Jahan possible ho unique sentence ya dialogue ke pehle shabd ko anchor banao. Timing na mile to effect skip ho sakta hai.
8. Series ka episode ho to story_profile mein series_id (lowercase, underscore, jaise atharahwaan_musafir), episode_number (1-999), optional series_title aur recurring_character_ids (max 5) do. Recurring characters ke wahi IDs rakho jo pichhle episode mein the. Unka naam, appearance aur voice system series se lock karta hai. Akeli story ho to ye fields mat jodo.
9. JSON dene se pehle har reference, speaker, anchor, evidence aur scene number verify karo.`;

const sound = `Narrator aur timed sound effects ke liye ye format use karo. story_profile, story_bible, dialogue_turns, visual_pool aur shot_plan mat jodo.
Same setting ho to continuity (max 200 characters, max 6 unique settings) exact repeat karo. Same chapter aur setting mein action aage badhe to continue_frame true rakho. Samay ya jagah badle to nayi setting aur false use karo.
Scene 2 mein pehle पन्ना par page_rustle, doosre par paper_flip hai.`;

const cueRules = `Sound rules
directions episode ke top level par hai. Har scene ka ek matching object, same order mein. Scene 2 ka sound directions[1] hai. silent true sirf effects mute karta hai, narration chalti hai. Bina effects ke cues [] rakho.
Har scene mein max 12 cues aur 12 protect words. anchor ek spoken word ho, punctuation hatakar lowercase mein. occurrence us scene mein 1 se count karo. protect mein important spoken words rakho jinke upar effect nahi chahiye.
Built-in kind: glass_clink, light_switch, door_close, clock_tick, page_rustle, footsteps, phone_vibrate, paper_flip ya drawer_slide. Koi aur awaaz chahiye to apna kind (lowercase letters, digits, underscore, 2-32) do aur prompt mein us awaaz ka saaf English description (4-200 characters) likho, jaise scene 1 ka gate_creak. source optional hai: auto, freesound ya elevenlabs. Custom sound na mile to sirf wo effect skip hota hai. offset_ms -1000 se 1000 (negative pehle, positive baad), duration_ms 150-4000, gain_percent 0-100 (60-90 se effect saaf sunai deta hai; 30 se kam lagbhag dab jaata hai). Integers use karo. allow_trim true se protected word se pehle effect chhota ho sakta hai.
Story sounds: jo awaaz kahani ka hissa hai (taali, ghanti, hansi, cheekh, darwaze par dastak) us cue mein room true do. Narrator anchor ke baad rukta hai, sound akela bajta hai, music lagbhag chup ho jata hai, phir narration lautti hai. Anchor us sentence ka aakhri shabd ho. Poore episode mein 2-4 story sounds rakho.
Climax: sabse bade pal ke ek story sound par moment "climax" do (room true ke saath, poore episode mein max 1). Lambi chuppi, music scene ke end tak band, gunj aur kaan mein halki jhanjhanahat. Uske pehle ke chhote sounds (lakdi ki charcharahat, saans) normal cues rakho.
Kirdaar ki hansi, aah, sisakna ya cheekh custom kind se do, jaise neel_laugh aur prompt "Short nasal laugh of a young man". Wahi awaaz baad mein yaad ki tarah lautani ho to wahi kind aur prompt dobara do aur echo true likho (dheemi, dabi hui, gunjti).
Aankh band karke suno: narration jis awaaz ka zikr kare (हँसी, ताली, घंटी, चीख, दस्तक), uska cue usi sentence mein do, warna zikr badlo. Buffer aisi "promised but not heard" jagah dikhata hai.
Final check mein directions count, har anchor ki occurrence aur protect words ko usi scene ki narration se match karo.`;

export function episodeTemplate(mode: "cinematic" | "sound") {
  const cinematic = mode === "cinematic";
  const json = JSON.stringify(cinematic ? example : soundExample, null, 2);
  const inputs = cinematic ? "Originality confirmed (yes/no):\n" : "";
  const prompt = `${instructions}\n\n${cinematic ? cinema : sound}\n\n${cueRules}\n\n${json}\n\nAuthor:\nRights reference:\n${inputs}Meri story:`;
  return { json, prompt, filename: cinematic ? "episode-example.json" : "episode-sound-example.json" };
}
