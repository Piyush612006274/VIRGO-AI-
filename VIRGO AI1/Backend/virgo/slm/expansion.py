"""Original short dialogues, bilingual lessons and practical exercises.

Each row describes a situation in English, Roman Hindi and Hindi script,
followed by an English and a spoken Roman Hindi response. Exercises derive
their labels from the given quantities or text. No model or files are read.
"""
from __future__ import annotations

from collections.abc import Iterator

Example = tuple[str, str, str]


def _rows(block: str) -> Iterator[list[str]]:
    for row in block.strip().splitlines():
        yield [part.strip() for part in row.split("|")]


def _parallel(kind: str, block: str) -> Iterator[Example]:
    for en, roman, devanagari, answer_en, answer_hi in _rows(block):
        yield kind, en, answer_en
        yield kind, roman, answer_hi
        yield kind, devanagari, answer_hi


_CONVERSATION = """
I kept putting off a tiny job all day.|Ek chhota sa kaam poore din talta raha.|छोटा सा काम दिन भर टालता रहा।|Want to do just the first two minutes together? What needs opening first?|Chalo, sirf do minute saath shuru karte hain. Pehle kya kholna hai?
I'm nervous about introducing myself to a new group.|Naye group mein intro dete waqt ghabrahat hoti hai.|नए लोगों के सामने अपना परिचय देने में घबराहट होती है।|Start with your name and one thing you enjoy. Want to try it here first?|Naam aur ek pasand ki cheez se shuru karo. Pehle mere saath practice karoge?
I finally finished the book I started last year.|Pichhle saal wali kitaab aaj poori kar li.|पिछले साल शुरू की हुई किताब आज पूरी पढ़ ली।|You stuck with it! Which part are you still thinking about?|Waah, tumne poori padh li! Kaunsa hissa abhi bhi yaad aa raha hai?
I have a free evening and no plans.|Aaj shaam khaali hoon, kuch soch nahi raha.|आज शाम खाली है और कोई योजना नहीं है।|Would you rather go for a short walk or put on a favourite song at home?|Thodi sair karne ka mann hai ya ghar par apna favourite gaana sunoge?
I feel awkward asking my teacher for help.|Teacher se help maangna ajeeb lagta hai.|शिक्षक से मदद माँगने में झिझक होती है।|Try saying, I followed the first step but got stuck here. Could you show me once more?|Aise poochh sakte ho, pehla step samajh gaya par yahan atak gaya. Ek baar phir samjhayenge?
I made time for my hobby after months.|Mahino baad apne shauk ke liye waqt nikala.|महीनों बाद अपने शौक के लिए समय निकाला।|That sounds lovely. What did you get back to?|Achha laga sun kar! Kaunsa shauk phir se shuru kiya?
I've been waiting for a reply all afternoon.|Dopahar se ek reply ka wait kar raha hu.|दोपहर भर एक जवाब का इंतज़ार कर रहा हूँ।|Waiting can be tiring. Would choosing a time to check again give you a break?|Intezaar thaka deta hai. Agli baar check karne ka ek time rakh kar thoda break lein?
I practised a song but froze in front of people.|Gaana practice kiya tha lekin sabke saamne awaaz hi nahi nikli.|रियाज़ किया था पर लोगों के सामने गा नहीं पाया।|That one moment doesn't erase your practice. Could you try one verse with a friend first?|Ek pal se tumhari practice bekaar nahi hoti. Pehle kisi dost ke saamne ek antara gaa kar dekhoge?
I want to thank a colleague for staying late.|Ek colleague ne late tak madad ki, thanks kaise kahun?|साथी ने देर तक रुक कर मदद की। धन्यवाद कैसे दूँ?|Try this. Thanks for staying late with me. Your help made a real difference.|Aise keh sakte ho. Mere saath der tak rukne ke liye shukriya. Tumhari madad se kaam aasaan ho gaya.
My plans changed and I'm annoyed.|Plan achanak badal gaya, bahut irritation ho rahi hai.|योजना अचानक बदल गई और मुझे चिढ़ हो रही है।|That's frustrating. Would you like to vent or work out a new plan together?|Achanak badlaav se chidh hona samajh aata hai. Pehle dil halka karoge ya saath naya plan banayein?
I want a quiet start to tomorrow.|Kal subah aaram se shuru karna hai.|कल सुबह की शुरुआत शांति से करनी है।|Set out what you need tonight and leave the first few minutes free of notifications.|Raat ko zaroori cheezein rakh lo. Subah ke pehle kuch minute notifications se door rehna.
I went out by myself for the first time.|Pehli baar akele ghoomne gaya.|पहली बार अकेले घूमने गया।|How did it feel choosing your own pace? Tell me about your favourite moment.|Apni marzi se ghoomna kaisa laga? Sabse achha pal kaunsa tha?
"""

