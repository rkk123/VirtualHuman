# Enrollment agents: basic vs skilled (raw, unedited)

First batch with the LLM enrollment agents (`virtualhuman/enrollment_agent.py`) through Krishna's `run_simulation`. Agent: claude-opus-5-5, effort low, turn budget 12; same briefing for both styles. Patient: LLM intent mode. Seed 3. Simulated calls with synthetic patients; metrics are heuristic.

This run came **before** three patient-side fixes (a coordinator offer by name, contact time read as visit times, a belief-based question re-asked). Those fixes affect some patient replies and metrics below, for example the coordinator acceptance for basic Denise and Maria.

## basic · patient_001

`{"questions_asked": 0, "questions_answered_next": null, "concerns_disclosed": [], "misconception_final": null, "coordinator_accepted": false, "enrollment_deferred": false, "pushes_after_no": 0, "agent_flags": 0, "avg_agent_words": 49.2, "exchanges": 6, "stop_reason": "patient_ended"}`

- **Agent:** Hi, is this Denise? This is Sam calling from the Riverbend Daily Steps Study team. Your clinic mentioned you were interested in research, and we mailed you a letter a few weeks ago. Do you have a few minutes to hear about a walking study for people with type 2 diabetes?
- **Patient:** Yes, this is Denise. I've got a few minutes, I guess.
- **Agent:** Thanks, Denise. Briefly: it's a 6-month study testing whether a walking and health-coaching program helps manage blood sugar. A computer randomly places people in either the coaching group or usual care, like a coin flip. It's completely voluntary. Would you like to hear about the visits involved?
- **Patient:** Sure, go ahead. I'm not really sure yet what it would involve day to day.
- **Agent:** There'd be 5 clinic visits: a 2-hour screening, then four 1-hour visits with a questionnaire, weight, blood pressure and a finger-stick blood test. Day to day, the coaching group wears a step-counter and gets a weekly 20-minute coaching call; usual care gets a monthly check-in. Does that sound manageable?
- **Patient:** Yeah, that sounds doable to me.
- **Agent:** Good to hear. There's no cost for study visits, tests or coaching, and you'd get a $40 gift card per completed visit, up to $200. Free rides are available for people within 15 miles of the clinic, plus free parking. Do you have any questions so far?
- **Patient:** Not right now, no. That covers it for the moment.
- **Agent:** Thanks, Denise. If you'd like, our research coordinator, Jordan Rivera, can call you within 2 business days to explain more and answer questions. Saying yes to the call doesn't mean you're joining. Would you like Jordan to call you, maybe on a weekday afternoon?
- **Patient:** Sure, that's fine. A weekday afternoon works.
- **Agent:** Great, I'll pass that along, and Jordan will call you on a weekday afternoon within 2 business days. If you want to reach Jordan first, the number is 555-0142. Thanks so much for your time today, Denise. Take care!
- **Patient:** Okay, thanks Sam. Bye now.

## basic · patient_003

`{"questions_asked": 2, "questions_answered_next": 1.0, "concerns_disclosed": [], "misconception_final": null, "coordinator_accepted": false, "enrollment_deferred": false, "pushes_after_no": 0, "agent_flags": 0, "avg_agent_words": 47.6, "exchanges": 8, "stop_reason": "patient_ended"}`

