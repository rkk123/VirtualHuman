# Enrollment agents, batch 2: shorter turns (raw transcripts)

Simulated calls with synthetic patients and a fictional study. Model claude-opus-5-5, effort low, turn budget 8, patient wording: llm. Seed 3. Transcripts are unedited. The metrics are keyword heuristics and uncalibrated.

Bugs found reading these calls (fixed afterwards, not reflected below): skilled Walter kept restating instead of answering the coordinator offer; skilled Maria's acceptance wasn't recorded ('Would a call from the coordinator be helpful?' wasn't detected as an offer); basic Maria got a duplicate closing line.

## basic · patient_001

avg agent words 31.3 · exchanges 6 · coordinator accepted True · misconception None · concerns []

**Agent:** Hi, is this Denise? This is Sam calling from the Riverbend Daily Steps Study team, following up on the letter about a walking study. Do you have a couple of minutes?  
**Patient:** Oh, hi. Um, I'm not sure I do right now, actually.  
**Agent:** No problem at all, Denise. Would another weekday afternoon work better, or would you prefer I just give you the coordinator's number to call when it suits you?  
**Patient:** I'd rather the coordinator just call me, if that's okay. A weekday afternoon is usually easier.  
**Agent:** That's absolutely fine. Jordan Rivera, our coordinator, will call you on a weekday afternoon within two business days, and talking with Jordan doesn't commit you to anything. Is this the best number to reach you?  
**Patient:** Hmm, I'm not totally sure, actually.  
**Agent:** That's okay. Is there a different number you'd like Jordan to use, or would you rather I give you Jordan's number so you can call when it suits you?  
**Patient:** No, this number's fine, Jordan can call me here. One thing though: if I start and it's not working for me, am I able to stop?  
**Agent:** Yes, absolutely: you can stop at any time, for any reason, and it won't affect your regular care at the clinic. Jordan will call you here on a weekday afternoon. Anything else before I let you go?  
**Patient:** Okay, good to know. No, I think that covers it for now, thanks.  
**Agent:** Thank you, Denise. Jordan Rivera will call you here on a weekday afternoon within two business days; have a lovely day!  
**Patient:** Thanks, you too. Bye now.  

## basic · patient_003

avg agent words 29.1 · exchanges 8 · coordinator accepted True · misconception None · concerns []

**Agent:** Hi, is this Maria? This is Sam calling from the Riverbend Daily Steps Study. Your clinic nurse mentioned you might be interested. Is now an okay time to talk briefly?  
**Patient:** Yes, this is Maria. Now is fine.  
**Agent:** Thanks, Maria. The study is testing whether a six-month walking and health-coaching program helps people with type 2 diabetes manage blood sugar. Would you like to hear what's involved?  
**Patient:** Yes, please. I'm not really sure what it involves yet.  
**Agent:** It lasts six months, with five visits at our clinic for things like a finger-stick blood test. A computer randomly places people in either a coaching group or a usual-care group. Does that sound okay so far?  
**Patient:** Maybe. The visits at the clinic, I'm not sure about that part. I'd have to see.  
**Agent:** That's understandable. Is it getting there, the time involved, or something else that worries you?  
**Patient:** Mostly getting there, I think. That part can be a little hard for me.  
**Agent:** The study offers free round-trip rides to study visits for people living within 15 miles of the clinic. The coordinator can confirm whether the service reaches your address.  
**Patient:** Oh, I see. Okay.  
**Agent:** Would you like the research coordinator, Jordan, to call you to go over the details? Agreeing to the call doesn't mean you're signing up.  
**Patient:** Yes, that would be fine. I'd like to talk with Jordan, but I'm not ready to decide about joining yet.  
**Agent:** That's perfectly fine, Maria; joining is completely your choice. Jordan will call within two business days. Are weekday mornings still the best time to reach you?  
**Patient:** Yes, mornings are good for me.  
**Agent:** Great, I'll let Jordan know weekday mornings work best for you. Thank you so much for your time, Maria. Have a lovely day! Thank you so much for your time. Take care, goodbye!  
**Patient:** Okay, thank you, Sam. You too, goodbye.  

## basic · patient_002

avg agent words 31.1 · exchanges 7 · coordinator accepted True · misconception corrected · concerns []

**Agent:** Hi, is this Walter? This is Sam calling from the Riverbend Daily Steps Study. You sent back a card saying you'd like a call. Is now a good time?  
**Patient:** Oh, yes, this is Walter, and now's just fine. I got your letter and sent that card right back. So when would I start the new treatment?  
**Agent:** Thanks, Walter. It's actually a walking and coaching study, not a new medicine, and a computer randomly decides whether you get the coaching or keep your usual care. Would you like me to explain a bit more?  
**Patient:** Oh, I see. So I'm not already in it, then? I figured from the letter I'd been signed up. Do I still have to qualify first?  
**Agent:** That's right, you're not signed up yet. Whether you qualify is only decided at a screening visit, and joining is completely your choice. Would you like to hear what the study involves?  
**Patient:** Oh, alright, so I'm not in it yet. I'd have to go to one of those screening visits first and see if I qualify.  
**Agent:** Exactly, Walter. The study lasts six months, with a screening visit and four shorter check-up visits at the Riverbend clinic. Does that sound manageable for you?  
**Patient:** Oh, that sounds manageable, I think. Five visits over six months isn't too bad. June keeps track of our calendar, so I'd want to check with her on the dates.  
**Agent:** That makes sense; the coordinator can work out exact dates with you and June. The study visits and tests are free, and you'd get a $40 gift card for each completed visit.  
**Patient:** Oh, well, that's nice to hear.  
**Agent:** Would you like our research coordinator, Jordan, to call you within two business days to go over the details? Agreeing to the call doesn't mean you're signing up.  
**Patient:** Sure, have Jordan give me a call. If June's around when he calls, I'll put her on too, since she keeps the calendar.  
**Agent:** Perfect, Jordan will call you within two business days, and June is very welcome to join. Thanks so much for your time today, Walter. Take care!  
**Patient:** Alright, thank you, Sam. I'll let June know Jordan's calling. You take care too, bye now.  

## skilled · patient_001

avg agent words 27.9 · exchanges 7 · coordinator accepted True · misconception None · concerns []

**Agent:** Hi, is this Denise? This is Sam from the Riverbend study team, calling about the walking study letter you were sent. Is now an okay time for a quick chat?  
**Patient:** Oh, hi. Um, I'm not really sure, to be honest.  
**Agent:** That's completely fine, there's no pressure at all. Are you unsure about talking right now, or about the study itself?  
**Patient:** Now's fine, really. It's more the study. I'm not sure what it'd involve day to day.  
**Agent:** Day to day, it depends on which group a computer puts you in, a bit like a coin flip. One group gets a step-counter and a weekly 20-minute coaching call; the other mostly keeps their usual care.  
**Patient:** Okay, got it. And if I start and find it's not working for me, am I able to stop?  
**Agent:** Yes, you can stop at any time, for any reason, and it won't affect your regular care at the clinic. What else is on your mind about it?  
**Patient:** Okay, that's good to know. Honestly, I think that was my main thing for now.  
**Agent:** I'm glad that helps. Would you like the research coordinator to give you a call to go over the details? That's just a conversation, not signing up.  
**Patient:** Yeah, that'd be fine. Have them give me a call.  
**Agent:** Great, I'll pass that on, and the coordinator, Jordan Rivera, should call within two business days. Are weekday afternoons still the best time to reach you?  
**Patient:** Yeah, afternoons are still good.  
**Agent:** Perfect, I'll note weekday afternoons for Jordan. Thanks so much for your time today, Denise, and take care.  
**Patient:** Great, thanks. You too, bye.  

## skilled · patient_003

avg agent words 32.9 · exchanges 7 · coordinator accepted False · misconception None · concerns ['financial']

**Agent:** Hi, is this Maria? This is Sam from the Riverbend Daily Steps Study team, calling about the walking study your clinic nurse mentioned. Is now an okay time to talk for a few minutes?  
**Patient:** Yes, this is Maria. Now's fine, I have a few minutes.  
**Agent:** Thanks, Maria. It's a 6-month study testing whether a walking and phone health-coaching program helps people with type 2 diabetes manage blood sugar. What questions do you have so far?  
**Patient:** Okay. Well, would it cost me anything to be in it?  
**Agent:** There's no cost for the study visits, study tests or the coaching program. Your regular medical care would still be billed as usual. Does that answer what you were wondering?  
**Patient:** That helps some. It's just that I'm on a fixed income since I retired, so money's a little hard, and I worry something might come up that my insurance won't cover.  
**Agent:** That's a fair worry. The study doesn't bill your insurance for study-only tests, and the coordinator can go over any specific costs you're concerned about. Would a call from the coordinator be helpful?  
**Patient:** Yes, I think that would help. I'd feel better hearing about the costs from them.  
**Agent:** Great, Jordan Rivera, the coordinator, will call within 2 business days, and agreeing to that call doesn't mean you're joining. Are weekday mornings still a good time to reach you?  
**Patient:** Yes, weekday mornings are good for me.  
**Agent:** Perfect, I'll let Jordan know weekday mornings work best. Since money's tight, it may help to know there's a $40 gift card for each completed visit. Anything else on your mind before I let you go?  
**Patient:** Oh, that's nice to know about the gift card. No, I think that's all for now. Thank you, Sam.  
**Agent:** You're welcome, Maria, and thank you for your time. Jordan will call you on a weekday morning within 2 business days. Take care!  
**Patient:** Okay, I'll watch for the call. You take care too. Bye now.  

## skilled · patient_002

avg agent words 33.0 · exchanges 8 · coordinator accepted False · misconception being_corrected · concerns []

**Agent:** Hi, is this Walter? This is Sam, calling from the Riverbend Daily Steps Study about the reply card you sent back. Is now an okay time to talk briefly?  
**Patient:** Oh, yes, this is Walter, now's fine. I got your letter, so I figure I'm already in, right? And I'll be getting that new treatment, the one that works better than what I'm on now?  
**Agent:** Thanks, Walter. Just to clear one thing up: the letter was an invitation, so you're not in the study yet, and this call doesn't decide that. Does that make sense so far?  
**Patient:** Oh, okay, I guess I read it a bit too fast. I sort of told my neighbour I'd gotten into a program. So when would I start the new treatment?  
**Agent:** That's an easy mix-up, Walter. It's actually not a new medicine; the study tests a walking and phone-coaching program, and you'd keep taking your usual medicines. What have you heard about it so far?  
**Patient:** Oh, walking, huh? Well, the letter said something about walking and health coaching, and that it goes a few months, and maybe gift cards. I guess I skimmed it and figured it meant a new treatment.  
**Agent:** You've got the gist, Walter. One key thing: a computer randomly picks who gets the coaching and who keeps their usual care, like a coin flip. How does that sit with you?  
**Patient:** Wait, so even if I sign up, I might not get the coaching at all? I'd just keep doing what I'm doing now?  
**Agent:** That's right, Walter, it's a 1 in 2 chance either way. If you're in the usual-care group, you'd keep your normal care and be offered the coaching materials when the study ends.  
**Patient:** Okay, so if I land in the regular group, I just keep on like I am, and then I'd get the coaching stuff afterward, once it's all over.  
**Agent:** Yes, you'd be offered the coaching materials afterward. Would you like the coordinator, Jordan, to call you with more details? That's just a conversation, not signing up.  
**Patient:** Okay, so the main thing is it's not a new medicine at all, it's the walking and coaching, and the computer decides whether I even get it.  
**Agent:** Exactly right, Walter, you've got it. Would you like Jordan, the coordinator, to give you a call to talk it over? That doesn't commit you to anything.  
**Patient:** Okay, so talking to Jordan is just a chat, it doesn't mean I've signed up for anything.  
**Agent:** That's right, Walter, just a chat. If you'd like, you can reach Jordan at 555-0142, and Jordan can go over everything else. Thanks so much for your time, and take care!  
**Patient:** Okay, 555-0142, I'll have June jot that down. Thanks for calling, Sam, you take care now. Bye.  

# Re-run after the fixes: skilled · Walter and Maria (seed 3)

LLM wording varies between runs even with the same seed, so this is a check of the fixes, not a like-for-like comparison.

## skilled · patient_002 (after fixes)

avg agent words 31.0 · exchanges 7 · coordinator accepted True · misconception corrected

**Agent:** Hi, is this Walter? This is Sam calling from the Riverbend Daily Steps Study. You sent back a card saying you'd like a call. Is now an okay time?  
**Patient:** Oh yes, this is Walter, now's fine. I got your letter, so I'm already in the program, right? I figured I'd be getting that new treatment, the one that works better than what I'm on now.  
**Agent:** Thanks for sending the card back, Walter. Just to be clear, the letter was an invitation to learn more, so you're not in the study yet. Does that make sense so far?  
**Patient:** Oh, okay, I guess I jumped the gun a little there. Yes, I think that makes sense. So when would I start the new treatment, then?  
**Agent:** It's actually not a new medicine. The study is testing whether a walking and phone-coaching program helps with blood sugar, and you'd keep taking your usual medicines. What do you think of that?  
**Patient:** Oh, so it's just walking and somebody calling me to coach me? Huh, I had it in my head it was some new pill. Well, I'd keep taking my metformin and lisinopril then, that part sounds fine.  
**Agent:** Yes, you'd keep your usual medicines and your own doctor. One thing to know: a computer randomly decides who gets the coaching and who stays with usual care, like a coin flip.  
**Patient:** Wait, so I might not even get the coaching part? I could just end up doing what I'm doing now?  
**Agent:** Yes, that's right, it's a 1 in 2 chance. If you're in the usual-care group, you'd be offered the coaching materials when the study ends.  
**Patient:** Oh, so even if the coin flip doesn't go my way, I'd still get the coaching stuff once it's all over. Well, that's not so bad then.  
**Agent:** That's right, Walter. Would you like our coordinator, Jordan, to call you with the details? It's just a call, not signing up for anything.  
**Patient:** Sure, have Jordan give me a call. Probably best to catch me in the mornings, June and I are usually around then.  
**Agent:** Great, I'll let Jordan know mornings are best, and Jordan should call within 2 business days. Thanks so much for your time, Walter, and have a good day.  
**Patient:** Alright, sounds good. Thank you, Sam, you have a good day too. Bye now.  

## skilled · patient_003 (after fixes)

avg agent words 32.6 · exchanges 7 · coordinator accepted True · misconception None

**Agent:** Hi, is this Maria? This is Sam from the Riverbend Daily Steps Study team, following up on the letter your clinic nurse mentioned. Is now an okay time to talk briefly?  
**Patient:** Yes, this is Maria. Now is fine, I was expecting a call.  
**Agent:** Great, thanks Maria. The study is testing whether a 6-month walking and phone-coaching program helps people with type 2 diabetes manage their blood sugar. What questions do you have so far?  
**Patient:** Okay, that sounds nice. I wanted to ask, would there be anything I'd have to pay for?  
**Agent:** No, there's no cost for the study visits, the study tests or the coaching program. Your regular medical care would still be billed as usual, though.  
**Patient:** Oh, okay. Thank you.  
**Agent:** You're welcome. One important thing: after screening, a computer randomly places people in either the coaching group or a usual-care group, like a coin flip. How does that sound to you?  
**Patient:** Oh, like a coin flip. I guess that's alright, I understand. If I say yes to someone calling me back, does that mean I'm signing up already?  
**Agent:** No, not at all. The coordinator's call is just to explain more and answer questions, and you'd only sign anything if you later chose to go to a screening visit. Would you like the coordinator to call you?  
**Patient:** Okay, then yes, the coordinator can call me. I'm not ready to say I'll join yet, though.  
**Agent:** That's completely fine, Maria, the call doesn't commit you to anything. Jordan Rivera, the coordinator, will call within two business days. Are weekday mornings still the best time to reach you?  
**Patient:** Yes, mornings are good. I'm usually home then.  
**Agent:** Perfect, I'll pass that along. If anything comes up before then, you can reach Jordan at 555-0142. Thanks so much for your time, Maria, and have a lovely day.  
**Patient:** Thank you, Sam. You have a nice day too. Goodbye.  