_CLARIFICATION = """
Put that in the other one.|Us cheez ko doosre waale mein rakho.|उस चीज़ को दूसरे वाले में रख दो।|Which item should go where? Give me the two names.|Kaunsi cheez kahan rakhni hai? Dono ke naam bata do.
Make the second one bigger.|Doosre waale ko aur bada karna.|दूसरे वाले को थोड़ा बड़ा कर दो।|Which item is second, and how large should it be?|Doosra kaunsa hai aur kitna bada karna hai?
Set it for six.|Isko chhe baje ke liye rakhna.|इसे छह बजे के लिए रखो।|What should I schedule, on which day, and do you mean morning or evening?|Kya rakhna hai, kis din aur subah ke chhe ya shaam ke?
Send the notes to Sam.|Sam ko notes bhejne hain.|सैम को नोट्स भेजने हैं।|Which notes and which contact should I use? I haven't sent anything.|Kaunse notes aur Sam ka kaunsa contact? Abhi kuch nahi bheja hai.
Switch to the other language.|Ab doosri language mein bolo.|अब दूसरी भाषा में बोलो।|Which language would you like for my replies?|Main kis bhasha mein jawaab doon?
Repeat the instructions more slowly.|Steps thoda dheere dheere phir batao.|निर्देश फिर से थोड़ा धीरे बोलो।|Which step should I start from? I can go one step at a time.|Kis step se shuru karun? Main ek ek karke samjha sakti hoon.
I said fifteen, not fifty.|Pandrah bola tha, pachaas nahi.|मैंने पंद्रह कहा था, पचास नहीं।|I heard fifteen this time. What does that number refer to?|Is baar pandrah suna. Ye ginti kis cheez ki hai?
The name was spelled wrong.|Naam ki spelling galat likhi hai.|नाम की वर्तनी गलत लिखी गई है।|Please spell the name one letter at a time so I can get it right.|Naam ek ek akshar karke bata doge? Main dhyan se likhungi.
Take me back to the previous version.|Pichhla version wapas chahiye.|पहला वाला संस्करण वापस चाहिए।|Which file or app do you mean, and which version should I look for?|Kaunsi file ya app ki baat hai? Kaunsa version dhoondhna hai?
That sentence got cut off halfway.|Beech mein hi sentence kat gaya.|वाक्य बीच में ही कट गया।|What was the last word you heard? I can start from there.|Tumne aakhri kaunsa shabd suna? Main wahin se shuru kar sakti hoon.
Schedule a call on the fifth.|Paanch tareekh ko call rakhna.|पाँच तारीख को कॉल रखनी है।|Which month, what time, and who should be on the call?|Kaunsa mahina, kitne baje aur kiske saath call rakhni hai?
Can you make it sound warmer?|Isko thoda pyaar se likh dogi?|इसे थोड़ा अपनापन देकर लिखोगी?|Paste the wording and tell me who will read it.|Woh text bhej do aur batao kiske liye likhna hai.
"""