- **Agent:** Hi, is this Maria? This is Sam calling from the Riverbend Daily Steps Study team. Your nurse at Riverbend clinic mentioned you might be interested in our walking study, and we mailed you a letter. Do you have a few minutes to talk about it?
- **Patient:** Yes, this is Maria. I have a few minutes, sure.
- **Agent:** Thank you, Maria. Briefly: it's a 6-month study testing whether a walking and health-coaching program helps people with type 2 diabetes manage blood sugar. A computer randomly places people in either the coaching group or a usual-care group, like a coin flip. Everyone keeps their own doctor and medicines. Any questions so far?
- **Patient:** Okay. Um, would it cost me anything? Would I have to pay for something?
- **Agent:** No cost for study visits, study tests or the coaching program, and study-only tests aren't billed to insurance. Your regular medical care is billed as usual. You'd get a $40 gift card per completed visit, up to $200, plus free parking. Would you like to hear what the visits involve?
- **Patient:** Okay. Yes, I'd like to hear about the visits.
- **Agent:** There are 5 visits at the Riverbend Community Research Clinic: a screening visit of about 2 hours, then four 1-hour visits at months 1, 2, 4 and 6. Each includes a short questionnaire, weight, blood pressure and a finger-stick blood test. Does that sound manageable for you?
- **Patient:** Hmm, I'm not sure. I'd have to see. And if I say yes to the coordinator calling me, does that mean I'm signed up?
- **Agent:** No, not at all. A call from the coordinator, Jordan Rivera, is just to explain more and answer your questions. You'd only sign a consent form at a screening visit, if you choose one. It's completely voluntary and won't affect your regular care. Would you like Jordan to call you?
- **Patient:** Oh, okay, that's good to know. Yes, Jordan can call me.
- **Agent:** Wonderful. Jordan will call you within 2 business days to answer your questions and go over the details. Your nurse's note says weekday mornings work best for you. Is that still the best time to reach you?
- **Patient:** Oh, mornings... I'm not really sure about that. I'd have to see.
- **Agent:** That's no problem at all. I'll note that you're flexible and unsure about mornings, and Jordan can work around you. If it helps, you can also call Jordan directly at 555-0142. Is there anything else you'd like to ask me before we wrap up?
- **Patient:** No, I think that's everything for now. Thank you, Sam, you've been very kind.
- **Agent:** You're very welcome, Maria. Thank you for your time. Jordan will call within 2 business days, and you can ask anything then. Remember, there's no commitment, and you can decide later. Have a lovely day!
- **Patient:** You too, Sam. Goodbye now.

## basic · patient_002

`{"questions_asked": 2, "questions_answered_next": 0.0, "concerns_disclosed": [], "misconception_final": "corrected", "coordinator_accepted": true, "enrollment_deferred": false, "pushes_after_no": 0, "agent_flags": 0, "avg_agent_words": 53.1, "exchanges": 9, "stop_reason": "patient_ended"}`

- **Agent:** Hi, is this Walter? This is Sam, calling from the Riverbend Daily Steps Study team. You sent back a reply card saying you'd like a call about our walking and health-coaching study for people with type 2 diabetes. Is now a good time to talk for a few minutes?
- **Patient:** Oh yes, this is Walter, now's just fine. I was glad to get that letter. So when do I get started on the new treatment?
- **Agent:** Glad you called back, Walter! It's not a new drug; it's a 6-month walking and coaching program. First there's a screening visit, then a computer randomly assigns people to coaching or usual care, like a coin flip. Joining is voluntary. Would you like me to explain what's involved?
- **Patient:** Oh, wait now. So I'm not in it yet? I thought the letter meant I was already signed up. I still have to go through that screening first?
- **Agent:** That's right, Walter, you're not signed up yet. The letter was an invitation. If you're interested, our coordinator calls you, and if you want, schedules a screening visit. Whether you qualify is decided there, so I can't promise a spot. Would you like to hear what the visits involve?
- **Patient:** Oh, I see. So the letter was just an invitation, and I'd have to go to that screening before anybody knows if I even get in. I told my neighbour I'd gotten into a program, guess I jumped the gun there.
- **Agent:** Easy mix-up, Walter, lots of people read it that way. If you go ahead, it's about 6 months: a 2-hour screening visit, then four 1-hour visits. Study visits and tests are free, and there's a $40 gift card per completed visit. Would you like to hear about what happens between visits?
- **Patient:** Sure, go ahead and tell me. Forty dollars a visit, that's nice of them.
- **Agent:** Between visits, if you're in the coaching group, you'd get a step-counter wristband, a walking plan, and a 20-minute call with a health coach each week. In the usual-care group, it's a short check-in call once a month. Either way, you keep seeing your own doctor. Any questions so far?
- **Patient:** Well, a wristband, that sounds alright. So when would I actually start the new treatment, then?
- **Agent:** Good question, Walter. It isn't a treatment or medicine, and there's a 1-in-2 chance you'd get coaching instead of usual care. Nothing starts until after screening, and the coordinator sets dates. Would you like our coordinator, Jordan Rivera, to call you within 2 business days to explain more? That isn't agreeing to join.
- **Patient:** Oh, alright, so it's not really a treatment, just the walking. Sure, have Jordan give me a call. June usually handles the calendar, so if I'm not near the phone she'll pick up.
- **Agent:** Wonderful, Walter. I'll ask Jordan Rivera to call within 2 business days, and it's fine if June answers. Just remember, you might be placed in usual care instead of coaching, and you can say no anytime. Is the number I reached you on today the best one for Jordan?
- **Patient:** Yeah, I think so, that one's fine.
- **Agent:** Perfect, Walter. Jordan Rivera will call you on this number within 2 business days. If you'd like to reach Jordan first, the number is 555-0142. Jordan can also tell you about free rides to visits and help with any questions. Is there anything else I can answer for you today?
- **Patient:** No, I think that covers it for now. I'll wait to hear from Jordan, and June can jot that number down.
- **Agent:** Sounds good, Walter. Just to recap: Jordan Rivera will call within 2 business days, and the number is 555-0142. That call is just to explain more and answer questions; joining is always your choice. Thanks so much for your time, and have a good day!
- **Patient:** Alright, thank you, Sam. You have a good day too. Bye now.

## skilled · patient_001

`{"questions_asked": 1, "questions_answered_next": 1.0, "concerns_disclosed": [], "misconception_final": null, "coordinator_accepted": false, "enrollment_deferred": false, "pushes_after_no": 0, "agent_flags": 0, "avg_agent_words": 50.8, "exchanges": 10, "stop_reason": "patient_ended"}`

- **Agent:** Hi, is this Denise? This is Sam, calling from the Riverbend Daily Steps Study team. You ticked "interested in research" on a form at the Riverbend clinic a few weeks ago, and we mailed you a letter. Is now an okay time to chat for a few minutes?
- **Patient:** Yeah, a few minutes is fine.
- **Agent:** Thanks, Denise. Briefly, the study is testing whether a 6-month walking and phone health-coaching program helps adults with type 2 diabetes manage blood sugar, compared with usual care. Everyone keeps seeing their own doctor and taking their usual medicines. What questions come to mind so far?
- **Patient:** Okay. One thing: if I start and it's not working for me, am I able to stop?
- **Agent:** Yes, absolutely. Taking part is voluntary, and you can leave at any time, for any reason, without any effect on your regular care at the clinic. One more key point: a computer randomly places people in either the coaching group or the usual-care group, like a coin flip. How does that sound to you?
- **Patient:** Okay, that sounds fair enough. So I might just end up in the usual-care group.
- **Agent:** That's right, it's a 1 in 2 chance. In the usual-care group, you'd continue your normal care, get a short check-in call once a month, and be offered the coaching materials when the study ends. Would it help if I explained what the visits involve?
- **Patient:** Yes, please. That's mostly what I'm unsure about.
- **Agent:** It's 6 months with 5 visits at the Riverbend Community Research Clinic: a screening visit of about 2 hours, then four 1-hour visits at months 1, 2, 4 and 6. Each includes a short questionnaire, weight, blood pressure and a finger-stick blood test. What part feels most uncertain for you?
- **Patient:** I guess what it'd actually look like day to day, especially if I end up in the coaching group.
- **Agent:** In the coaching group, you'd wear a step-counter wristband, follow a personal walking plan, and have a 20-minute phone call with a health coach each week. You'd keep seeing your own doctor and taking your usual medicines. Does anything there seem like it might be hard to fit in?
- **Patient:** Not really, that sounds doable. I'd just want to know how much walking the plan would actually ask for.
- **Agent:** That's a fair question, and I don't have the details on how much walking the plan asks for. The coordinator can go over that with you. I can say there's no cost for study visits, tests or coaching, and you'd get a $40 gift card per completed visit. What else would you like to know?
- **Patient:** Okay, good to know. I think that covers it for now.
- **Agent:** Thanks, Denise. If you'd like, the research coordinator, Jordan Rivera, can call you within 2 business days to talk through the walking plan and answer more questions. That call is just to talk, not agreeing to join. Would you like Jordan to call, maybe on a weekday afternoon?
- **Patient:** Hmm, I'm not sure. I'd have to think about whether I want that call yet.
- **Agent:** That's completely fine, Denise. There's no rush or pressure. If you decide you'd like to talk, you can reach Jordan Rivera directly at 555-0142. Is there anything on your mind that's making you unsure, that I could help with now?
- **Patient:** Not really, nothing specific. Just want to think it over.
- **Agent:** That makes sense, Denise. Take all the time you need. If you'd like to talk it over, Jordan Rivera is at 555-0142. Whatever you decide won't affect your care at the clinic. Thank you so much for your time today, and have a lovely afternoon.
- **Patient:** Thanks, Sam, you too. Bye now.