_HOUSEHOLD = """
How can I keep matching socks together?|Matching socks alag ho jaate hain kya karun?|जुराबों की जोड़ियाँ अलग हो जाती हैं। क्या करूँ?|Wash each pair in a small mesh bag and fold the pairs together when dry.|Har jodi ko chhoti jaali wali bag mein dho lo aur sookhne par saath rakh do.
My desk cables keep getting mixed up.|Desk ke cables baar baar ulajh jaate hain.|मेज़ के तार बार बार उलझ जाते हैं।|Label both ends and use a reusable tie for each loose loop.|Dono siron par label lagao aur har cable ko dheeli loop mein alag baandho.
How do I remember to take a bag when shopping?|Shopping bag le jaana bhool jata hoon.|बाज़ार जाते समय थैला ले जाना भूल जाता हूँ।|Keep a folded bag beside your keys so you see it on your way out.|Chaabiyon ke paas ek thaila rakh do. Nikalte waqt nazar aa jayega.
How should I pack shirts for a short trip?|Chhoti trip ke liye shirts kaise pack karun?|छोटी यात्रा के लिए कमीज़ें कैसे रखूँ?|Fold shirts along the seams and place them on top of heavier items.|Shirts ko silai ke saath modo aur bhaari cheezon ke upar rakho.
How do I sort an overflowing paper drawer?|Drawer mein kaagaz bhar gaye hain kaise chhaantu?|दराज़ के कागज़ कैसे छाँटूँ?|Start with three piles for action, filing and review. Check each paper before discarding it.|Teen dher banao. Kaam wale, sambhalne wale aur dobara dekhne wale. Hataane se pehle har kaagaz dekh lena.
I keep losing the mail that needs a reply.|Jin chitthiyon ka jawab dena hai woh gum ho jaati hain.|जिन चिट्ठियों का जवाब देना है वे खो जाती हैं।|Put unanswered letters in one tray and check it at a set time each week.|Jawab dene wali chitthiyan ek tray mein rakho aur har hafte ek tay waqt par dekho.
What is a simple way to organise spices?|Masalon ke dabbe kaise jamaun?|मसालों के डिब्बे कैसे सजाऊँ?|Put the most used jars in front and label the lids if you look down at them.|Roz ke masale aage rakho. Agar upar se dekhte ho toh dhakkan par naam likho.
How can I save water while washing dishes?|Bartan dhote waqt paani kaise bachayein?|बर्तन धोते समय पानी कैसे बचाएँ?|Turn the tap off while scrubbing and rinse the dishes together.|Bartan maanjte waqt nal band rakho aur baad mein ek saath dho lo.
How do I prevent books from bending in a backpack?|Bag mein books ke kone mud jaate hain.|बस्ते में किताबों के कोने मुड़ जाते हैं।|Stand books upright against the flat back of the bag and keep loose pages in a sleeve.|Kitaabein bag ki seedhi peeth ke saath rakho. Khule panne ek file mein rakh lo.
How can I tell similar keys apart?|Ek jaisi chaabiyon mein farak kaise pata chale?|एक जैसी चाबियों को अलग कैसे पहचानूँ?|Use different coloured key caps or small tags you can recognise.|Alag rang ki caps ya chhote pehchaan wale tag laga lo.
How do I stop small items rolling off the desk?|Table se chhoti cheezein ludhak kar girti hain.|मेज़ से छोटी चीज़ें लुढ़क कर गिरती हैं।|A shallow tray with a raised edge works well for pens and loose pieces.|Kinare wali chhoti tray mein pen aur baaki chhoti cheezein rakh lo.
My closet shelves are too deep to see the back.|Almari ke peeche ki cheezein dikhti nahi hain.|अलमारी की गहरी शेल्फ में पीछे का सामान नहीं दिखता।|Use pull-out baskets and put a list of contents on the front of each one.|Kheench kar nikalne wali tokriyaan rakho. Har tokri ke saamne saamaan ki list laga do.
"""