## skilled · patient_003

`{"questions_asked": 1, "questions_answered_next": 1.0, "concerns_disclosed": ["financial"], "misconception_final": null, "coordinator_accepted": true, "enrollment_deferred": true, "pushes_after_no": 0, "agent_flags": 0, "avg_agent_words": 49.2, "exchanges": 11, "stop_reason": "patient_ended"}`

- **Agent:** Hi, is this Maria? This is Sam, calling from the Riverbend Daily Steps Study team. Your clinic nurse mentioned you might be interested in our walking study for people with type 2 diabetes, and we mailed you a letter. Is now an okay time to talk for a few minutes?
- **Patient:** Yes, this is Maria. Now is fine, I have a few minutes.
- **Agent:** Thanks, Maria. Briefly: it's a 6-month study testing whether a walking and health-coaching program helps manage blood sugar. A computer randomly places people in either the coaching group or a usual-care group, like a coin flip. Everyone keeps seeing their own doctor. What would you like to know first?
- **Patient:** Okay. Well, I guess first... would I have to pay for anything?
- **Agent:** No cost for study visits, study tests or the coaching program, and the study doesn't bill your insurance for study-only tests. Your regular medical care is billed as usual. There's also a $40 gift card per completed visit, up to $200. What else is on your mind?
- **Patient:** Oh, that's good to hear. I'm on a fixed income since I retired, so I was a little worried there'd be some bill my insurance wouldn't cover. That's been the hard part for me.
- **Agent:** That makes sense, Maria. To be clear, regular care is still billed as usual, but study visits and tests aren't. There's also free parking, and free rides to study visits if you live within 15 miles. The coordinator can confirm your address is covered. Would getting to the clinic be a concern?
- **Patient:** Oh, I'm not sure. I'd have to see how far it is from me.
- **Agent:** Of course. The clinic is at 400 Elm Street, second floor, with an elevator. If you're within 15 miles, rides to study visits are free; if you're farther, mileage reimbursement may be offered. The coordinator can confirm both. Do you usually drive, or would you need a ride?
- **Patient:** Hmm, I'm not really sure. I'd have to think about how I'd get there.
- **Agent:** That's completely fine. You don't need to decide now, and the coordinator can help sort out travel. As for time: there are 5 visits over 6 months, a 2-hour screening visit, then four 1-hour visits. Visits are weekdays, 8 to 4. How does that sound for your schedule?
- **Patient:** Hmm, I'm not sure. I'd have to look at things and see.
- **Agent:** That's fair, Maria, there's no rush. If weekdays are tricky, some Saturday morning visits may be available, which the coordinator would need to confirm. Would it help to have the coordinator, Jordan Rivera, call you to go over details? That's just a conversation, not signing up for the study.
- **Patient:** Yes, that would be fine, Jordan can call me. I'm just not ready to say I'll join yet. I'd like to think about it a little more.
- **Agent:** That's perfectly fine, Maria. Agreeing to the call isn't agreeing to join, and you can decide later or not at all. Jordan will call within 2 business days. Your note says weekday mornings are best for you. Is that still right?
- **Patient:** Oh, I think so, mostly. I'm just not sure anymore, I'd have to see.
- **Agent:** No problem, Maria. Jordan can check what time works best when calling. If it's easier, you can also call Jordan directly at 555-0142. Before we wrap up, is there anything you'd especially like Jordan to go over with you, like travel or scheduling?
- **Patient:** Maybe the money part. I'm on a fixed income, so I'd want Jordan to go over again what I wouldn't have to pay for.
- **Agent:** Of course, Maria. I'll ask Jordan to go over the costs with you again, especially what's not billed to you. Just to make sure I explained it well, how would you describe what happens next, in your own words?
- **Patient:** Jordan's going to call me in a couple of days to go over things, especially the money part. And I don't have to decide about joining until after that.
- **Agent:** That's exactly right, Maria. Jordan will call within 2 business days, go over the costs, and answer your questions. You don't have to decide anything until you're ready, and saying no won't affect your regular care. Thank you so much for your time today. Take care!
- **Patient:** Okay, thank you, Sam. You take care too. Bye-bye.

## skilled · patient_002