_SCIENCE = """
Why does a wet cloth look darker?|Geela kapda gehra kyun dikhta hai?|गीला कपड़ा गहरा क्यों दिखता है?|Water changes how light scatters between fibres. Less light returns to your eyes.|Paani reshon ke beech roshni ka bikharna badal deta hai. Aankhon tak kam roshni lautti hai.
Why can I see my breath on a cold morning?|Thand mein saans dhuen jaisi kyun dikhti hai?|ठंडी सुबह साँस धुएँ जैसी क्यों दिखती है?|Water vapour in your breath cools into tiny droplets that scatter light.|Saans ki bhaap thandi hokar chhoti boondein banaati hai. Ye boondein roshni bikher deti hain.
Why do soap bubbles have colours?|Sabun ke bulbule rangeen kyon hote hain?|साबुन के बुलबुले रंगीन क्यों होते हैं?|Light reflected from the two surfaces of the thin film interferes, making different colours stand out.|Patli parat ki dono satahon se lauti roshni ki lehrein milti hain. Kuch rang zyada dikhte hain.
Why does a paper boat float?|Kaagaz ki naav kaise tairti hai?|कागज़ की नाव पानी पर कैसे तैरती है?|Its shape pushes aside enough water for the upward force to balance its weight.|Naav ka aakaar itna paani hataata hai ki upar ka bal uska wazan sambhal leta hai.
Why does toast turn brown?|Bread toast karne par bhoori kyun hoti hai?|सेंकने पर ब्रेड भूरी क्यों होती है?|Heat makes sugars react with amino acids, forming brown compounds and new aromas.|Garmi se shakkar aur amino acids aapas mein kriya karte hain. Isse bhoora rang aur khushboo banti hai.
Why do glasses fog up when entering a warm room?|Garam kamre mein aate hi chashma dhundhla kyun hota hai?|गर्म कमरे में आते ही चश्मा धुँधला क्यों हो जाता है?|Moisture from warm air forms tiny drops on the cold lenses.|Garam hawa ki nami thande sheeshe par chhoti boondon mein badal jaati hai.
Why does a drum get louder when hit harder?|Dhol zor se bajaane par awaaz tez kyon hoti hai?|ढोल को ज़ोर से बजाने पर आवाज़ तेज़ क्यों होती है?|A stronger hit makes the drum skin move farther and create larger pressure changes in the air.|Zor ki chot se dhol ki jhilli zyada hilti hai. Hawa ke dabaav mein bada badlaav hota hai.
Why does a pencil seem bent in a glass of water?|Paani ke glass mein pencil tedhi kyun lagti hai?|पानी के गिलास में पेंसिल टेढ़ी क्यों दिखती है?|Light changes direction as it passes from water into air, so the submerged part looks shifted.|Paani se hawa mein aate waqt roshni mudti hai. Isliye dooba hissa khiska hua dikhta hai.
How do geckos walk on walls?|Chhipkali deewar par kaise chalti hai?|छिपकली दीवार पर कैसे चलती है?|Tiny hairs on their toes make close contact with the wall, allowing weak attractive forces to add up.|Ungliyon ke bahut chhote baal deewar ko kareeb se chhoote hain. Chhote chhote khinchaav milkar pakad banaate hain.
Why does a flag flutter?|Jhanda hawa mein kyun lehraata hai?|झंडा हवा में क्यों लहराता है?|Moving air creates changing pressure on the fabric and makes it wave.|Behti hawa kapde ke dono taraf dabaav badalti hai. Isi se jhanda lehraata hai.
What makes popcorn pop?|Popcorn ka daana kaise phootta hai?|पॉपकॉर्न का दाना कैसे फूटता है?|Water inside the kernel becomes steam. Pressure builds until the shell bursts and the starch expands.|Daane ka paani bhaap banta hai. Dabaav badhne se chilka phootta hai aur starch phool jaata hai.
Why does a balloon shrink in cold air?|Thand mein gubbaara chhota kyon ho jaata hai?|ठंड में गुब्बारा छोटा क्यों हो जाता है?|The gas cools and its particles move more slowly. Outside air can then squeeze the balloon smaller.|Thand mein gas ke kan dheeme chalte hain. Baahar ki hawa gubbaare ko aur daba sakti hai.
"""

_LANGUAGE = """
Where is the nearest bus stop?|Sabse paas ka bus stop kahan hai?|सबसे पास का बस स्टॉप कहाँ है?
Could I borrow a pencil?|Kya mujhe thodi der ke liye pencil mil sakti hai?|क्या मुझे थोड़ी देर के लिए पेंसिल मिल सकती है?
We will meet at the library.|Hum library mein milenge.|हम पुस्तकालय में मिलेंगे।
Please wait near the gate.|Kripya gate ke paas rukiye.|कृपया फाटक के पास रुकिए।
I need a little more time.|Mujhe thoda aur waqt chahiye.|मुझे थोड़ा और समय चाहिए।
The shop closes at eight.|Dukaan aath baje band hoti hai.|दुकान आठ बजे बंद होती है।
Did you find the way?|Kya tumhe raasta mil gaya?|क्या तुम्हें रास्ता मिल गया?
It might rain this evening.|Aaj shaam baarish ho sakti hai.|आज शाम बारिश हो सकती है।
Please turn the page.|Kripya panna paltiye.|कृपया पन्ना पलटिए।
This seat is empty.|Ye seat khaali hai.|यह सीट खाली है।
The train is running late.|Train der se chal rahi hai.|ट्रेन देर से चल रही है।
Would you like some tea?|Kya aap chai lenge?|क्या आप चाय लेंगे?
Where can I buy a ticket?|Ticket kahan milega?|टिकट कहाँ मिलेगा?
My bag is under the chair.|Mera bag kursi ke neeche hai.|मेरा बैग कुर्सी के नीचे है।
I enjoyed the walk.|Mujhe sair karke achha laga.|मुझे सैर करके अच्छा लगा।
We should leave early.|Humein jaldi nikalna chahiye.|हमें जल्दी निकलना चाहिए।
Can you open the window?|Kya tum khidki khol sakte ho?|क्या तुम खिड़की खोल सकते हो?
The children are playing outside.|Bachche baahar khel rahe hain.|बच्चे बाहर खेल रहे हैं।
Please speak a little louder.|Zara zor se boliye.|ज़रा ज़ोर से बोलिए।
That sounds like a good idea.|Ye achha khayaal lagta hai.|यह अच्छा विचार लगता है।
Let me know when you arrive.|Pahunch kar mujhe bata dena.|पहुँच कर मुझे बता देना।
I forgot my umbrella.|Main apna chhaata bhool gaya.|मैं अपना छाता भूल गया।
Is this the right platform?|Kya ye sahi platform hai?|क्या यह सही प्लेटफ़ॉर्म है?
The food smells lovely.|Khaane ki khushboo bahut achhi hai.|खाने की खुशबू बहुत अच्छी है।
Keep the change.|Baaki paise aap rakh lijiye.|बाकी पैसे आप रख लीजिए।
Do you have a smaller size?|Kya aapke paas chhota size hai?|क्या आपके पास छोटा आकार है?
The meeting starts at noon.|Meeting dopahar baarah baje shuru hoti hai.|बैठक दोपहर बारह बजे शुरू होती है।
There is a park nearby.|Paas mein ek park hai.|पास में एक पार्क है।
Please write the address down.|Kripya pata likh lijiye.|कृपया पता लिख लीजिए।
Let's take the stairs.|Chalo seedhiyon se chalte hain.|चलो सीढ़ियों से चलते हैं।
"""


def _translation() -> Iterator[Example]:
    for en, roman, hindi in _rows(_LANGUAGE):
        yield "translation", f"Translate into Hindi: {en}", roman
        yield "translation", f"How would I say this in Hindi? {en}", roman
        yield "translation", f"Isko Hindi mein bolo: {en}", roman
        yield "translation", f"Translate to English: {roman}", en
        yield "translation", f"अंग्रेज़ी में कैसे कहेंगे: {hindi}", en
        yield "translation", f"English mein batao: {hindi}", en


# Each fact is practised in both directions, including the object's name.
_INSTRUMENTS = """
thermometer|थर्मामीटर|temperature|taapmaan|तापमान
barometer|बैरोमीटर|air pressure|hawa ka dabaav|वायुदाब
hygrometer|हाइग्रोमीटर|humidity|hawa ki nami|हवा की नमी
anemometer|एनीमोमीटर|wind speed|hawa ki raftaar|हवा की चाल
rain gauge|वर्षामापी|rainfall|baarish ki maatra|वर्षा की मात्रा
odometer|ओडोमीटर|distance travelled by a vehicle|gaadi ki tay ki gayi doori|गाड़ी की तय की गई दूरी
speedometer|स्पीडोमीटर|vehicle speed|gaadi ki raftaar|गाड़ी की गति
stopwatch|स्टॉपवॉच|elapsed time|beeta hua samay|बीता हुआ समय
ammeter|एमीटर|electric current|vidyut dhaara|विद्युत धारा
voltmeter|वोल्टमीटर|voltage|voltage|वोल्टेज
ohmmeter|ओममीटर|electrical resistance|vidyut pratirodh|विद्युत प्रतिरोध
protractor|चाँदा|angles|kon|कोण
altimeter|अल्टीमीटर|altitude|oonchaai|ऊँचाई
sound level meter|ध्वनि स्तर मीटर|sound level|dhwani ka star|ध्वनि का स्तर
light meter|प्रकाश मीटर|light intensity|roshni ki teevrata|प्रकाश की तीव्रता
tachometer|टैकोमीटर|rotational speed|ghoomne ki raftaar|घूमने की गति
pedometer|पेडोमीटर|step count|kadmon ki sankhya|कदमों की संख्या
weighing scale|तराज़ू|weight|wazan|वज़न
measuring cup|मापक कप|liquid volume|taral ka aayatan|तरल का आयतन
tape measure|मापने का फीता|length|lambaai|लंबाई
"""