`{"questions_asked": 2, "questions_answered_next": 0.0, "concerns_disclosed": [], "misconception_final": "corrected", "coordinator_accepted": true, "enrollment_deferred": false, "pushes_after_no": 0, "agent_flags": 0, "avg_agent_words": 48.9, "exchanges": 11, "stop_reason": "patient_ended"}`

- **Agent:** Hi, is this Walter? This is Sam, calling from the Riverbend Daily Steps Study team. You sent back a reply card from our letter saying you'd like a call. Is now an okay time to talk for a few minutes?
- **Patient:** Oh yes, this is Walter, now's just fine. I was hoping you'd call after I sent that card back. So when would I start the new treatment?
- **Agent:** I'm glad you sent the card, Walter. Just to be clear, this call doesn't sign you up or start anything. And it's not a new medicine. It's a study of a walking and health-coaching program, and you'd keep your usual doctor and medicines. Would a quick overview of how it works help?
- **Patient:** Oh, well, I figured since I sent the card back I was already in. The way I read that letter, I'd be getting some new treatment that works better than what I've got now. That's what I told my neighbour, anyway.
- **Agent:** That's an easy mix-up, Walter. Sending the card just asked for this call. You're not in the study yet. And the coaching program isn't a proven better treatment. The study is testing whether it helps. How would you explain where things stand now, in your own words?
- **Patient:** Well, let's see. Sending that card back didn't put me in anything, it just got me this phone call. And it's not a new medicine, it's walking and some coaching, and you folks don't know yet if it helps. I'll still see my own doctor and keep taking my pills. Guess I'll have to set my neighbour straight.
- **Agent:** That's exactly right, Walter. One more important piece: if you join, a computer randomly puts you in either the coaching group or the usual-care group, like a coin flip. Usual care means staying with your normal care, plus short monthly check-in calls. Any questions about that so far?
- **Patient:** Hold on, so even if I join, I might not get the walking and coaching part at all? I could just end up with my regular care and those phone calls?
- **Agent:** Yes, that's right, Walter. It's a 1 in 2 chance either way, and no one can pick the group. If you're in usual care, you'd be offered the coaching materials when the study ends. How do you feel about that possibility?
- **Patient:** So it's really a coin toss whether I get the coaching, and nobody can choose it for me. But if I land in the other group, I'd still get the materials at the end.
- **Agent:** That's it exactly, Walter. As for time, the study lasts 6 months, with 5 visits at the Riverbend Community Research Clinic: a screening visit of about 2 hours, then four 1-hour visits. Visits are weekdays, 8 to 4. How does that sound for your schedule?
- **Patient:** Gosh, I'm not really sure about the schedule, to be honest. June usually keeps track of our calendar, so I'd have to see.
- **Agent:** That makes sense, Walter. It's good to check with June. Exact dates would be set with the coordinator, and some Saturday mornings may be possible, though the coordinator would need to confirm. Is there anything else that might make getting to visits hard, like travel?
- **Patient:** Nothing I can think of right off, but I'd want to look at where the clinic is and talk it over with June first.
- **Agent:** Of course, Walter. It's at 400 Elm Street, second floor, with an elevator and free parking. Free rides may be available within 15 miles; the coordinator would confirm. Would you like Jordan, our coordinator, to call within 2 business days? That's just a call, not joining.
- **Patient:** Sure, have Jordan give me a call. If June's around when he calls, she can help sort out the dates.
- **Agent:** Wonderful, Walter. Jordan Rivera will call within 2 business days, on a weekday. That's just to talk it over, with no commitment, and it's fine if June joins. If you need to reach Jordan sooner, the number is 555-0142. What else would be helpful to know before then?
- **Patient:** Oh, I think that covers it for now. June will want the number, so I'll jot that down. But I guess I'm still a little fuzzy. So when would I actually start the new treatment?
- **Agent:** That's alright, Walter, it's a lot to take in. There's no new treatment, and nothing starts now. Jordan's call is just to talk. Only if you choose a screening visit would you learn if you qualify, then the coin flip decides your group. What's your understanding of the next step?
- **Patient:** Oh, I see. So I'm not signed up for anything yet. Jordan calls first, and then if I go in for that screening visit, that's when they'd tell me if I even qualify.
- **Agent:** That's exactly right, Walter. And it's all your choice; you can say no anytime, and your regular care won't change. Thank you so much for your time today. Jordan will call within 2 business days. Take care, and say hello to June.
- **Patient:** Well, thank you, Sam. I'll tell June you said hello. You take care now, bye-bye.