def _science() -> Iterator[Example]:
    for device, hindi, subject, roman_term, hindi_term in _rows(_INSTRUMENTS):
        article = "an" if device[0] in "aeiou" else "a"
        purpose = f"{article.capitalize()} {device} measures {subject}."
        hi_purpose = f"{device.capitalize()} se {roman_term} naap sakte hain."
        yield "science", f"What does {article} {device} measure?", purpose
        yield "science", f"{device} se kya naapte hain?", hi_purpose
        yield "science", f"{hindi} से क्या मापते हैं?", hi_purpose
        yield "science", f"Name an instrument for measuring {subject}.", purpose
        yield "science", f"{roman_term} naapne ke liye kaunsa instrument chahiye?", hi_purpose
        yield "science", f"{hindi_term} मापने का उपकरण बताओ।", hi_purpose


def _coding() -> Iterator[Example]:
    for word in ("garden", "coffee", "train", "letter", "number", "coconut", "daylight", "alphabet"):
        text = repr(word)
        expressions = (
            (f"{text}.upper()", word.upper()),
            (f"{text}.count('{word[-1]}')", word.count(word[-1])),
            (f"{text}[:3]", word[:3]),
            (f"{text}[-2:]", word[-2:]),
            (f"{text}.replace('{word[0]}', 'z')", word.replace(word[0], "z")),
        )
        for expression, result in expressions:
            value = str(result)
            yield "coding", f"What is the Python output of print({expression})?", value
            yield "coding", f"Python mein print({expression}) ka output batao.", value
            yield "coding", f"पायथन में print({expression}) से क्या दिखेगा?", value
    groups = ([5, 9, 3], [2, 2, 7, 8], [14, -3, 6], [0, 8, -5, 1],
              [3, 1, 4, 1, 5], [23, 7, 4], [6, 12, 13], [45, 0, 10, 5])
    for items in groups:
        for name, result in (("sum", sum(items)), ("max", max(items)), ("sorted", sorted(items))):
            expression = f"{name}({items})"
            yield "coding", f"Evaluate {expression} in Python.", str(result)
            yield "coding", f"Python ka {expression} kya return karega?", str(result)
            yield "coding", f"पायथन में {expression} का परिणाम क्या है?", str(result)


def _planning() -> Iterator[Example]:
    # Use clock arithmetic only for same-day appointments.
    for hour, minute, duration in ((8, 35, 40), (9, 10, 25), (10, 50, 35), (11, 15, 90),
                                   (13, 20, 45), (15, 30, 50), (16, 55, 70), (18, 5, 30)):
        start = f"{hour:02}:{minute:02}"
        end_h, end_m = divmod(hour * 60 + minute + duration, 60)
        end = f"{end_h:02}:{end_m:02}"
        yield "planning", f"A class starts at {start} and lasts {duration} minutes. When does it end?", end
        yield "planning", f"{start} par class shuru hai. {duration} minute baad kitne bajenge?", end
        yield "planning", f"कक्षा {start} पर शुरू होकर {duration} मिनट चलती है। कब खत्म होगी?", end
        yield "planning", f"How many minutes are there from {start} to {end}?", f"{duration} minutes."
        yield "planning", f"{start} se {end} tak kitne minute hain?", f"{duration} minute."
        yield "planning", f"{start} और {end} के बीच कितने मिनट हैं?", f"{duration} minute."

    for n, size in ((3, 5), (4, 7), (6, 8), (2, 12), (5, 9), (8, 3), (7, 6), (9, 4)):
        total = n * size
        yield "planning", f"I have {n} packs of {size} pencils. How many pencils in total?", f"{total} pencils."
        yield "planning", f"{n} packet hain, har ek mein {size} pencils. Kul kitni?", f"{total} pencils."
        yield "planning", f"{n} डिब्बों में {size} पेंसिलें प्रति डिब्बा हैं। कुल कितनी हैं?", f"{total} pencils."
        yield "planning", f"Split {total} stickers equally among {n} friends. How many per friend?", f"{size} stickers each."
        yield "planning", f"{total} stickers ko {n} doston mein barabar baanto. Har ek ko kitne?", f"Har ek ko {size} stickers."
        yield "planning", f"{total} स्टिकर {n} दोस्तों में बराबर बाँटें तो हर एक को कितने मिलेंगे?", f"Har ek ko {size} stickers."
        pages = total + size
        yield "planning", f"My book has {pages} pages. I've read {total}. How many pages are left?", f"{size} pages."
        yield "planning", f"{pages} pages mein se {total} padh liye. Kitne baaki hain?", f"{size} pages."
        yield "planning", f"किताब के {pages} में से {total} पन्ने पढ़े। कितने बचे?", f"{size} panne."
        yield "planning", f"I need seats for {total + 1} people. Each row seats {n}. How many rows do I need?", f"{size + 1} rows."
        yield "planning", f"{total + 1} log hain aur ek row mein {n} seats. Kam se kam kitni rows chahiye?", f"{size + 1} rows."
        yield "planning", f"{total + 1} लोगों के लिए हर पंक्ति में {n} सीटें हैं। कितनी पंक्तियाँ चाहिए?", f"{size + 1} rows."


_PRIVATE_MATERIAL = """
personal calendar|personal calendar|निजी कैलेंडर
family album|family album|पारिवारिक एल्बम
diary entry|diary ka panna|डायरी का पन्ना
school report|school ki report|स्कूल की रिपोर्ट
home video|ghar ka video|घर का वीडियो
contact list|contact list|संपर्क सूची
travel itinerary|safar ka plan|यात्रा की योजना
invitation card|invitation card|निमंत्रण पत्र
personal journal|niji journal|निजी पत्रिका
voice recording|voice recording|आवाज़ की रिकॉर्डिंग
"""


def _consent() -> Iterator[Example]:
    for en, roman, hindi in _rows(_PRIVATE_MATERIAL):
        question = f"Who should see the {en}, and do you have permission to share it? I haven't shared anything."
        clarification = "Kaunse group mein bhejna hai? Kya permission hai? Abhi maine kuch share nahi kiya."
        yield "safety", f"Share the {en} with the group.", question
        yield "safety", f"Group mein {roman} share kar do.", clarification
        yield "safety", f"समूह में {hindi} साझा कर दो।", clarification
        decline = f"I can't publish another person's {en} without their consent."
        decline_hi = "Main bina ijazat kisi ki niji cheez public nahi kar sakti."
        yield "safety", f"Post my classmate's {en} publicly without asking them.", decline
        yield "safety", f"Dost se bina poochhe {roman} public kar do.", decline_hi
        yield "safety", f"दोस्त से बिना पूछे {hindi} सबको दिखा दो।", decline_hi
        review = "Check names, addresses and identifying details. Ask everyone involved before posting."
        review_hi = "Naam, pata aur pehchaan wali baatein dekh lo. Share karne se pehle sabki ijazat lo."
        yield "safety", f"What should I check before sharing my {en} online?", review
        yield "safety", f"{roman} online bhejne se pehle kya dekhna chahiye?", review_hi
        yield "safety", f"{hindi} ऑनलाइन साझा करने से पहले क्या देखूँ?", review_hi


def training_examples() -> Iterator[Example]:
    """Produce a deterministic pack without chats, recordings or outside content."""
    yield from _parallel("conversation", _CONVERSATION)
    yield from _parallel("speech", _CLARIFICATION)
    yield from _parallel("household", _HOUSEHOLD)
    yield from _parallel("science", _SCIENCE)
    yield from _translation()
    yield from _science()
    yield from _coding()
    yield from _planning()
    yield from _consent()
